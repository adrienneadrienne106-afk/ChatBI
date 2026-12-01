"""Strict keyed alignment of independently compiled aggregate evidence.
No SQL generation, query, or arithmetic across measures; never imputes missing keys.
"""
from decimal import Decimal, InvalidOperation
from .chatbi_sql_compiler import RULES, CONTRACT_HASHES, fingerprint, canonical_periods, label, months


def align_evidence(items, *, allow_benchmark_llm=False):
    if not isinstance(items,(tuple,list)) or not 2<=len(items)<=4:raise ValueError('需要2至4份独立标准指标证据')
    if len({e.get('id') for e in items})!=len(items):raise ValueError('证据编号重复')
    first=items[0];ps=canonical_periods(first.get('periods'));grain=first.get('grain');dim=first.get('dimension');state=first.get('customer_state')
    if grain not in ('period','month','quarter','year') or dim not in (None,'state','category') or dim and (grain!='period' or len(ps)!=1):raise ValueError('不支持的对齐粒度')
    key=dim or (grain if grain!='period' else 'period' if len(ps)==2 else None)
    allowed=({label(m,grain) for a,b in ps for m in months(a,b)} if grain!='period' else {a+'~'+b for a,b in ps} if key=='period' else None)
    by_metric={};source_ids={};units={};llm_source=False;all_trusted=True
    from .chatbi_risk_execution import TRUSTED
    for e in items:
        mid=e.get('metric');contract=e.get('metric_contract')
        compiled=e.get('execution_path')=='deterministic_compiler' and e.get('sql_verification')=='compiled_contract_and_safety_checked'
        llm=allow_benchmark_llm and e.get('execution_path')=='benchmark_llm_standard'
        if (not e.get('id') or e.get('status')!='success' or e.get('truncated') or not (compiled or llm) or mid not in RULES or not isinstance(contract,dict) or fingerprint(contract)!=CONTRACT_HASHES[mid]):raise ValueError('仅接受当前契约可核对的完整标准证据')
        llm_source|=bool(llm);all_trusted&=e.get('sql_verification') in TRUSTED
        if (canonical_periods(e.get('periods')),e.get('grain'),e.get('dimension'),e.get('customer_state'))!=(ps,grain,dim,state):raise ValueError('期间、粒度或区域筛选不一致，不得合并')
        if mid in by_metric:raise ValueError('指标重复')
        cols=e.get('columns');rows=e.get('rows');expected=[key,mid] if key else [mid]
        if cols!=expected or e.get('numeric')!=[mid] or not rows or len(rows)>100 or (key is None and len(rows)!=1):raise ValueError('证据结果形状不符合标准')
        data={}
        for row in rows:
            if len(row)!=len(expected):raise ValueError('无效证据行')
            g=str(row[0]) if key else 'ALL';v=row[-1]
            try:valid=v is not None and not isinstance(v,bool) and Decimal(str(v)).is_finite()
            except (InvalidOperation,ValueError,TypeError):valid=False
            if not valid or g in data or (allowed is not None and g not in allowed):raise ValueError('重复、缺失或越界的分组值')
            data[g]=v
        if key=='period' and set(data)!=allowed:raise ValueError('两期证据不完整')
        if by_metric and set(data)!=set(next(iter(by_metric.values()))):raise ValueError('分组集合不一致，不填零、不静默丢弃分组')
        by_metric[mid]=data;source_ids[mid]=e['id'];units[mid]=contract.get('unit')
    keys=sorted(next(iter(by_metric.values())))
    # Explicitly retain the distinction between matching observed keys and complete calendar coverage.
    note='按相同期间、粒度、区域和分组键对齐独立计算结果；各指标保留自身统计总体与分母。未做因果或比例推导。不同查询不保证共享事务快照。'
    if allowed is not None and set(keys)!=allowed:note+='仅覆盖共同实际返回的分组，不能视为完整日历。'
    return {'status':'success','columns':([key] if key else [])+list(by_metric),'rows':[([g] if key else [])+[v[g] for v in by_metric.values()] for g in keys], 'numeric':list(by_metric),'metric':None,'grain':grain,'periods':[list(p) for p in ps],'dimension':dim,'customer_state':state,'truncated':False,'interpretation':note,'execution_path':'benchmark_evidence_alignment' if llm_source else 'deterministic_evidence_alignment','sql_verification':('bounded_business_contract_checked' if all_trusted else 'business_semantics_unconfirmed') if llm_source else 'aligned_compiler_evidence','source_evidence_ids':source_ids,'units':units,'risk_execution':{'risk':'low','action':'align_existing_evidence','reason':'同范围完整聚合键一致；不验证因果'}}
