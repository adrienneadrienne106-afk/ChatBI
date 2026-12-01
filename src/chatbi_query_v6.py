"""Conservative aggregate-only bridge to V3 retrieval and NL2SQL. Not semantic proof."""
from decimal import Decimal
import json, math, re, time
from . import chatbi_cli as v1
from .chatbi_service_v3 import generate, mysql_error, REPAIRABLE, measured
from .chatbi_retrieval import select_knowledge, named_metrics
from .chatbi_router import BLOCK
from .chatbi_context_v6 import scope_instruction, check_sql_scope

# Approved public aggregate dimensions. No customer/order/product/seller IDs or raw comments sent to Agent.
DIMS={'state','customer_state','seller_state','category','product_category_name','product_category_name_english','payment_type','order_status','month','year','quarter','day','date','week','period','dimension_value','user_segment','dimension_type','price_band','group_name'}
SAFE_DIM_FIELDS={'customer_state','seller_state','product_category_name','product_category_name_english','payment_type','order_status','order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date'}
PRIVATE={'review_comment_title','review_comment_message'}
# Output preferences do not change metric grain, filters or population.
# Keep this vocabulary narrow: unknown business conditions still fail the recognizer.
PRESENTATION_TERMS=('详细','画图','绘图','可视化','图表','用图表','以图表形式','展示','显示','画折线图','画柱状图','绘制折线图','绘制柱状图')
CHART_REQUEST=re.compile(r'画图|绘图|可视化|图表|折线图|柱状图')

def guard(sql,tables):
    """Fail closed for complex final projections. Intermediate CTE lineage is intentionally not certified."""
    from sqlglot import exp,parse_one
    sql=v1.validate_sql(sql,tables); tree=parse_one(sql,read='mysql')
    if not isinstance(tree,exp.Select): raise ValueError('Agent暂仅支持单一SELECT输出')
    if any(c.name.lower() in PRIVATE for c in tree.find_all(exp.Column)): raise ValueError('禁止读取评论原文')
    # Resolve final projected columns through actual source scopes, not global alias matches.
    # Ambiguous, UNION or non-SELECT derived sources are rejected conservatively.
    from sqlglot.optimizer.scope import build_scope, Scope
    root=build_scope(tree)
    if root is None: raise ValueError('无法建立查询作用域')
    def resolve(c,scope):
        sources=scope.selected_sources
        if c.table:
            candidates=[sources[c.table][1]] if c.table in sources else []
        else:
            candidates=[v[1] for v in sources.values()]
        if len(candidates)!=1: return None,None
        source=candidates[0]
        if isinstance(source,Scope) and isinstance(source.expression,exp.Select):
            matches=[p for p in source.expression.expressions if p.alias_or_name.lower()==c.name.lower()]
            if len(matches)==1: return matches[0],source
        return None,None
    def columns(e):
        return [e] if isinstance(e,exp.Column) else list(e.find_all(exp.Column))
    def traced(e,scope,seen=frozenset()):
        if isinstance(e,exp.Alias): return traced(e.this,scope,seen)
        if any(isinstance(n,exp.Star) and not isinstance(n.parent,exp.Count) for n in e.walk()): return False
        if e.find(exp.Subquery) or e.find(exp.Window): return False
        for c in columns(e):
            node=c.parent; inside=isinstance(e,exp.AggFunc)
            while node is not None and node is not e and c is not e:
                if isinstance(node,exp.AggFunc): inside=True; break
                node=node.parent
            if inside: continue
            d,ds=resolve(c,scope)
            if d is not None:
                marker=id(d)
                if marker in seen or not traced(d,ds,seen|{marker}): return False
            elif c.name.lower() not in SAFE_DIM_FIELDS: return False
        return True
    def has_agg(e,scope,seen=frozenset()):
        if isinstance(e,exp.AggFunc) or any(True for _ in e.find_all(exp.AggFunc)): return True
        for c in columns(e):
            d,ds=resolve(c,scope)
            if d is not None and id(d) not in seen and has_agg(d,ds,seen|{id(d)}): return True
        return False
    if any(p.find(exp.Window) for p in tree.expressions): raise ValueError('Agent暂不支持直接输出窗口明细')
    if not tree.expressions or not any(has_agg(p,root) for p in tree.expressions): raise ValueError('仅允许聚合查询')
    for p in tree.expressions:
        if not traced(p,root): raise ValueError('投影来源无法确认是安全聚合或公开维度')
        if not has_agg(p,root) and p.alias_or_name.lower() not in DIMS: raise ValueError('非聚合列必须是许可维度')
    return sql

def scalar(v):
    if v is None or isinstance(v,(str,int)): return v
    if isinstance(v,Decimal): return str(v) if v.is_finite() else None
    if isinstance(v,float): return v if math.isfinite(v) else None
    return str(v)

def _public_dimension_value(column,value):
    """Accept the QuerySpec period label contract without broadening other text dimensions."""
    text=str(value)
    if column.lower()=='period' and '~' in text:
        # Only the already documented YYYY-MM~YYYY-MM contract, not arbitrary text.
        # validate_standard_result separately checks equality to the requested periods.
        return bool(re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])~[0-9]{4}-(?:0[1-9]|1[0-2])',text)) and text[:7]<=text[8:]
    return bool(len(text)<=64 and not re.fullmatch(r'[0-9a-fA-F]{32}',text) and re.fullmatch(r'[\w .:/+%()\-]+',text))


def result_table(cols,rows):
    if len(cols)!=len(set(cols)) or len(cols)>24: raise ValueError('输出列重复或过多')
    out=[]; numeric=[]
    for i,c in enumerate(cols):
        vals=[r[i] for r in rows if r[i] is not None]
        if vals and all(isinstance(v,(int,float,Decimal)) and not isinstance(v,bool) for v in vals): numeric.append(c)
        elif c.lower() not in DIMS and vals: raise ValueError('禁止向Agent发送非聚合文本')
        elif any(not _public_dimension_value(c,v) for v in vals): raise ValueError('维度值不符合公开分类格式')
        if c.lower() in ('state','customer_state','seller_state') and any(str(v) not in ('unknown','all') and not re.fullmatch(r'[A-Z]{2}',str(v)) for v in vals): raise ValueError('州维度值非法')
    for r in rows: out.append([scalar(x) for x in r])
    return out,numeric

def metric_contracts(metrics, question):
    ids = named_metrics(question, metrics)
    fields = ('metric_id','label_zh','grain','formula','filters','time_field','definition','unit')
    return [{key: m.get(key) for key in fields} for m in metrics if m['metric_id'] in ids]


def check_population(sql, contracts, user_goal):
    """Targeted check for order-status predicates leaking into an all-status measure."""
    protected = {m['metric_id']: m for m in contracts
                 if re.search('全部订单|全部状态', m.get('filters') or '')}
    if not protected:
        return
    from sqlglot import parse_one, exp
    from sqlglot.optimizer.scope import build_scope, Scope
    root = build_scope(parse_one(sql, read='mysql'))
    if root is None:
        return

    def restricted(scope, expr):
        where = scope.expression.args.get('where')
        if where and any(c.name.lower() == 'order_status' for c in where.find_all(exp.Column)):
            return True
        # Follow the sources used by this measure and any unaggregated row-producing
        # input. An independently grouped sibling may legitimately filter its own orders.
        columns = list(expr.find_all(exp.Column))
        if isinstance(expr, exp.Column):
            columns.append(expr)
        for name, (_, source) in scope.selected_sources.items():
            if not isinstance(source, Scope) or not isinstance(source.expression, exp.Select):
                continue
            projections = source.expression.expressions
            used = [p for p in projections if any(c.name == p.alias_or_name and
                    (not c.table or c.table == name) for c in columns)]
            if not used and not source.expression.args.get('group'):
                used = [source.expression]
            if any(restricted(source, p) for p in used):
                return True
        return False

    for projection in root.expression.selects:
        metric = protected.get(projection.alias_or_name.lower())
        if not metric:
            continue
        # Explicit user cohort, excluding another metric name such as 已送达订单量.
        cohort = r'(?:已送达|已取消|未送达|已完成|取消|delivered|canceled)'
        label = re.escape(metric.get('label_zh') or metric['metric_id'])
        explicit = re.search(cohort + r'订单(?:中|的|内|范围内|子集).{0,14}' + label, user_goal)
        global_scope = re.search(r'(?:仅限|只看|仅看|仅统计|只统计|限于)' + cohort + r'订单(?!量|数)', user_goal)
        if not (explicit or global_scope) and restricted(root, projection):
            raise ValueError(metric['metric_id'] + ' 的全部状态口径被共享状态过滤覆盖；按指标分别聚合并对齐。')


def check_focus(sql,focus,metrics,goal):
    from sqlglot import parse_one, exp
    tree=parse_one(sql,read='mysql')
    aliases={p.alias_or_name for p in tree.selects}
    selected=[m for m in metrics if m['metric_id'] in focus]
    if not set(focus)<=aliases or any(m['metric_id'] in aliases-set(focus) for m in metrics):
        raise ValueError('独立取数必须保留指定指标英文ID，只输出本组指标和共同维度')
    tables={t.name for t in tree.find_all(exp.Table)}
    ctes={c.alias_or_name for c in tree.find_all(exp.CTE)}
    allowed={table for m in selected for table in m.get('source_tables',[])}
    # Only enforce the catalog table boundary for plain calendar/scalar questions.
    # Explicit public breakdowns and user filters may require a dimension join.
    if simple_catalog_request(goal,metrics) and tables-ctes-allowed:
        raise ValueError('独立指标引入了词典以外的明细表，会改变统计粒度')


def simple_catalog_request(question,metrics):
    """Conservative recognizer. Unparsed business words keep the generic NL2SQL path."""
    from .chatbi_retrieval import ALIASES
    terms={t for m in metrics for t in (m['metric_id'],m.get('label_zh'),*m.get('aliases',[]),*ALIASES.get(m['metric_id'],[])) if t}
    terms.update('帮我 请问 请 统计 分析 查看 查询 对比 比较 分别 各自 变化 趋势 走势 增减 幅度 相比 环比 同比 并 提出 给出 给 核查 建议 的 和 与 及 以及 两者 是 多少 按 每 个 第 季度 月份 从 到 至 在 年 月 日 上半年 下半年'.split())
    terms.update(PRESENTATION_TERMS)
    remaining=re.sub('|'.join(re.escape(t) for t in sorted(terms,key=len,reverse=True)), '', question,flags=re.I)
    return bool(question) and not re.sub(r'[\d\sQ一二三四五六七八九十、，,。？?！!：:;/—~%～（）()\-]','',remaining,flags=re.I)


def query(client,model,knowledge,password,question,context=(),mode='retrieval',generate_fn=generate,guard_fn=guard,execute_fn=None,*,user_goal=None,fast=False,focus=(),confirmed_scope=None,query_spec=None,semantic_mode='off',semantic_fn=None,adaptive_budget=None,reference_execute=None,knowledge_ids=None):
    execute_fn = execute_fn or v1.execute_query
    start=time.perf_counter(); out={'question':question,'status':'error','columns':[],'rows':[],'numeric':[],'sql':'','attempts':[],'interpretation':'','truncated':False,'sql_verification':'not_run'}
    try:
        if BLOCK.search(question): raise ValueError('只读查询')
        if semantic_mode not in ('off','shadow','enforce'): raise ValueError('非法语义验证模式')
        out['semantic_mode']=semantic_mode
        out['events']=[]
        if query_spec is not None:
            from .chatbi_query_spec import terminal_result
            confirmed_scope=query_spec.time_scope
            if notice:=terminal_result(query_spec):
                out.update(status=notice['status'],interpretation=notice['interpretation'],query_spec=notice['query_spec'],confirmed_time_scope=confirmed_scope,seconds=0.0)
                return out
        with measured(out['events'],'retrieval'):
            retrieval_question=' '.join(focus) if focus else question
            if knowledge_ids is not None:
                if mode!='exact' or focus or not isinstance(knowledge_ids,(list,tuple)) or not 1<=len(knowledge_ids)<=25 or any(not isinstance(m,str) for m in knowledge_ids):
                    raise ValueError('knowledge_ids仅用于无标准focus的精确知识获取，须为非空指标ID列表')
            selected,trace=select_knowledge(knowledge,retrieval_question,context,mode,**({'focus':knowledge_ids if knowledge_ids is not None else focus} if mode=='exact' else {}))
        out['retrieval']=trace
        if knowledge_ids is not None: trace['selection_role']='knowledge_only_not_output_focus'
        if confirmed_scope is not None: out['confirmed_time_scope']=confirmed_scope
        goal = user_goal or question
        contracts = metric_contracts(knowledge['metrics']['metrics'], goal + ' ' + question)
        if focus:
            contracts=[c for c in contracts if c['metric_id'] in focus]
        out['metric_contracts'] = contracts
        repair=None
        stage='generate'
        if query_spec is not None:
            from .chatbi_query_spec import spec_instruction, validate_standard_result
            out['query_spec']=query_spec.wire()
        q=question+'\n仅查询聚合数据，不返回任何实体ID或评论正文。公开维度列必须使用标准别名：月度 DATE_FORMAT(o.order_purchase_timestamp, \'%Y-%m\') AS month，季度 AS quarter，州 AS state，品类 AS category；禁止输出原始时间戳；输出数值字段使用指标英文ID；比率以百分数返回。'
        q += '\n原始用户目标（含相关用户追问）与本次工具问题分开。子问题不得改变标准指标总体。按每项的分母、时间、粒度和筛选条件独立计算，必要时先分别聚合再按公共维度对齐；明示子集需标明。'
        q += json.dumps({'user_goal':goal,'metric_contracts':contracts}, ensure_ascii=False)
        q += '\n合法公开分类的衍生分组用 group_name，以许可的源字段构造，不能返回实体明细。所有派生数值请在 JSON 的 column_metadata 对象按精确 SQL 别名提供 label、unit、grain、scope；不确定的留空。'
        if focus:
            canonical={m['metric_id']:m.get('sql') for m in knowledge['metrics']['metrics'] if m['metric_id'] in focus}
            q += '\n本次只计算指定的一组标准指标。保留原问题的期间、分组及用户明确筛选。其他指标由独立查询完成；不得引入其他指标的明细表、筛选或分母。保留用户要求的分组键、返回各期原值，不在 SQL 中计算跨期差。图表由界面根据查询数据生成，不需要在 SQL 中构造图表。普通月度聚合直接按下单月分组，不额外用 UNION 构造月份表或拼接其他指标。参考词典表达式：'+json.dumps(canonical,ensure_ascii=False)
        if query_spec is not None: q+=spec_instruction(query_spec,focus=focus)
        if instruction:=scope_instruction(confirmed_scope):
            q += '\n'+instruction+' 使用订单下单时间的显式左闭右开日期过滤。'
        for i in range(2):
            stage='generate'
            if adaptive_budget is not None: adaptive_budget.take('model')
            if generate_fn is generate:
                data=generate_fn(client,model,selected,q,repair,context,out['events'],fast=fast)
            else:
                data=generate_fn(client,model,selected,q,repair,context)
            out['interpretation']=data['interpretation'][:1200]
            if data['status']!='query': out['status']=data['status']; break
            stage='aggregate_guard'
            try:
                with measured(out['events'],stage,attempt=i+1):
                    sql=guard_fn(data.get('sql'),knowledge['schema']['tables'])
                    check_population(sql, contracts, goal)
                    check_sql_scope(sql,confirmed_scope,require_full=fast)
                    if focus:
                        check_focus(sql,focus,knowledge['metrics']['metrics'],goal)
            except ValueError as exc:
                out['attempts'].append({'status':'rejected','stage':'aggregate_guard','sql':str(data.get('sql',''))[:12000],'error':str(exc)[:180]})
                if i==0:
                    repair={'previous':data,'error':{'code':'aggregate_guard','message':str(exc)[:180]+'；公开月度维度请用 AS month，其他维度使用标准别名，不允许取消聚合安全限制。'}};continue
                raise
            if semantic_mode!='off':
                from .chatbi_sql_semantics import validate_semantics, enforcement
                stage='semantic_validation'
                with measured(out['events'],stage,attempt=i+1) as ev:
                    decision=(semantic_fn or validate_semantics)(sql,knowledge,focus=focus,spec=query_spec)
                    ev['verdict']=decision.wire()
                    out['semantic_verification']=decision.wire()
                if adaptive_budget is not None and semantic_mode=='enforce':
                    from .chatbi_risk_execution import policy
                    out['risk_execution']=policy(decision.status,query_spec)
                if enforcement(decision,semantic_mode):
                    detail='；'.join(f.detail for f in decision.findings)[:400]
                    out['attempts'].append({'status':'rejected','stage':stage,'sql':sql,'error':detail,'semantic_verification':decision.wire()})
                    if i==0:
                        repair={'previous':data,'error':{'code':'business_semantics','message':detail+'；必须保留用户指标、期间及筛选条件，不得取消安全校验。'}};continue
                    raise ValueError(detail)
            out['sql']=sql; out['sql_verification']='safety_and_aggregate_gate_only'
            if semantic_mode!='off':
                out['sql_verification']={'pass':'bounded_business_contract_checked','unknown':'business_semantics_unconfirmed','fail':'business_semantics_failed_shadow'}[decision.status]
            rec={'sql':sql,'status':'executing'}
            if semantic_mode!='off': rec['semantic_verification']=decision.wire()
            out['attempts'].append(rec)
            stage='database'
            try:
                if adaptive_budget is not None: adaptive_budget.take('sql')
                with measured(out['events'],stage,attempt=i+1):
                    cols,rows,trunc=execute_fn(password,sql)
            except Exception as e:
                from .chatbi_risk_execution import BudgetError
                if isinstance(e,BudgetError):
                    rec.update(status='rejected',stage='budget');raise
                code=mysql_error(e); rec.update(status='error',error_code=code)
                if i==0 and code in REPAIRABLE:
                    repair={'previous':data,'error':{'code':code,'message':str(e.args[1])[:400] if len(e.args)>1 else ''}}; continue
                raise
            stage='result_validation'
            try:
                with measured(out['events'],stage,attempt=i+1):
                    rows,numeric=result_table(cols,rows)
                    if query_spec is not None: validate_standard_result(query_spec,cols,rows,trunc,focus)
            except ValueError as exc:
                rec.update(status='rejected',stage=stage,error=str(exc)[:180])
                if i==0 and query_spec is not None and query_spec.state=='ready':
                    repair={'previous':data,'error':{'code':'query_spec_result','message':str(exc)[:180]}};continue
                raise
            if adaptive_budget is not None and semantic_mode=='enforce' and decision.status=='unknown':
                from .chatbi_risk_execution import reference_check
                if out['risk_execution']['action']=='reference_check':
                    stage='reference_validation'
                    result=reference_check({'columns':cols,'rows':rows,'truncated':trunc},query_spec,knowledge,password,adaptive_budget,out['events'],reference_execute)
                    out['risk_execution']['reference']=result
                    if result['status']=='matched':out['sql_verification']='reference_result_matched'
                    elif result['status']=='mismatch':
                        rec.update(status='rejected',stage=stage,error=result['reason']);raise ValueError('独立参考结果不一致，候选数据不返回')
                # No reference, or unavailable reference: retain explicit unconfirmed state.
            metadata = data.get('column_metadata')
            out['column_metadata'] = {col: {k: v[:300] for k,v in spec.items()
                 if k in ('label','unit','grain','scope') and isinstance(v,str) and v.strip()}
                 for col,spec in (metadata.items() if isinstance(metadata,dict) else ())
                 if col in numeric and isinstance(spec,dict)}
            rec['status']='success'; out.update(status='success',columns=cols,rows=rows,numeric=numeric,truncated=trunc); break
    except Exception as e:
        out['error_stage']=locals().get('stage','retrieval_or_input'); out['error_type']=type(e).__name__; out['error_detail']=str(e)[:180] if out['error_stage'] in ('aggregate_guard','semantic_validation','result_validation','reference_validation') and isinstance(e,ValueError) else out['error_stage']+'：'+type(e).__name__; out['error_message']='查询未完成：安全门、业务语义、结果校验、模型格式或数据库执行失败；请查看具体阶段。'
    out['seconds']=round(time.perf_counter()-start,3); return out
