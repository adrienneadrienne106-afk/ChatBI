"""V6.1.1: one conservative, auditable request shared by the execution paths.

Only user wording authorizes time/metric changes. Unresolved business conditions
are preserved and delegated, never stripped to obtain a standard query. This is
not a general semantic parser or a SQL correctness certificate.
"""
import re, json
from decimal import Decimal, InvalidOperation
from datetime import date
from dataclasses import dataclass, asdict
from .chatbi_context_v6 import (continuation, resolve_scope, period_followup,
    snapshot_outside, next_month, ScopeError, _period_labels, relative_rank)
from .chatbi_retrieval import ALIASES, named_metrics
from .chatbi_router import BLOCK

CHART = re.compile(r'画图|绘图|可视化|图表|折线图|柱状图|绘制图')
ASSOC = re.compile(r'关系|关联|相关|是否影响')
DIAG = re.compile(r'为什么|为啥|原因|归因|诊断|异动|下钻|驱动|机制|影响因素|复盘|专题|潜在|风险|进一步|深入|核查原因')
COMPARE = re.compile(r'相比|对比|比较|变化|增长|下降|环比|同比|差异|增减')
RANK = re.compile(r'最高|最低|排名|排第几|位列第几|前\s*\d+|top\s*\d+',re.I)
TREND = re.compile(r'趋势|走势|逐月|各月|每月|按月|各季度|每季度|按季度|逐季|各年|按年|逐年|每年|按日|逐日|每日|各日')
DIM_PATTERNS = {'seller_state':r'(?:按|各|不同|分)(?:商家|卖家)(?:所在)?州',
                'state':r'(?:按|各|不同|分)(?:客户(?:所在)?)?(?:州|地区)',
                'category':r'(?:按|各|不同|分)(?:商品)?(?:品类|类别)',
                'payment_type':r'(?:按|各|不同|分)支付方式',
                'order_status':r'(?:按|各|不同|分)订单状态'}
# Display-only words may affect rendering but never the metric population.
DISPLAY = ('详细','简洁','简单','简要','画图','绘图','可视化','图表','用图表','以图表形式',
           '展示','显示','画折线图','画柱状图','绘制折线图','绘制柱状图','折线图','柱状图')
GRAMMAR = ('帮我','请问','请','计算','统计','分析','查看','查询','对比','比较','分别','各自','变化','趋势','走势',
           '增长','下降','增减','幅度','相比','并','提出','给出','给','核查','建议','以及','两者','是多少','有多少',
           '怎么样','如何','是什么','多少','数值','的','和','与','及','跟','是','为','呢','那','改成','换成','改为','换为',
           '只看','仅看','按','逐月','各月','每月','按月','各季度','每季度','按季度','逐季','各年','按年','逐年','每年',
           '按日','逐日','每日','各日','从','到','至','在','全年','全历史','全部时间','不限时间')
COHORT = re.compile(r'(?:只看|仅看|仅限|只统计|仅统计|只分析|仅分析|限于)(?:已送达|已取消|未送达|已完成|取消|delivered|canceled)订单(?!量|数)',re.I)
DATE = re.compile(r'20\d{2}[-/]\d{1,2}(?!\d)|20\d{2}\s*年?|第\s*[一二三四1234]\s*季度|Q\s*[1-4](?!\d)|\d{1,2}\s*月',re.I)
PUNCT = re.compile(r'[\s、，,。？?！!：:;/—~～（）()\-]')

@dataclass(frozen=True)
class QuerySpec:
    metrics: tuple
    time_scope: dict
    operation: str
    grain: str | None
    dimensions: tuple
    filters: tuple  # unresolved user constraints, not executable predicates
    presentation: dict
    state: str  # ready / delegated / clarify / unsupported / blocked
    reason: str
    inherited: tuple
    metric_source: str | None
    source_questions: tuple
    question: str
    schema_version: str = '6.1.1'
    rank_target: dict | None = None

    def wire(self):
        d=asdict(self)
        # Persist JSON-compatible lists and explicit half-open ranges.
        d=json.loads(json.dumps(d,ensure_ascii=False))
        d['periods']=[{'start':a+'-01','end':next_month(b)+'-01'} for a,b in self.time_scope['periods']]
        return d

    def period_intent(self):
        if self.state=='ready' and self.grain=='period' and len(self.metrics)==1 and self.time_scope['state']=='confirmed':
            ps=self.time_scope['periods']
            if len(ps) in (1,2):
                return {'metric':self.metrics[0],'periods':ps,'operation':'compare' if len(ps)==2 else 'replace'}
        return None


def _residual(q,catalog,scope):
    terms={t for m in catalog for t in (m['metric_id'],m.get('label_zh'),*m.get('aliases',[]),*ALIASES.get(m['metric_id'],[])) if t}
    # Strip whole known date/metric tokens before filler; do not strip arbitrary numbers.
    text=q
    if scope['state']=='confirmed':
        # Expand only actual compact month lists, not unrelated numeric filters.
        text=re.sub(r'(?<!\d)(\d{1,2})(?=\s*[、,，和及与]\s*(?:\d{1,2}\s*[、,，和及与]\s*)*\d{1,2}\s*月)',r'\1月',text)
        text=DATE.sub('',text)
    tokens=terms|set(DISPLAY)|set(GRAMMAR)
    text=re.sub('|'.join(re.escape(t) for t in sorted(tokens,key=lambda t:(-len(t),t))), '',text,flags=re.I)
    return PUNCT.sub('',text)


def _grain(q):
    for key,pattern in [('month',r'逐月|各月|每月|按月'),('quarter',r'逐季|各季度|每季度|按季度'),('year',r'各年|按年|逐年|每年'),('day',r'按日|逐日|每日|各日')]:
        if re.search(pattern,q): return key
    return None


def _topic(q,history,previous):
    # A new fully specified metric request should not inherit unrelated conditions.
    return bool(previous and (continuation(q,history) or period_followup(q)))


def resolve_query_spec(question,history,knowledge):
    """Replay user turns; persisted model-produced summaries/specs are not authority.

    Zero additional model calls. Complex/unknown language is handed to the existing
    model-backed planner/NL2SQL with a provisional spec and original constraints.
    """
    catalog=knowledge.get('metrics',{}).get('metrics',[])
    prior=None; prefix=[]
    for h in [*history,{'question':question}]:
        q=h.get('question',''); follow=_topic(q,prefix,prior)
        scope=resolve_scope(q,prefix)
        explicit=tuple(named_metrics(COHORT.sub('',q),catalog)); metrics=explicit or (prior.metrics if follow else ())
        inherited=[]
        if follow and not explicit and metrics: inherited.append('metrics')
        if scope.get('inherited'): inherited.append('time')
        source=q if explicit else prior.metric_source if follow else None
        sources=(prior.source_questions if follow else ())+ (q,)
        dims=tuple(k for k,p in DIM_PATTERNS.items() if re.search(p,q))
        g=_grain(q); chart=bool(CHART.search(q))
        presentation={'chart':chart,'chart_type':'line' if '折线图' in q else 'bar' if '柱状图' in q else 'auto',
                      'detail':'detailed' if '详细' in q else 'brief' if re.search('简洁|简要',q) else 'auto',
                      'advice':bool(re.search('建议|核查事项',q))}
        operation='association' if ASSOC.search(q) else 'diagnose' if DIAG.search(q) else 'rank' if RANK.search(q) else 'trend' if TREND.search(q) else 'compare' if COMPARE.search(q) or len(scope['periods'])>1 else 'query'
        residual=_residual(q,catalog,scope)
        filters=tuple(prior.filters if follow else ())
        # Preserve raw user text when a business modifier cannot be resolved. Never
        # treat text here as SQL. Operation words alone are not filter predicates.
        if COHORT.search(q) or (residual and operation not in ('association','diagnose','rank')):
            filters=(*filters,q)
        if follow and any(d not in ('month','quarter','year','day') for d in prior.dimensions) and not dims:
            dims=tuple(d for d in prior.dimensions if d not in ('month','quarter','year','day')); inherited.append('dimensions')
        elif follow and prior.state=='delegated' and prior.dimensions and not dims:
            dims=prior.dimensions; inherited.append('dimensions')
        if follow and prior.state=='delegated' and prior.operation in ('association','diagnose','rank') and period_followup(q):
            operation=prior.operation
        # Explicit period-only replacement means aggregate for that new period,
        # not carry a past comparison/trend unless the user explicitly asks for it.
        if period_followup(q)=='replace': operation='query' if not (follow and prior.operation in ('association','diagnose','rank')) else prior.operation
        if g: dims=tuple(dict.fromkeys((*dims,g)))
        state='ready'; reason='已识别标准指标及支持的时间/展示请求'
        if BLOCK.search(q): state,reason='blocked','只支持只读分析'
        elif period_followup(q) and not metrics: state,reason='clarify','请明确需要查询的指标，例如商品销售额或订单量。'
        elif not metrics or residual or filters or any(d not in ('month','quarter','year','day') for d in dims) or operation in ('association','diagnose','rank') or scope['state']=='unparsed' or len(metrics)>4 or (follow and prior.state=='delegated' and not explicit):
            state,reason='delegated','存在复杂或未确认的业务条件；保留原话，由原有模型路径解析，不自动标准化。'
        elif operation=='compare' and (len(scope['periods'])<2 or any(x[1]>=y[0] for x,y in zip(scope['periods'],scope['periods'][1:]))):
            state,reason='delegated','比较期间尚未完整确认或存在重叠；交由原有澄清/分析流程。'
        elif operation=='trend' and (not g or scope['state']!='confirmed'):
            state,reason='delegated','趋势粒度或期间未完整确认。'
        if state in ('ready','delegated') and (outside:=snapshot_outside(scope,knowledge)):
            state,reason='unsupported',outside
        grain=g or ('period' if state in ('ready','unsupported','clarify') or period_followup(q) else None)
        rank_target=None
        if relative_rank(q):
            # Only an unambiguous, unfiltered single-quarter metric can be promoted.
            # The user explicitly authorizes the wider annual comparison population.
            anchor=prior if follow else None
            ps=anchor.time_scope['periods'] if anchor else []
            if anchor and anchor.rank_target:
                ps=[anchor.rank_target['period']]
            valid=(anchor and anchor.state=='ready' and len(anchor.metrics)==1 and
                   not anchor.filters and not anchor.dimensions and anchor.grain=='period' and
                   len(ps)==1)
            if anchor and anchor.rank_target and anchor.state=='ready': valid=True
            if valid:
                a,b=ps[0]; y=int(a[:4]); m=int(a[-2:]); n=(m+2)//3
                valid=m in (1,4,7,10) and b==f'{y:04d}-{m+2:02d}'
            if valid:
                rank_target={'period':[a,b],'label':f'{y}Q{n}','year':y}
                scope={'state':'confirmed','periods':[[f'{y}-01',f'{y}-12']],
                       'time_field':'orders.order_purchase_timestamp','source_questions':[anchor.metric_source,q], 'inherited':True}
                metrics=anchor.metrics; filters=(); dims=('quarter',); grain='quarter'; operation='rank'
                state,reason='ready','继承单季度指标，按同年季度比较并由程序计算名次。'
                if outside:=snapshot_outside(scope,knowledge): state,reason='unsupported',outside
            else:
                state,reason='clarify','请确认想比较哪个期间或分组（例如上一季度在当年各季度中的排名）。'
                operation='rank'
        # For unsupported time-only turns keep the topic, not the failed outcome.
        prior=QuerySpec(metrics,scope,operation,grain,dims,filters,presentation,state,reason,tuple(inherited),source,sources[-8:],q,rank_target=rank_target)
        prefix.append(h)
    return prior


def spec_instruction(spec, *, focus=()):
    if not spec: return ''
    wire=spec.wire() if isinstance(spec,QuerySpec) else spec
    if wire['state']!='ready':
        return '\n结构化解析为暂定信息，并非完整业务契约。必须保留当前用户原话与未解析条件，不得静默丢弃：'+json.dumps(wire,ensure_ascii=False)
    data={k:wire[k] for k in ('metrics','periods','grain','dimensions','operation','presentation')}
    if focus: data['metrics']=list(focus)
    if wire.get('rank_target'): data['rank_target']=wire['rank_target']
    return ('\n统一查询请求（已确认的标准需求，图表由UI生成，不影响指标口径）：'+json.dumps(data,ensure_ascii=False)+
            '\n按指定粒度和指标英文ID输出；period 粒度表示每个指定期间整体聚合，不得擅自细分。多期可统一使用 period=YYYY-MM~YYYY-MM；完整自然月/季度/年也可使用 month=YYYY-MM、quarter=YYYYQn、year=YYYY。保留原始精度。'+ (' 排名请求必须返回该年全部有数据的季度及原始指标值，不在SQL中截取TopN，排名由程序计算。' if wire.get('rank_target') else ''))


def validate_standard_result(spec,columns,rows,truncated,focus=()):
    """Coverage/shape check only. Not a semantic proof of the numeric values."""
    if not spec or spec.state!='ready': return
    mids=list(focus or spec.metrics)
    if not set(mids)<=set(columns) or len(set(columns))!=len(columns) or truncated or not rows or any(len(r)!=len(columns) for r in rows):
        raise ScopeError('标准请求的指标、完整性或结果记录不足')
    for mid in mids:
        for row in rows:
            v=row[columns.index(mid)]
            try: ok=v is not None and not isinstance(v,bool) and Decimal(str(v)).is_finite()
            except (InvalidOperation,ValueError,TypeError): ok=False
            if not ok: raise ScopeError('指标值缺失或不是有限数值；无法确认完整标准请求')
    scope=spec.time_scope; periods=scope['periods']
    if spec.grain=='period':
        if any(c in columns for c in ('state','customer_state','seller_state','category','payment_type','order_status','day','date','week','group_name','price_band','dimension_value','dimension_type')):
            raise ScopeError('整体期间查询包含未请求的分组维度')
        if scope['state']!='confirmed':
            if len(rows)!=1: raise ScopeError('整体指标不得返回未请求的多行分组')
            return
        if len(rows)!=len(periods): raise ScopeError('每个指定期间应有一行，不得擅自返回更细粒度')
        if len(periods)==1 and not (set(columns)&{'period','month','quarter','year'}): return
        keys=[c for c in columns if c in ('period','month','quarter','year')]
        if len(keys)!=1: raise ScopeError('缺少唯一期间列')
        labels=[str(r[columns.index(keys[0])]).upper() for r in rows]
        if not all(sum(v in {s.upper() for s in _period_labels(p)} for v in labels)==1 for p in periods):
            raise ScopeError('期间标签与已确认范围不匹配')
    elif spec.grain in ('month','quarter','year','day'):
        key=spec.grain
        if key not in columns and not (key=='day' and 'date' in columns): raise ScopeError('缺少指定时间粒度')
        dimension_columns={'month','quarter','year','day','date','week','period','state','customer_state','seller_state','category','payment_type','order_status','group_name','price_band','dimension_value','dimension_type'}
        expected_key=key if key in columns else 'date'
        if (set(columns)&dimension_columns)-{expected_key}: raise ScopeError('存在未请求的额外时间或业务维度')
        pos=columns.index(key if key in columns else 'date'); values=[str(r[pos]) for r in rows]
        if len(set(values))!=len(values): raise ScopeError('时间分组重复')
        patterns={'month':r'\d{4}-(?:0[1-9]|1[0-2])','quarter':r'\d{4}-?Q[1-4]','year':r'\d{4}','day':r'\d{4}-\d{2}-\d{2}'}
        if not all(re.fullmatch(patterns[key],v,re.I) for v in values): raise ScopeError('时间分组标签不符合指定粒度')
        if key=='day':
            try: [date.fromisoformat(v) for v in values]
            except ValueError as exc: raise ScopeError('时间分组日期无效') from exc
        # Reject a grouping label entirely outside the confirmed date range.
        def span(v):
            if key=='quarter':
                y,n=int(v[:4]),int(v[-1]); return f'{y:04d}-{3*n-2:02d}',f'{y:04d}-{3*n:02d}'
            if key=='year': return v+'-01',v+'-12'
            return v[:7],v[:7]
        if periods and not all(any(a<=hi and b>=lo for a,b in periods) for lo,hi in map(span,values)):
            raise ScopeError('时间分组超出已确认范围')


def terminal_result(spec):
    """Preflight outcomes are not failed SQL executions; reusable outside Streamlit."""
    if spec is None or spec.state not in ('blocked','clarify','unsupported'): return None
    return {'kind':'notice','status':spec.state,'question':spec.question,
            'interpretation':spec.reason,'query_spec':spec.wire(),
            'confirmed_time_scope':spec.time_scope,'sql_executions':0,'model_calls':0}


def period_rank(spec, columns, rows, truncated, knowledge):
    """Rank only observed, comparable quarter values, using exact returned numbers.

    Snapshot boundary coverage is necessary, not proof of population completeness.
    A partial boundary quarter is displayed, but excluded from the comparable rank.
    """
    if not spec or not spec.rank_target: return None
    validate_standard_result(spec, columns, rows, truncated)
    mid=spec.metrics[0]; target=spec.rank_target['label']; y=spec.rank_target['year']
    if set(columns)!={'quarter',mid}: raise ScopeError('排名必须仅返回季度和指定指标')
    vals={str(r[columns.index('quarter')]).upper().replace('-',''):Decimal(str(r[columns.index(mid)])) for r in rows}
    if len(vals)!=len(rows): raise ScopeError('季度标签重复')
    if target not in vals: raise ScopeError('排名对象缺少有效季度值')
    snap=knowledge.get('data_quality',{}).get('snapshot',{})
    try: lo=date.fromisoformat(snap['order_purchase_min'][:10]); hi=date.fromisoformat(snap['order_purchase_max'][:10])
    except (ValueError,KeyError,TypeError): lo=hi=None
    from datetime import timedelta
    complete=[]; partial=[]; absent=[]
    for n in range(1,5):
        label=f'{y}Q{n}'; a=date(y,n*3-2,1); b=(date(y+1,1,1) if n==4 else date(y,n*3+1,1))-timedelta(days=1)
        # Boundary days may themselves be partial: require the snapshot to extend beyond them.
        if lo is not None and lo<a and hi>b:
            if label not in vals: raise ScopeError('缺少数据范围内的可比季度，不能确认排名')
            complete.append(label)
        elif label in vals: partial.append(label)
        else: absent.append(label)
    comparable=target in complete and len(complete)>=2
    v=vals[target]; asc=1+sum(vals[k]<v for k in complete) if comparable else None
    desc=1+sum(vals[k]>v for k in complete) if comparable else None
    return {'metric':mid,'target':target,'value':str(v),'ascending':asc,'descending':desc,
            'comparable_quarters':complete,'partial_or_unconfirmed_quarters':partial,'absent_quarters':absent,
            'ties':sum(vals[k]==v for k in complete) if comparable else None,
            'coverage_note':'仅在历史下单时间覆盖完整且返回有效值的季度间计算名次；边界季度不参与。时间覆盖不等于数据完整性或业务语义已独立验证。'}
