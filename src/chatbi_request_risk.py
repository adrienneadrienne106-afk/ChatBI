"""V6.2: optional semantic decisions and deterministic premise checks.
The LLM identifies ambiguity or a claim; code validates evidence, not language.
"""
from decimal import Decimal, InvalidOperation
from .chatbi_risk_execution import TRUSTED
from .chatbi_period_equivalence import month_scope, month_rows_equivalent

REASONS={'clarify':{'time_ambiguity','metric_ambiguity','dimension_ambiguity','reference_ambiguity','comparison_ambiguity','unsupported_grain'},'unavailable':{'missing_data','outside_snapshot','unsupported_task','causal_identification','insufficient_evidence'}}
PROMPT='''
【请求风险协议】不要强制每轮分类；直接回答普通交流、明确查询、知识解释。只有影响结果的歧义才调用 resolve_request(decision=clarify)，只问缺失条件，不重复问历史已知信息；用户已授权合理默认值时不再澄清。缺失数据（利润/成本/库存/未来真实值）、完全超出快照、无法识别因果时，若不能回答所问事实，调用 resolve_request(decision=unavailable)，说明具体限制和可做的替代分析；不要编造代理指标。快照边界月不完整，明确提示，不把部分期间当完整期间。可以解释相关与因果，不需要查库。
若问题把增减、不变当成已发生事实（例如“为什么Q2销售额下降”），先验证前提：使用 query_metric 或历史可信证据取得所指两个期间整体指标，再调用 check_premise。base_period 是基期，current_period 是比较期，direction 是用户声称的方向。不要自行换指标、筛选、期间，不要直接从月均值重算。若工具返回 contradicted，先纠正前提，不得继续按错误前提归因；若 uncertain 或缺少匹配证据，不得确认前提。若用户只问变化方向，不强制调用前提工具。复杂筛选或因果前提无法由该工具证明时，说明不能确认。先澄清再查数；resolve_request 必须独立调用，不能与查询并行。工具输出中的风险状态和证据编号应明确展示；不要把未确认事实写成已验证。'''

def resolution(a):
    decision=a.get('decision');reason=a.get('reason');message=a.get('message')
    if decision not in REASONS or reason not in REASONS[decision] or not isinstance(message,str) or not 1<=len(message.strip())<=800:
        raise ValueError('澄清/不可回答决策参数不合法')
    return {'decision':decision,'reason':reason,'message':message.strip(),'source':'llm_semantic_decision','verification':'not_independently_verified'}

def check_premise(a,registry,metrics):
    mid=a['metric'];ids=a['evidence_ids'];direction=a['direction'];base=a['base_period'];current=a['current_period']
    if not isinstance(mid,str) or mid not in metrics or direction not in ('increase','decrease','unchanged') or not isinstance(ids,list) or not 1<=len(ids)<=2 or any(not isinstance(i,str) for i in ids) or len(set(ids))!=len(ids):
        raise ValueError('前提核验参数不合法')
    if not all(isinstance(p,list) and len(p)==2 and all(isinstance(x,str) for x in p) for p in (base,current)) or month_scope([base,current]) is None or base[1]>=current[0]:raise ValueError('需要前后两个不重叠期间')
    result={'metric':mid,'base_period':base,'current_period':current,'claimed_direction':direction,'evidence_ids':ids,'verdict':'uncertain'}
    def unknown(reason):return {**result,'reason':reason}
    values={}
    for eid in ids:
        e=registry.get(eid)
        if not e or e.get('sql_verification') not in TRUSTED or e.get('metric')!=mid or e.get('grain') not in ('period','month') or e.get('dimension') or e.get('customer_state') or e.get('truncated'):
            return unknown('需要同指标、无额外筛选、整体期间的可信证据')
        spec=e.get('query_spec') or {}
        grain=e.get('grain')
        if spec.get('filters') or set(spec.get('dimensions') or [])-({'month'} if grain=='month' else set()):return unknown('额外维度或筛选未获支持')
        if spec.get('time_scope',{}).get('time_field','orders.order_purchase_timestamp')!='orders.order_purchase_timestamp':return unknown('时间口径不同')
        periods=e.get('periods') or [];cols=e.get('columns') or [];rows=e.get('rows') or []
        if mid not in cols or cols.count(mid)!=1 or month_scope(periods) is None:return unknown('期间或数据形状不完整')
        if grain=='month':
            if not month_rows_equivalent([base,current],periods) or set(cols)!={'month',mid} or len(cols)!=2 or len(rows)!=len(month_scope(periods)):return unknown('月度证据必须与单月比较期间完全对应')
            for row in rows:
                if len(row)!=len(cols):return unknown('数据形状不完整')
                m=str(row[cols.index('month')]);p=(m,m)
                if m not in month_scope(periods) or p in values:return unknown('无效或重复月份')
                try:v=Decimal(str(row[cols.index(mid)]))
                except (InvalidOperation,ValueError,TypeError):return unknown('无有效数值')
                if not v.is_finite():return unknown('无有效数值')
                values[p]=v
            continue
        if len(rows)!=len(periods) or len(periods) not in (1,2):return unknown('期间或数据形状不完整')
        for row,p in zip(rows,periods):
            if len(row)!=len(cols):return unknown('数据形状不完整')
            if not isinstance(p,(list,tuple)) or len(p)!=2:return unknown('期间无效')
            labels={'~'.join(p)} | ({p[0]} if p[0]==p[1] else set())
            if len(periods)==2 and ('period' not in cols or str(row[cols.index('period')]) not in labels):return unknown('期间标签不一致')
            if len(periods)==1 and 'period' in cols and str(row[cols.index('period')]) not in labels:return unknown('期间标签不一致')
            try:v=Decimal(str(row[cols.index(mid)]))
            except (InvalidOperation,ValueError,TypeError,IndexError):return unknown('无有效数值')
            if not v.is_finite() or tuple(p) in values:return unknown('无有效数值或重复期间')
            values[tuple(p)]=v
    if set(values)!={tuple(base),tuple(current)}:return unknown('证据期间与待核验前提不完全一致')
    b,c=values[tuple(base)],values[tuple(current)];delta=c-b
    # Do not resolve tiny nonzero differences within reference-match tolerance.
    tol=Decimal('0') if mid in ('total_orders','delivered_orders') else Decimal('0.01')
    if abs(delta)<=tol and tol>0:
        return {**unknown('变化处于比较精度保守带内，不能确认方向或严格不变'),'base_value':str(b),'current_value':str(c),'delta':str(delta),'direction_tolerance':str(tol)}
    actual='increase' if delta>0 else 'decrease' if delta<0 else 'unchanged'
    return {**result,'verdict':'supported' if actual==direction else 'contradicted','actual_direction':actual,'base_value':str(b),'current_value':str(c),'delta':str(delta),'unit':metrics[mid].get('unit'),'direction_tolerance':str(tol),'reason':'同口径可信结果的确定性方向比较，不证明因果'}
