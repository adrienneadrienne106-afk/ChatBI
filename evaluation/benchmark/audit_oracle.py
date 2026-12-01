"""Second reference path: independently written SQLite aggregate queries on raw CSV.
No production compiler, no pandas oracle calculations. Checks every numerical gold table.
Not evidence that the user's MySQL snapshot matches these CSVs.
"""
import json,sqlite3,math,hashlib
from pathlib import Path
import pandas as pd
HERE=Path(__file__).resolve().parent;RAW=HERE.parents[1]/'data/raw'
TABLES={'o':('orders',['order_id','customer_id','order_status','order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date']), 'c':('customers',['customer_id','customer_unique_id','customer_state']), 'i':('order_items',['order_id','price','product_id','seller_id']), 'r':('order_reviews',['order_id','review_score']), 'p':('order_payments',['order_id','payment_type','payment_value']), 'prod':('products',['product_id','product_category_name'])}

def main():
 db=sqlite3.connect(':memory:')
 for table,(name,cols) in TABLES.items():pd.read_csv(RAW/f'olist_{name}_dataset.csv',usecols=cols).to_sql(table,db,index=False)
 pd.read_csv(RAW/'product_category_name_translation.csv').to_sql('tr',db,index=False)
 for table,field in [('o','order_id'),('o','order_purchase_timestamp'),('c','customer_id'),('i','order_id'),('r','order_id'),('p','order_id'),('prod','product_id'),('tr','product_category_name')]:db.execute(f'CREATE INDEX {table}_{field} ON {table}({field})')
 db.execute('ANALYZE')
 expressions={'total_orders':'COUNT(*)','delivered_orders':'COUNT(*)','sales_amount':'TOTAL(i.price)','payment_amount':'TOTAL(p.payment_value)','average_order_value':'TOTAL(i.price)/COUNT(DISTINCT b.order_id)','average_item_price':'AVG(i.price)','ordering_users':'COUNT(DISTINCT consumer)','purchasing_users':'COUNT(DISTINCT consumer)','spend_per_user':'TOTAL(i.price)/COUNT(DISTINCT consumer)','items_sold':'COUNT(*)','sold_products':'COUNT(DISTINCT i.product_id)','active_sellers':'COUNT(DISTINCT i.seller_id)','delivery_rate':"100.0*AVG(order_status='delivered')",'cancellation_rate':"100.0*AVG(order_status='canceled')",'unavailable_rate':"100.0*AVG(order_status='unavailable')",'average_fulfillment_days':'AVG(duration)','late_delivery_rate':'100.0*AVG(DATE(order_delivered_customer_date)>DATE(order_estimated_delivery_date))','average_review_score':'AVG(r.review_score)','negative_review_rate':'100.0*AVG(r.review_score IN (1,2))','review_coverage':'100.0*AVG(EXISTS(SELECT 1 FROM r WHERE r.order_id=b.order_id AND r.review_score BETWEEN 1 AND 5))','category_sales_share':'100.0*TOTAL(i.price)/SUM(TOTAL(i.price)) OVER ()'}
 def run(t,mid,ps):
  ranges=' OR '.join('(o.order_purchase_timestamp>=? AND o.order_purchase_timestamp<DATE(?,\'+1 month\'))' for _ in ps);params=[v+'-01' for p in ps for v in p]
  where=['('+ranges+')'];g=t['grain'];d=t['dimension']
  if t['state']:where.append('c.customer_state=?');params.append(t['state'])
  if g=='period': key="'ALL'" if len(t['periods'])==1 else "'"+'~'.join(ps[0])+"'"
  elif g=='quarter':key="SUBSTR(order_purchase_timestamp,1,4)||'Q'||((CAST(SUBSTR(order_purchase_timestamp,6,2) AS INTEGER)-1)/3+1)"
  else:key=f'SUBSTR(order_purchase_timestamp,1,{ {"month":7,"year":4,"day":10}[g]})'
  if d=='state':key='customer_state'
  elif d=='order_status':key='order_status'
  elif d=='category':key="COALESCE(tr.product_category_name_english,prod.product_category_name,'unknown')"
  elif d=='payment_type':key='p.payment_type'
  base='WITH b AS (SELECT o.*,c.customer_unique_id AS consumer,c.customer_state,(STRFTIME(\'%s\',o.order_delivered_customer_date)-STRFTIME(\'%s\',o.order_purchase_timestamp))/86400.0 AS duration FROM o JOIN c USING(customer_id) WHERE '+' AND '.join(where)+') '
  join='';w=[]
  allstatus={'total_orders','ordering_users','delivery_rate','cancellation_rate','unavailable_rate','review_coverage','average_review_score','negative_review_rate'}
  if mid not in allstatus or t.get('custom')=='delivery':w.append("order_status='delivered'")
  if mid in ('sales_amount','category_sales_share','average_order_value','average_item_price','spend_per_user','items_sold','sold_products','active_sellers'):
   join+=' JOIN i ON b.order_id=i.order_id'
   if d=='category':join+=' LEFT JOIN prod ON prod.product_id=i.product_id LEFT JOIN tr ON tr.product_category_name=prod.product_category_name'
  if mid=='payment_amount':join+=' JOIN p ON p.order_id=b.order_id'
  if mid in ('average_fulfillment_days','late_delivery_rate') or t.get('custom')=='delivery':w.append('duration>=0')
  if mid=='late_delivery_rate':w.append('order_estimated_delivery_date IS NOT NULL')
  if t.get('custom')=='delivery':
   key="CASE WHEN duration<=3 THEN '0-3天' WHEN duration<=7 THEN '3-7天' WHEN duration<=14 THEN '7-14天' ELSE '14天以上' END";join+=' LEFT JOIN r ON r.order_id=b.order_id AND r.review_score BETWEEN 1 AND 5';expr={'review_count':'COUNT(r.review_score)','negative_count':'SUM(CASE WHEN r.review_score IN (1,2) THEN 1 ELSE 0 END)','negative_review_rate':'100.0*AVG(r.review_score IN (1,2))'}[mid]
  else:
   if mid in ('average_review_score','negative_review_rate'):join+=' JOIN r ON r.order_id=b.order_id AND r.review_score BETWEEN 1 AND 5'
   expr=expressions.get(mid)
  wh=' WHERE '+' AND '.join(w) if w else ''
  if mid in ('repeat_rate','repeat_users'):
   # Independent count-distinct approach, group per consumer inside the interval.
   sub=f'SELECT {key} AS k,consumer,COUNT(DISTINCT order_id) AS n FROM b{wh} GROUP BY 1,2';expr='100.0*AVG(n>=2)' if mid=='repeat_rate' else 'SUM(n>=2)';sql=base+f'SELECT k,{expr} FROM ({sub}) GROUP BY k'
  else:sql=base+f'SELECT {key} AS k,{expr} FROM b{join}{wh} GROUP BY 1'
  return {str(k):float(v) for k,v in db.execute(sql,params)}
 # Validate derived gold was generated from the frozen independent reference inputs.
 try:from .build_analysis_cases import build
 except ImportError:from build_analysis_cases import build
 assert json.loads((HERE/'analysis_cases.json').read_text(encoding='utf8'))==build(),'analysis gold differs from independent generator'
 count=groups=0;max_error=0
 for split in ('pilot','candidate','analysis'):
  for task in json.loads((HERE/f'{split}_cases.json').read_text(encoding='utf8')):
   for j,t in enumerate([ref for turn in task['turns'] for ref in (turn.get('reference_tables') or [turn])],1):
    for mid,expected in t['expected'].items():
     actual={};ps=t['periods']
     for part in ([[p] for p in ps] if t['grain']=='period' and len(ps)>1 else [ps]):actual.update(run(t,mid,part))
     if t.get('top'):actual=dict(sorted(actual.items(),key=lambda x:(-x[1],x[0]))[:t['top']])
     assert actual.keys()==expected.keys(),(task['id'],j,mid,actual.keys(),expected.keys())
     for key,v in expected.items():
      error=abs(actual[key]-v);max_error=max(max_error,error);assert math.isclose(actual[key],v,rel_tol=1e-10,abs_tol=1e-7),(task['id'],j,mid,key,v,actual[key]);groups+=1
     count+=1
 out={'reference':'Independent hand-authored SQLite reference queries vs pandas gold; raw CSV; not production SQL or MySQL','analysis_gold_reproduced':True,'metric_tables':count,'value_groups':groups,'max_abs_error':max_error,'all_match':True,'case_hashes':{s:hashlib.sha256((HERE/f'{s}_cases.json').read_bytes()).hexdigest() for s in ('pilot','candidate','analysis')}}
 (HERE/'oracle_audit.json').write_text(json.dumps(out,indent=2),encoding='utf8');print(json.dumps(out,indent=2))
if __name__=='__main__':main()
