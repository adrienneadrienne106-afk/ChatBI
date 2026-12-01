"""Reviewed delivery-duration / review association tool. No free SQL or text filters.
Counts distinct eligible delivered orders and valid review records separately.
"""
from decimal import Decimal
from .chatbi_sql_compiler import (canonical_periods, scope_for, next_month, STATES, PKS,
    CONTRACT_HASHES, fingerprint, VALID_TIME, CUSTOMERS, TS, months)
from .chatbi_context_v6 import snapshot_outside, check_sql_scope
from .chatbi_query_v6 import guard, result_table
from .chatbi_cli import execute_query
from .chatbi_service_v3 import measured

DEFAULT_PERIOD=('2017-01','2018-08')
BINS=('0-3天','3-7天','7-14天','14天以上')
DESC='按下单时间，已送达且下单和送达时间有效、送达不早于下单；分箱为[0,3]、(3,7]、(7,14]、(14,+∞)天。订单数按订单去重，评价数按1至5分有效评价记录计数，差评数为1至2分记录数，差评率=差评数/评价数×100。无评价时差评率缺失。该指标为有效配送订单子总体的条件差评率，不是全状态标准差评率。只说明描述性关联，不识别因果。'

def compile_delivery(period,knowledge,*,customer_state=None,grain='period'):
    p=canonical_periods([period]); a,b=p[0]
    if grain not in ('period','month'): raise ValueError('仅支持整体或按月分桶')
    if grain=='month' and len(list(months(a,b)))*len(BINS)>100: raise ValueError('分组可能超过100行，请缩短明确期间或改为整体分桶')
    if customer_state is not None and (not isinstance(customer_state,str) or customer_state not in STATES): raise ValueError('客户州必须为有效巴西州代码')
    if msg:=snapshot_outside(scope_for(p),knowledge): raise ValueError(msg)
    schema=knowledge['schema']['tables'];keys=['orders','order_reviews']+(['customers'] if customer_state else [])
    if any(schema.get(t,{}).get('primary_key')!=PKS[t] for t in keys):raise ValueError('关联主键契约不匹配')
    cat={x['metric_id']:x for x in knowledge['metrics']['metrics']}
    for m in ('average_fulfillment_days','negative_review_rate'):
        if m not in cat or fingerprint(cat[m])!=CONTRACT_HASHES[m]:raise ValueError('指标契约已变更，需重新审核分析工具')
    d=f'TIMESTAMPDIFF(SECOND, {TS}, o.order_delivered_customer_date)'
    bin_expr=f"CASE WHEN {d} <= 259200 THEN '{BINS[0]}' WHEN {d} <= 604800 THEN '{BINS[1]}' WHEN {d} <= 1209600 THEN '{BINS[2]}' ELSE '{BINS[3]}' END"
    cal=f"DATE_FORMAT({TS}, '%Y-%m')"
    where=[f"{TS} >= '{a}-01'",f"{TS} < '{next_month(b)}'",*VALID_TIME]
    if customer_state:where.append(f"c.customer_state = '{customer_state}'")
    sql=(f"SELECT {cal+' AS month, ' if grain=='month' else ''}{bin_expr} AS group_name, "
         "COUNT(DISTINCT o.order_id) AS delivered_orders, COUNT(r.review_score) AS review_count, "
         "SUM(CASE WHEN r.review_score IN (1,2) THEN 1 ELSE 0 END) AS negative_count "
         "FROM orders o LEFT JOIN order_reviews r ON r.order_id=o.order_id AND r.review_score BETWEEN 1 AND 5 "
         f"{CUSTOMERS if customer_state else ''} WHERE {' AND '.join(where)} GROUP BY "
         f"{cal+', ' if grain=='month' else ''}{bin_expr} LIMIT 101")
    cols=(['month'] if grain=='month' else [])+['group_name','delivered_orders','review_count','negative_count']
    return sql,cols,p

def analyze_delivery(period,knowledge,password,*,customer_state=None,grain='period',guard_fn=guard,scope_fn=check_sql_scope,execute_fn=execute_query):
    events=[];out={'status':'error','events':events,'execution_path':'deterministic_delivery_analysis','sql_verification':'not_run','dimension':'group_name','customer_state':customer_state};stage='analysis_guard'
    try:
        with measured(events,stage):
            sql,expected,p=compile_delivery(period,knowledge,customer_state=customer_state,grain=grain)
            out['sql']=sql
            sql=guard_fn(sql,knowledge['schema']['tables']);scope_fn(sql,scope_for(p),require_full=True)
            out['sql']=sql
        stage='database'
        with measured(events,stage):cols,rows,truncated=execute_fn(password,sql)
        stage='result_validation'
        with measured(events,stage):
            if list(cols)!=expected or not rows or truncated or len(rows)>100:raise ValueError('分桶查询结果为空、不完整或字段异常')
            seen=set(); checked=[];offset=int(grain=='month');allowed_months=set(months(*p[0]));valid_reviews=0
            for row in rows:
                if len(row)!=len(cols):raise ValueError('结果行形状异常')
                key=tuple(row[:offset+1]);g=row[offset]
                if key in seen or g not in BINS or (offset and row[0] not in allowed_months):raise ValueError('重复或非法分组')
                seen.add(key);counts=[]
                for v in row[offset+1:]:
                    if isinstance(v,bool) or v is None:raise ValueError('非法计数')
                    n=Decimal(str(v))
                    if not n.is_finite() or n<0 or n!=n.to_integral_value():raise ValueError('非法计数')
                    counts.append(int(n))
                orders,reviews,bad=counts
                if orders<=0 or bad>reviews:raise ValueError('分组总体或差评计数非法')
                valid_reviews+=reviews
                checked.append([*key,*counts,Decimal(bad)*100/Decimal(reviews) if reviews else None])
            if not valid_reviews:raise ValueError('指定期间没有有效评价，不能分析差评率关联')
            checked.sort(key=lambda r:(r[0] if offset else '',BINS.index(r[offset])))
            cols=expected+['negative_review_rate'];rows,numeric=result_table(cols,checked)
            if numeric!=expected[offset+1:]+['negative_review_rate']:raise ValueError('数值输出契约不匹配')
        out.update(status='success',columns=cols,rows=rows,numeric=numeric,truncated=False,sql_verification='compiled_contract_and_safety_checked',periods=[list(x) for x in p],interpretation=DESC+'；范围 '+str(p[0])+'；'+('客户州 '+customer_state if customer_state else '全站')+'；历史快照不保证所有月份完整。',risk_execution={'risk':'low','action':'deterministic_analysis','reason':'固定分桶与计数契约；结论仅为描述性关联'})
    except Exception as exc:
        out.update(error_stage=stage,error_detail=str(exc)[:300] if isinstance(exc,ValueError) else type(exc).__name__)
    return out
