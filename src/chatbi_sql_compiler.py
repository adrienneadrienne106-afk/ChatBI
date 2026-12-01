"""V6.1.2: deterministic compiler for a deliberately bounded metric grammar.
No model SQL or free-form predicates enter this module. SQLGlot/readonly gate
remain mandatory in production; compiler correctness is not independent proof.
"""
from dataclasses import dataclass
from decimal import Decimal
from datetime import date
import re, json, hashlib
from .chatbi_context_v6 import snapshot_outside, check_sql_scope
from .chatbi_query_v6 import guard, result_table, check_population, metric_contracts
from .chatbi_query_spec import validate_standard_result
from .chatbi_service_v3 import measured
from .chatbi_cli import execute_query

REVISION = 'compiler-2'
MONTH = re.compile(r'20\d{2}-(?:0[1-9]|1[0-2])')
STATES = frozenset('AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split())
GRAINS = ('period','month','quarter','year')
TS='o.order_purchase_timestamp'
DELIVERED="o.order_status = 'delivered'"
VALID_TIME=(DELIVERED, f'{TS} IS NOT NULL', 'o.order_delivered_customer_date IS NOT NULL', f'o.order_delivered_customer_date >= {TS}')
ITEMS='JOIN order_items i ON i.order_id = o.order_id'
REVIEWS='JOIN order_reviews r ON r.order_id = o.order_id'
CUSTOMERS='LEFT JOIN customers c ON c.customer_id = o.customer_id'
CATEGORIES='LEFT JOIN products p ON p.product_id = i.product_id LEFT JOIN category_translation t ON t.product_category_name = p.product_category_name'
@dataclass(frozen=True)
class Rule:
    expression: str
    joins: str
    filters: tuple
    keys: tuple
    range_max: int | None = None

RULES={
 'total_orders': Rule('COUNT(*)','',(),('orders',)),
 'delivered_orders': Rule('COUNT(*)','',(DELIVERED,),('orders',)),
 'sales_amount': Rule('SUM(i.price)',ITEMS,(DELIVERED,),('orders','order_items')),
 'average_order_value': Rule('SUM(i.price) / NULLIF(COUNT(DISTINCT i.order_id), 0)',ITEMS,(DELIVERED,),('orders','order_items')),
 'average_fulfillment_days': Rule(f'AVG(TIMESTAMPDIFF(SECOND, {TS}, o.order_delivered_customer_date) / 86400.0)','',VALID_TIME,('orders',)),
 'negative_review_rate': Rule('100.0 * SUM(CASE WHEN r.review_score <= 2 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0)',REVIEWS,('r.review_score BETWEEN 1 AND 5',),('orders','order_reviews'),100),
 'late_delivery_rate': Rule('100.0 * SUM(CASE WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date) THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0)','',VALID_TIME+('o.order_estimated_delivery_date IS NOT NULL',),('orders',),100),
}
# Reviewed catalog contracts. Repeat metrics use a two-stage aggregate below.
RULES.update({
 'payment_amount': Rule('SUM(pay.payment_value)','JOIN order_payments pay ON pay.order_id = o.order_id',(DELIVERED,),('orders','order_payments')),
 'average_item_price': Rule('SUM(i.price) / NULLIF(COUNT(*), 0)',ITEMS,(DELIVERED,),('orders','order_items')),
 'ordering_users': Rule('COUNT(DISTINCT c.customer_unique_id)',CUSTOMERS,(),('orders','customers')),
 'purchasing_users': Rule('COUNT(DISTINCT c.customer_unique_id)',CUSTOMERS,(DELIVERED,),('orders','customers')),
 'repeat_users': Rule('COALESCE(SUM(CASE WHEN u.order_count >= 2 THEN 1 ELSE 0 END), 0)',CUSTOMERS,(DELIVERED,'c.customer_unique_id IS NOT NULL'),('orders','customers')),
 'repeat_rate': Rule('100.0 * SUM(CASE WHEN u.order_count >= 2 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0)',CUSTOMERS,(DELIVERED,'c.customer_unique_id IS NOT NULL'),('orders','customers'),100),
 'spend_per_user': Rule('SUM(i.price) / NULLIF(COUNT(DISTINCT c.customer_unique_id), 0)',ITEMS+' '+CUSTOMERS,(DELIVERED,),('orders','order_items','customers')),
 'items_sold': Rule('COUNT(*)',ITEMS,(DELIVERED,),('orders','order_items')),
 'sold_products': Rule('COUNT(DISTINCT i.product_id)',ITEMS,(DELIVERED,),('orders','order_items')),
 'active_sellers': Rule('COUNT(DISTINCT i.seller_id)',ITEMS,(DELIVERED,),('orders','order_items')),
 'delivery_rate': Rule("100.0 * SUM(CASE WHEN o.order_status = 'delivered' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0)",'',(),('orders',),100),
 'cancellation_rate': Rule("100.0 * SUM(CASE WHEN o.order_status = 'canceled' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0)",'',(),('orders',),100),
 'unavailable_rate': Rule("100.0 * SUM(CASE WHEN o.order_status = 'unavailable' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0)",'',(),('orders',),100),
 'average_review_score': Rule('AVG(r.review_score)',REVIEWS,('r.review_score BETWEEN 1 AND 5',),('orders','order_reviews'),5),
 'review_coverage': Rule('100.0 * COUNT(DISTINCT r.order_id) / NULLIF(COUNT(DISTINCT o.order_id), 0)','LEFT JOIN order_reviews r ON r.order_id = o.order_id AND r.review_score BETWEEN 1 AND 5',(),('orders','order_reviews'),100),
})
COUNT_METRICS=frozenset(('total_orders','delivered_orders','ordering_users','purchasing_users','repeat_users','items_sold','sold_products','active_sellers'))
REPEAT_METRICS=frozenset(('repeat_users','repeat_rate'))
PKS={'order_payments':['order_id','payment_sequential'],'orders':['order_id'],'order_items':['order_id','order_item_id'],'order_reviews':['review_id','order_id'],'customers':['customer_id'],'products':['product_id'],'category_translation':['product_category_name']}
CONTRACT_FIELDS=('metric_id','definition','formula','source_tables','grain','filters','time_field','unit')
def fingerprint(m):
    return hashlib.sha256(json.dumps({k:m.get(k) for k in CONTRACT_FIELDS},ensure_ascii=False,sort_keys=True).encode()).hexdigest()
# Fingerprints of reviewed version 1.0 catalog contracts, not model-supplied data.
CONTRACT_HASHES = {'total_orders': '52920e2677bca1bf10e7687d02af267ec79b6a00d742919d91ac5a62c4a1b621', 'delivered_orders': '311cc9ca7fbe391bec58dc958dc73d8a7a4731c96116412aa5723aead5fca9c3', 'sales_amount': 'a0e01b65fc63fb36005c04050a48186bde5db733e91f89f00535d2ca264ac003', 'average_order_value': '1e51f6ebb2e27a823e516e939d712ae1b46a8eea89268804531a9a8012c72ddc', 'average_fulfillment_days': '81cdc365b5020855bebc5a6a60be99b52d525c85204373067ae2e7e53eb83e49', 'late_delivery_rate': 'd742f5ba52e40e024c84f733503bdd000be78c1301805c89edb5e3bdf59f8be9', 'negative_review_rate': '1495479f0a451b59231205f271d6f0a1ee99ecd861d94b4505e65059e363306e'}

CONTRACT_HASHES.update({'payment_amount': '0a5da2d8ddd88880804d50793a7cccdcbe837869e37ee0c85f64e25e00fd0dba', 'average_item_price': '25030868a5c510425db55b8130aaaf5749f8c9ea5d8f4ac88f20f5e6c38bee43', 'ordering_users': '8d9361c39d8d803974896795955b38a2855a45009848c9b2f2b455a801d75068', 'purchasing_users': 'bb4fea16caf4309c4cce1250289bb73f10967f6a6c8e0e12c18f231ead64caac', 'repeat_users': '9be1746c6ce83ba414a99e2ce46383e547667173c5a80c1bbd396624728c7e75', 'repeat_rate': '2e5b25c9eb3f961f5279ce6207c72fe184820236ca89d3ed916271ab733da36b', 'spend_per_user': '6b6cfa337a2294f58a7aaa3dfb7272edc20e0fcb6d8dd73e03229f4e1f65bcd8', 'items_sold': 'b104cb114e8243e77749a36bf1807b28af48e63a4b23469cf4b2695fc9b51209', 'sold_products': '749cdbcd576803e49f6698245bb2b0293906ca41cc991fc41e1832239f42bb22', 'active_sellers': '6fe58e2d869ac7b690062015f8accaac6b10413d91fccceb4c2297099dc3cbd1', 'delivery_rate': '9bc073d5a7e0efbc690656712965382359366f096ba372a7ff22184c6add45ff', 'cancellation_rate': '21daad51037ee7610ac18a00ee6127dd405cf7fc6bcf82b1deb2ac8a9779eaa7', 'unavailable_rate': 'ae69d0b23c8b02bb7a4f812d090ed3a94c48860d141432838a2fbafdd47ad98b', 'average_review_score': 'f71a05df18eb14e31b7590059f2078d5c8e099433dd161466b1363b7d581f027', 'review_coverage': '884280c28139c8ddb91ad345de2b75dd84efd25d0761cccda1ee6d6dec4cb08c'})

class CompileError(ValueError): pass

def canonical_periods(periods):
    if not isinstance(periods,(tuple,list)) or not 1<=len(periods)<=2: raise CompileError('需要一至两个期间')
    out=[]
    for p in periods:
        if not isinstance(p,(tuple,list)) or len(p)!=2 or any(not isinstance(v,str) or not MONTH.fullmatch(v) for v in p) or p[0]>p[1]: raise CompileError('非法期间')
        out.append(tuple(p))
    out.sort()
    if len(out)==2 and out[0][1]>=out[1][0]: raise CompileError('期间不得重叠')
    return tuple(out)

def next_month(m):
    y,n=map(int,m.split('-')); return date(y+(n==12),1 if n==12 else n+1,1).isoformat()

def label(m,grain):
    if grain=='month': return m
    if grain=='year': return m[:4]
    if grain=='quarter': return f'{m[:4]}Q{(int(m[-2:])-1)//3+1}'
    raise CompileError('非法粒度')

def months(a,b):
    while a<=b:
        yield a; a=next_month(a)[:7]

def scope_for(periods):
    return {'state':'confirmed','periods':[list(p) for p in periods],'time_field':'orders.order_purchase_timestamp','source_questions':[],'inherited':False}

@dataclass(frozen=True)
class Plan:
    metric: str
    periods: tuple
    grain: str
    dimension: str | None
    state: str | None
    sql: str
    columns: tuple
    coverage_note: str

CALENDAR={'month':f"DATE_FORMAT({TS}, '%Y-%m')",'quarter':f"CONCAT(YEAR({TS}), 'Q', QUARTER({TS}))",'year':f'CAST(YEAR({TS}) AS CHAR)'}
DIMENSIONS={'state':"COALESCE(c.customer_state, 'unknown')",'category':"COALESCE(t.product_category_name_english, p.product_category_name, 'unknown')"}

def compile_plans(metric,periods,grain,knowledge,*,dimension=None,customer_state=None):
    """Compile only reviewed grammar. Values interpolated are validated closed
    enums/ISO dates; no raw model text, SQL fragments, identifier or arbitrary filters.
    """
    if not isinstance(metric,str) or metric not in RULES: raise CompileError('指标尚未纳入确定性编译器')
    if grain not in GRAINS: raise CompileError('非法粒度')
    if dimension not in (None,'state','category'): raise CompileError('未支持该业务维度')
    if dimension=='category' and metric!='sales_amount': raise CompileError('当前品类编译仅支持商品销售额，避免改变订单或评价粒度')
    if dimension and grain!='period': raise CompileError('暂不支持时间与业务维度交叉分组')
    if customer_state is not None and (not isinstance(customer_state,str) or customer_state not in STATES): raise CompileError('客户州必须为巴西有效州代码')
    p=canonical_periods(periods)
    for one in p:
        if msg:=snapshot_outside(scope_for((one,)),knowledge): raise CompileError(msg)
    if dimension and len(p)!=1: raise CompileError('业务维度编译暂支持单一期间')
    if grain!='period' and len(p)==2 and label(p[0][1],grain)==label(p[1][0],grain): raise CompileError('两个期间落入相同时间分组，请改用期间整体比较')
    cat={m['metric_id']:m for m in knowledge['metrics']['metrics']};m=cat.get(metric)
    if not m or fingerprint(m)!=CONTRACT_HASHES[metric]: raise CompileError('指标契约已变更，需重新审核编译规则')
    rule=RULES[metric]; joins=[rule.joins] if rule.joins else []; keys=list(rule.keys)
    if (dimension=='state' or customer_state is not None) and 'customers' not in keys: joins.append(CUSTOMERS);keys.append('customers')
    if dimension=='category': joins.append(CATEGORIES);keys.extend(('products','category_translation'))
    schema=knowledge['schema']['tables']
    if any(schema.get(t,{}).get('primary_key')!=PKS[t] for t in keys): raise CompileError('知识库关联主键契约不匹配')
    filters=list(rule.filters)
    if customer_state is not None: filters.append(f"c.customer_state = '{customer_state}'")
    group= DIMENSIONS[dimension] if dimension else CALENDAR.get(grain)
    alias=dimension or (grain if grain!='period' else None)
    plans=[]
    for ps in [(x,) for x in p] if grain=='period' else [p]:
        s=scope_for(ps)
        if msg:=snapshot_outside(s,knowledge): raise CompileError(msg)
        ranges=[f"({TS} >= '{a}-01' AND {TS} < '{next_month(b)}')" for a,b in ps]
        where=' AND '.join(['('+' OR '.join(ranges)+')']+filters)
        proj=(f'{group} AS {alias}, ' if group else '')+f'{rule.expression} AS {metric}'
        if metric in REPEAT_METRICS:
            # Do not expose consumer IDs. Count orders within each requested group,
            # then aggregate consumers, never average monthly repeat rates.
            inner=f"SELECT {(group+' AS '+alias+', ') if group else ''}c.customer_unique_id AS consumer_key, COUNT(*) AS order_count FROM orders o {' '.join(joins)} WHERE {where} GROUP BY {(group+', ') if group else ''}c.customer_unique_id"
            sql=f"SELECT {('u.'+alias+' AS '+alias+', ') if group else ''}{rule.expression} AS {metric} FROM ({inner}) u"
            if group: sql+=f' GROUP BY u.{alias} ORDER BY {alias}'
        else:
            sql=f"SELECT {proj} FROM orders o {' '.join(joins)} WHERE {where}"
            if group: sql+=f' GROUP BY {group} ORDER BY {alias}' 
        sql+=' LIMIT 101'
        note='历史快照覆盖不等于样本完整；边界期间可能不完整。'
        snap=knowledge.get('data_quality',{}).get('snapshot',{})
        if snap and any(a+'-01'<=snap.get('order_purchase_min','')[:10] or next_month(b)>snap.get('order_purchase_max','')[:10] for a,b in ps):
            note='请求含历史快照边界或未覆盖月份；仅统计实际有记录部分，不代表完整期间。'
        plans.append(Plan(metric,ps,grain,dimension,customer_state,sql,((alias,metric) if alias else (metric,)),note))
    return plans

def execute_plan(plan,knowledge,password,spec=None,*,guard_fn=guard,scope_fn=check_sql_scope,execute_fn=execute_query,population_fn=check_population):
    """Default functions are production guards. Injection only for offline tests.
    No fallback to generated SQL after compilation/validation/execution failure.
    """
    events=[]; out={'status':'error','sql':plan.sql,'events':events,'attempts':[], 'sql_verification':'not_run','execution_path':'deterministic_compiler','compiler_revision':REVISION,'periods':[list(p) for p in plan.periods],'dimension':plan.dimension,'customer_state':plan.state}
    stage='compiler_guard'
    try:
        with measured(events,stage):
            sql=guard_fn(plan.sql,knowledge['schema']['tables'])
            scope_fn(sql,scope_for(plan.periods),require_full=True)
            population_fn(sql,metric_contracts(knowledge['metrics']['metrics'],plan.metric),plan.metric)
        out['sql']=sql; out['sql_verification']='compiled_contract_and_safety_checked'
        out['attempts'].append({'sql':sql,'status':'executing'})
        stage='database'
        with measured(events,stage): cols,rows,trunc=execute_fn(password,sql)
        stage='result_validation'
        with measured(events,stage):
            if tuple(cols)!=plan.columns or trunc or not rows or any(len(r)!=len(cols) for r in rows): raise CompileError('编译结果缺少指定字段或有效完整数据')
            vals=[r[-1] for r in rows]
            if any(v is None for v in vals): raise CompileError('指标无有效样本或分母，不用零替代')
            for v in vals:
                if isinstance(v,bool) or not Decimal(str(v)).is_finite(): raise CompileError('指标数值非法')
                n=Decimal(str(v)); rule=RULES[plan.metric]
                if n<0 or (plan.metric in COUNT_METRICS and n!=n.to_integral_value()) or (plan.metric=='average_review_score' and n<1) or (rule.range_max is not None and n>rule.range_max): raise CompileError('指标超出合理值域')
            if plan.dimension:
                if len({r[0] for r in rows})!=len(rows): raise CompileError('业务分组重复')
            elif spec is not None: validate_standard_result(spec,cols,rows,trunc,(plan.metric,))
            elif plan.grain=='period' and len(rows)!=1: raise CompileError('期间整体只能返回一行')
            rows,numeric=result_table(cols,rows)
            if numeric!=[plan.metric]: raise CompileError('编译结果数值列不匹配')
        m=next(x for x in knowledge['metrics']['metrics'] if x['metric_id']==plan.metric)
        out.update(status='success',columns=list(cols),rows=rows,numeric=numeric,truncated=False,interpretation=m['definition']+'；按下单时间'+str(out['periods'])+'；'+('客户州='+plan.state+'；' if plan.state else '')+plan.coverage_note,metric_contract={k:m.get(k) for k in CONTRACT_FIELDS})
        out['attempts'][-1]['status']='success'
    except Exception as e:
        if out['attempts']: out['attempts'][-1]['status']='error'
        out.update(error_stage=stage,error_type=type(e).__name__,error_detail=str(e)[:240] if isinstance(e,ValueError) else f'{stage}: {type(e).__name__}')
    return out
