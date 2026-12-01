"""Independent CSV/pandas oracle versus generated SQL on SQLite compatibility DB.
Not MySQL validation: SQLite adapts MySQL date functions and floating precision.
Does not call API, does not write to user MySQL, does not export raw identifiers.
"""
import sys,sqlite3,json,math,re,time
from pathlib import Path
from datetime import datetime
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_sql_compiler import compile_plans, RULES, next_month
from src.chatbi_cli import load_knowledge
K=load_knowledge();RAW=ROOT/'data'/'raw';conn=sqlite3.connect(':memory:')
# Register only the MySQL scalar functions used by the fixed compiler grammar.
conn.create_function('YEAR',1,lambda v:int(v[:4]) if v else None)
conn.create_function('QUARTER',1,lambda v:(int(v[5:7])-1)//3+1 if v else None)
conn.create_function('DATE_FORMAT',2,lambda v,f:datetime.fromisoformat(v).strftime(f) if v else None)
conn.create_function('CONCAT',-1,lambda *args:''.join(map(str,args)) if all(x is not None for x in args) else None)
conn.create_function('TIMESTAMPDIFF',3,lambda unit,a,b:int((datetime.fromisoformat(b)-datetime.fromisoformat(a)).total_seconds()) if a and b and unit=='SECOND' else None)
files={
 'orders':('olist_orders_dataset.csv',['order_id','customer_id','order_status','order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date']),
 'order_items':('olist_order_items_dataset.csv',['order_id','order_item_id','product_id','price','seller_id']),
 'order_payments':('olist_order_payments_dataset.csv',['order_id','payment_sequential','payment_value']),
 'order_reviews':('olist_order_reviews_dataset.csv',['review_id','order_id','review_score']),
 'customers':('olist_customers_dataset.csv',['customer_id','customer_state','customer_unique_id']),
 'products':('olist_products_dataset.csv',['product_id','product_category_name']),
 'category_translation':('product_category_name_translation.csv',['product_category_name','product_category_name_english'])}
tables={}
for name,(filename,cols) in files.items():
    df=pd.read_csv(RAW/filename,usecols=cols);tables[name]=df;df.to_sql(name,conn,index=False)
for t,cs in [('orders','order_id'),('order_items','order_id'),('order_reviews','order_id'),('order_payments','order_id'),('customers','customer_id'),('products','product_id'),('category_translation','product_category_name')]:conn.execute(f'CREATE INDEX ix_{t} ON {t}({cs})')
conn.execute('ANALYZE')
orders=tables['orders'].merge(tables['customers'],on='customer_id',how='left',validate='many_to_one')
items=tables['order_items'].merge(tables['products'],on='product_id',how='left',validate='many_to_one').merge(tables['category_translation'],on='product_category_name',how='left',validate='many_to_one')
items['category']=items.product_category_name_english.fillna(items.product_category_name).fillna('unknown')
reviews=tables['order_reviews']
valid_review_orders=set(reviews.loc[reviews.review_score.between(1,5),'order_id'])
for col in ['order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date']:orders[col]=pd.to_datetime(orders[col])
orders['duration']=(orders.order_delivered_customer_date-orders.order_purchase_timestamp).dt.total_seconds()/86400
orders['late']=orders.order_delivered_customer_date.dt.normalize()>orders.order_estimated_delivery_date.dt.normalize()

def oracle(mid,periods,grain,dimension=None,state=None):
    mask=pd.Series(False,index=orders.index)
    for a,b in periods:mask|=(orders.order_purchase_timestamp>=a+'-01')&(orders.order_purchase_timestamp<next_month(b))
    x=orders.loc[mask].copy()
    if state:x=x[x.customer_state==state]
    if grain=='month':x['key']=x.order_purchase_timestamp.dt.strftime('%Y-%m')
    elif grain=='quarter':x['key']=x.order_purchase_timestamp.dt.to_period('Q').astype(str)
    elif grain=='year':x['key']=x.order_purchase_timestamp.dt.year.astype(str)
    elif dimension=='state':x['key']=x.customer_state.fillna('unknown')
    else:x['key']='ALL'
    if mid in ('total_orders','ordering_users','delivery_rate','cancellation_rate','unavailable_rate','review_coverage'):pass
    elif mid in ('negative_review_rate','average_review_score'):
        x=x.merge(reviews[['order_id','review_score']],on='order_id',validate='one_to_many');x=x[x.review_score.between(1,5)]
    else:
        x=x[x.order_status=='delivered']
        if mid in ('sales_amount','average_order_value','average_item_price','items_sold','sold_products','active_sellers','spend_per_user'):
            x=x.merge(items[['order_id','price','category','product_id','seller_id']],on='order_id',validate='one_to_many')
            if dimension=='category':x['key']=x.category
        elif mid=='payment_amount':
            x=x.merge(tables['order_payments'][['order_id','payment_value']],on='order_id',validate='one_to_many')
        elif mid in ('average_fulfillment_days','late_delivery_rate'):
            x=x[x.duration.notna()&(x.duration>=0)]
            if mid=='late_delivery_rate':x=x[x.order_estimated_delivery_date.notna()]
    def calc(g):
        if mid in ('total_orders','delivered_orders'):return len(g)
        if mid=='sales_amount':return g.price.sum()
        if mid=='payment_amount':return g.payment_value.sum()
        if mid=='average_item_price':return g.price.mean()
        if mid in ('ordering_users','purchasing_users'):return g.customer_unique_id.nunique()
        if mid in ('repeat_users','repeat_rate'):
            counts=g.groupby('customer_unique_id').order_id.nunique()
            return (counts>=2).sum() if mid=='repeat_users' else 100*(counts>=2).mean()
        if mid=='spend_per_user':return g.price.sum()/g.customer_unique_id.nunique()
        if mid=='items_sold':return len(g)
        if mid=='sold_products':return g.product_id.nunique()
        if mid=='active_sellers':return g.seller_id.nunique()
        if mid in ('delivery_rate','cancellation_rate','unavailable_rate'):
            return 100*(g.order_status=={'delivery_rate':'delivered','cancellation_rate':'canceled','unavailable_rate':'unavailable'}[mid]).mean()
        if mid=='average_review_score':return g.review_score.mean()
        if mid=='review_coverage':return 100*g.order_id.isin(valid_review_orders).mean()
        if mid=='average_order_value':return g.price.sum()/g.order_id.nunique()
        if mid=='average_fulfillment_days':return g.duration.mean()
        if mid=='negative_review_rate':return 100*(g.review_score<=2).mean()
        if mid=='late_delivery_rate':return 100*g.late.mean()
    return {str(k):float(calc(g)) for k,g in x.groupby('key')}
results=[]
def run(mid,periods,grain,dimension=None,state=None):
    for p in compile_plans(mid,periods,grain,K,dimension=dimension,customer_state=state):
        sql=p.sql.replace('TIMESTAMPDIFF(SECOND,',"TIMESTAMPDIFF('SECOND',")
        rows=conn.execute(sql).fetchall();actual={str(r[0]) if len(r)==2 else 'ALL':float(r[-1]) for r in rows}
        expected=oracle(mid,p.periods,grain,dimension,state)
        assert actual.keys()==expected.keys(),(mid,grain,dimension,actual.keys(),expected.keys())
        error=max(abs(actual[k]-expected[k]) for k in expected)
        assert all(math.isclose(actual[k],expected[k],rel_tol=1e-10,abs_tol=1e-7) for k in expected),(mid,grain,actual,expected)
        rec={'metric':mid,'periods':p.periods,'grain':grain,'dimension':dimension,'state':state,'groups':len(actual),'max_abs_difference':error,'values':actual if len(actual)<=12 else None};results.append(rec)
        print('PASS',mid,p.periods,grain,dimension,state,len(actual))
for mid in RULES:
    if len(sys.argv)>2 and mid not in sys.argv[2].split(','):continue
    for grain in ['period','month','quarter','year']:run(mid,[['2017-01','2018-08']],grain)
    run(mid,[['2018-04','2018-06']],'period')
    run(mid,[['2018-05','2018-06']],'month')
    run(mid,[['2018-04','2018-06']],'period',state='SP')
    run(mid,[['2018-04','2018-06']],'period',dimension='state')
    run(mid,[['2017-04','2017-06'],['2018-04','2018-06']],'period')
if len(sys.argv)<=2:
    run('sales_amount',[['2018-01','2018-03']],'period',dimension='category')
    run('sales_amount',[['2018-01','2018-03']],'period',dimension='category',state='SP')
    run('sales_amount',[['2018-01','2018-03']],'period')
    run('average_fulfillment_days',[['2018-01','2018-12']],'quarter')
print('PASS_COUNT=',len(results),'groups=',sum(x['groups'] for x in results))
if len(sys.argv)>1:Path(sys.argv[1]).write_text(json.dumps({'method':'Compiler-2 SQLite compatibility execution of compiler SQL, independent pandas oracle from original CSV; not MySQL or SQLGlot validation','results':results},ensure_ascii=False,indent=2),encoding='utf8')
