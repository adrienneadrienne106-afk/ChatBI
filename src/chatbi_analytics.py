"""Deterministic Olist analytics. Fixed SELECTs; never executes model-generated SQL."""
from contextlib import contextmanager
from decimal import Decimal, ROUND_HALF_UP
from datetime import date

MONTHS=[f'{y}-{m:02}' for y in (2017,2018) for m in range(1,13) if y==2017 or m<=8]
D=Decimal
CENT=D('0.01')
def dec(v): return D(str(v if v is not None else 0))
def money(v): return dec(v).quantize(CENT,rounding=ROUND_HALF_UP)
def next_month(m):
    y,n=map(int,m.split('-')); return f'{y+(n==12)}-{1 if n==12 else n+1:02}-01'
def bounds(start,end):
    if start not in MONTHS or end not in MONTHS or start>end: raise ValueError('请选择2017-01至2018-08内的完整月份，起始不晚于结束')
    return start+'-01',next_month(end)
def rate(new,old): return (dec(new)-dec(old))/dec(old)*100 if dec(old)!=0 else None

# Orders and item aggregates are deliberately separate; no payment/review join fan-out.
ORDER_SQL='''SELECT COUNT(*) AS total_orders,
COALESCE(SUM(CASE WHEN o.order_status='delivered' THEN 1 ELSE 0 END),0) AS delivered_orders,
COUNT(DISTINCT CASE WHEN o.order_status='delivered' THEN c.customer_unique_id END) AS purchasing_users
FROM orders o LEFT JOIN customers c ON c.customer_id=o.customer_id
WHERE o.order_purchase_timestamp >= %s AND o.order_purchase_timestamp < %s'''
SALES_SQL='''SELECT COALESCE(SUM(i.price),0) AS sales_amount, COUNT(DISTINCT o.order_id) AS sales_orders,
COUNT(*) AS items_sold
FROM orders o JOIN order_items i ON i.order_id=o.order_id
WHERE o.order_status='delivered' AND o.order_purchase_timestamp >= %s AND o.order_purchase_timestamp < %s'''
MONTH_SQL='''WITH order_m AS (
SELECT SUBSTR(o.order_purchase_timestamp,1,7) AS month, COUNT(*) AS total_orders,
SUM(CASE WHEN o.order_status='delivered' THEN 1 ELSE 0 END) AS delivered_orders,
COUNT(DISTINCT CASE WHEN o.order_status='delivered' THEN c.customer_unique_id END) AS purchasing_users
FROM orders o LEFT JOIN customers c ON c.customer_id=o.customer_id
WHERE o.order_purchase_timestamp >= %s AND o.order_purchase_timestamp < %s GROUP BY SUBSTR(o.order_purchase_timestamp,1,7)
), sale_m AS (
SELECT SUBSTR(o.order_purchase_timestamp,1,7) AS month, SUM(i.price) AS sales_amount, COUNT(DISTINCT o.order_id) AS sales_orders, COUNT(*) AS items_sold
FROM orders o JOIN order_items i ON i.order_id=o.order_id
WHERE o.order_status='delivered' AND o.order_purchase_timestamp >= %s AND o.order_purchase_timestamp < %s GROUP BY SUBSTR(o.order_purchase_timestamp,1,7)
) SELECT a.month,a.total_orders,a.delivered_orders,a.purchasing_users,COALESCE(b.sales_amount,0) AS sales_amount,COALESCE(b.sales_orders,0) AS sales_orders,COALESCE(b.items_sold,0) AS items_sold
FROM order_m a LEFT JOIN sale_m b ON a.month=b.month ORDER BY a.month'''
DIMENSIONS={
 'state':("COALESCE(c.customer_state,'unknown')",'LEFT JOIN customers c ON c.customer_id=o.customer_id'),
 'category':("COALESCE(t.product_category_name_english,p.product_category_name,'unknown')",'LEFT JOIN products p ON p.product_id=i.product_id LEFT JOIN category_translation t ON t.product_category_name=p.product_category_name'),
}
def dim_sql(dim):
    expr,join=DIMENSIONS[dim]
    return f'''SELECT {expr} AS dimension_value, SUM(i.price) AS sales_amount, COUNT(DISTINCT o.order_id) AS sales_orders
FROM orders o JOIN order_items i ON i.order_id=o.order_id {join}
WHERE o.order_status='delivered' AND o.order_purchase_timestamp >= %s AND o.order_purchase_timestamp < %s
GROUP BY {expr} ORDER BY sales_amount DESC, dimension_value'''

@contextmanager
def mysql_reader(password):
    import pymysql
    conn=pymysql.connect(host='127.0.0.1',port=3306,user='chatbi_reader',password=password,database='olist',charset='utf8mb4',connect_timeout=10,read_timeout=30,write_timeout=10,autocommit=False,cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            cur.execute('SET SESSION MAX_EXECUTION_TIME = 15000')
            cur.execute('START TRANSACTION READ ONLY')
            def read(sql,params):
                cur.execute(sql,params); return list(cur.fetchall())
            yield read
    finally:
        try: conn.rollback()
        finally: conn.close()

def enrich(row):
    r=dict(row); r['sales_amount']=money(r['sales_amount']); n=int(r['sales_orders']); r['sales_orders']=n
    r['average_order_value']=money(r['sales_amount']/n) if n else None
    return r

def period(read,start,end):
    b=bounds(start,end); return enrich({**read(ORDER_SQL,b)[0],**read(SALES_SQL,b)[0]})
def monthly(read,start,end):
    b=bounds(start,end); lookup={str(r['month']):enrich(r) for r in read(MONTH_SQL,b+b)}
    # Missing month is NOT treated as a zero-business month.
    rows=[lookup.get(m,{'month':m,'sales_amount':None,'total_orders':None,'delivered_orders':None,'sales_orders':None,'purchasing_users':None,'items_sold':None,'average_order_value':None}) for m in MONTHS if start<=m<=end]
    for i,r in enumerate(rows):
        old=rows[i-1]['sales_amount'] if i else None; new=r['sales_amount']
        r['mom_pct']=rate(new,old) if old is not None and new is not None else None
    return rows

def dimensions(read,dim,start,end):
    return [enrich(r) for r in read(dim_sql(dim),bounds(start,end))]

def decompose(base,current):
    s0,s1=money(base['sales_amount']),money(current['sales_amount']); n0,n1=dec(base['sales_orders']),dec(current['sales_orders']); delta=s1-s0
    if n0<=0 or n1<=0: return {'delta':delta,'change_pct':rate(s1,s0),'order_effect':None,'aov_effect':None,'aov_base':None if n0<=0 else s0/n0,'aov_current':None if n1<=0 else s1/n1,'residual':None}
    p0,p1=s0/n0,s1/n1
    # Symmetric two-factor decomposition; use unrounded AOV; allocate rounding remainder to AOV effect.
    oe=money((n1-n0)*(p0+p1)/2); pe=delta-oe
    return {'delta':delta,'change_pct':rate(s1,s0),'order_effect':oe,'aov_effect':pe,'aov_base':p0,'aov_current':p1,'residual':delta-oe-pe}

def contribution(base,current,expected_delta):
    b={r['dimension_value']:money(r['sales_amount']) for r in base}; c={r['dimension_value']:money(r['sales_amount']) for r in current}
    rows=[{'dimension_value':k,'base_sales':b.get(k,D(0)),'current_sales':c.get(k,D(0)),'delta':c.get(k,D(0))-b.get(k,D(0))} for k in b.keys()|c.keys()]
    losses=-sum((r['delta'] for r in rows if r['delta']<0),D(0)); gains=sum((r['delta'] for r in rows if r['delta']>0),D(0))
    for r in rows:
        r['loss_share_pct']=(-r['delta']/losses*100) if r['delta']<0 and losses else None
        r['gain_share_pct']=(r['delta']/gains*100) if r['delta']>0 and gains else None
    return {'rows':sorted(rows,key=lambda r:(r['delta'],str(r['dimension_value']))),'losses':losses,'gains':gains,'net':gains-losses,'residual':money(expected_delta)-(gains-losses)}

def compare(read,base,current):
    if base>=current: raise ValueError('基准月必须早于分析月')
    a,b=period(read,base,base),period(read,current,current)
    if not a['total_orders'] or not b['total_orders']: raise ValueError('基准月或分析月没有订单记录，无法区分数据缺失与真实零业务')
    d=decompose(a,b)
    return {'base_month':base,'current_month':current,'base':a,'current':b,'decomposition':d,'dimensions':{k:contribution(dimensions(read,k,base,base),dimensions(read,k,current,current),d['delta']) for k in DIMENSIONS}}

def dashboard(read,start,end):
    return {'start':start,'end':end,'kpi':period(read,start,end),'monthly':monthly(read,start,end),'dimensions':{k:dimensions(read,k,start,end) for k in DIMENSIONS}}
