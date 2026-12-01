"""Conservative status recovery: only a known pre-SQL rejected period/region request
whose exact scopes subsequently succeeded. Never erase audit events or general errors.
"""
from .chatbi_fact_bank import TRUSTED
from .chatbi_sql_compiler import canonical_periods

def recovered_parameter_errors(trace,evidence,views,cv,budget):
    try:
        if cv.get('status')!='verified_fact_report' or cv.get('candidate_status')!='verified_fact_report' or cv.get('completeness',{}).get('status')!='satisfied_declared_contract':return []
        if cv.get('plan_review',{}).get('status') not in ('added','no_additions','not_applicable'):return []
        if budget is not None and budget.wire().get('denied'):return []
        if any(e.get('sql_verification') not in TRUSTED or e.get('truncated') for e in views):return []
        errors=[(i,t) for i,t in enumerate(trace) if t.get('status')!='success']
        if not errors:return []
        out=[];used=set(cv.get('used_evidence_ids',[]))
        for i,t in errors:
            a=t.get('args') or {}
            if t.get('tool')!='query_metric' or t.get('result',{}).get('error')!='业务维度编译暂支持单一期间' or a.get('dimension') not in ('state','category'):return []
            ps=canonical_periods(a['periods'])
            if len(ps)!=2:return []
            ids=[]
            for p in ps:
                matches=[e for e in evidence if e.get('id') in used and e.get('status')=='success' and not e.get('truncated') and e.get('sql_verification') in TRUSTED and e.get('metric')==a.get('metric') and e.get('dimension')==a.get('dimension') and e.get('customer_state')==a.get('customer_state') and e.get('grain')==a.get('grain') and canonical_periods(e['periods'])==(p,) and any(z.get('status')=='success' and z.get('result',{}).get('id')==e['id'] for z in trace[i+1:])]
                if len(matches)!=1:return []
                ids.append(matches[0]['id'])
            out.append({'trace_index':i,'reason':'分期参数拒绝后，精确匹配的两期可信查询均成功并用于报告','evidence_ids':ids})
        return out
    except (ValueError,TypeError,KeyError,ArithmeticError):return []
