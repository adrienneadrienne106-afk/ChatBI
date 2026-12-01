"""Real CSV oracle and SQLite compatibility check; no API. --live additionally checks MySQL."""
import sys,os,sqlite3,json,argparse
from pathlib import Path
from datetime import datetime
from decimal import Decimal
from collections import Counter
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_delivery_analysis import analyze_delivery,compile_delivery,BINS,DEFAULT_PERIOD
from src.chatbi_main_agent import MainAgent
from src.chatbi_sql_compiler import next_month
from types import SimpleNamespace as N
K=load_knowledge(); RAW=ROOT/'data'/'raw'; c=sqlite3.connect(':memory:')
c.create_function('TIMESTAMPDIFF',3,lambda unit,a,b:int((datetime.fromisoformat(b)-datetime.fromisoformat(a)).total_seconds()) if a and b else None)
c.create_function('DATE_FORMAT',2,lambda v,f:datetime.fromisoformat(v).strftime(f) if v else None)
o=pd.read_csv(RAW/'olist_orders_dataset.csv',usecols=['order_id','customer_id','order_status','order_purchase_timestamp','order_delivered_customer_date']);r=pd.read_csv(RAW/'olist_order_reviews_dataset.csv',usecols=['order_id','review_id','review_score']);u=pd.read_csv(RAW/'olist_customers_dataset.csv',usecols=['customer_id','customer_state'])
for t,df in [('orders',o),('order_reviews',r),('customers',u)]:
 df.to_sql(t,c,index=False);c.execute(f'CREATE INDEX ix_{t} ON {t}('+('customer_id' if t=='customers' else 'order_id')+')')
def sqlite_exec(pw,sql):
 cur=c.execute(sql.replace('TIMESTAMPDIFF(SECOND,',"TIMESTAMPDIFF('SECOND',"));return [x[0] for x in cur.description],cur.fetchall(),False
def local(p,k,pw,**kw):return analyze_delivery(p,k,pw,guard_fn=lambda sql,t:sql,scope_fn=lambda *a,**kw:None,execute_fn=sqlite_exec,**kw)
def oracle(p,state,grain):
 x=o.merge(u,on='customer_id',validate='many_to_one');d=(pd.to_datetime(x.order_delivered_customer_date)-pd.to_datetime(x.order_purchase_timestamp)).dt.total_seconds()/86400
 x=x.assign(days=d);x=x[(x.order_status=='delivered') & (x.days>=0) & (x.order_purchase_timestamp>=p[0]+'-01') & (x.order_purchase_timestamp<next_month(p[1]))].copy()
 if state:x=x[x.customer_state==state].copy()
 x['group_name']=pd.cut(x.days,[-1,3,7,14,float('inf')],labels=BINS);x['month']=x.order_purchase_timestamp.str[:7]
 dims=(['month'] if grain=='month' else [])+['group_name'];rv=r[r.review_score.between(1,5)];y=x.merge(rv,on='order_id',how='left',validate='one_to_many');res={}
 for key,g in y.groupby(dims,observed=True):
  if not isinstance(key,tuple):key=(key,)
  count=int(g.review_score.count());bad=int(g.review_score.isin([1,2]).sum());res[key]=(g.order_id.nunique(),count,bad,Decimal(bad)*100/Decimal(count) if count else None)
 return res

def compare(result,ref,grain):
 assert result['status']=='success',result
 n=2 if grain=='month' else 1;assert len(result['rows'])==len(ref)
 for row in result['rows']:
  expected=ref[tuple(row[:n])];assert tuple(row[n:n+3])==expected[:3],(row,expected)
  assert (row[-1] is None and expected[-1] is None) or abs(Decimal(str(row[-1]))-expected[-1])<Decimal('0.00000001'),(row,expected)

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--live',action='store_true');a=ap.parse_args();pw=None
 if a.live:
  from dotenv import load_dotenv
  load_dotenv(ROOT/'.env');pw=os.getenv('CHATBI_DB_PASSWORD');assert pw,'配置CHATBI_DB_PASSWORD'
 cases=[(list(DEFAULT_PERIOD),None,'period'),(['2018-05','2018-06'],None,'month'),(['2018-04','2018-06'],'SP','period'),(['2017-01','2017-03'],'RJ','month')];all_results=[]
 for p,s,g in cases:
  ref=oracle(p,s,g);result=local(p,K,'',customer_state=s,grain=g);compare(result,ref,g);print('PASS SQLite/pandas',p,s,g,len(ref));all_results.append({'period':p,'state':s,'grain':g,'rows':result['rows'],'columns':result['columns']})
  if a.live:
   live=analyze_delivery(p,K,pw,customer_state=s,grain=g);compare(live,ref,g);print('PASS MySQL/pandas',p,s,g,len(ref))
 for p,s,g in [(['2019-01','2019-12'],None,'period'),(['2018-01','2018-02'],"SP' OR 1=1",'period'),(['2018-01','2018-02'],None,'day')]:
  try:compile_delivery(p,K,customer_state=s,grain=g);raise AssertionError('accepted invalid parameters')
  except ValueError:print('PASS invalid parameter rejected')
 class Model:
  def __init__(self):self.i=0;self.chat=N(completions=N(create=self.create))
  def create(self,**kw):
   self.i+=1;calls=[N(id='one',function=N(name='analyze_delivery_reviews',arguments='{}'))] if self.i==1 else []
   return N(choices=[N(finish_reason='tool_calls' if calls else 'stop',message=N(content=None if calls else '描述性关联，非因果',tool_calls=calls))],usage=N(prompt_tokens=1,completion_tokens=1,total_tokens=2))
 agent=MainAgent(Model(),'mock',K,delivery_execute_fn=local);out=agent.run('配送时间导致差评率上升吗？');assert out['status']=='success' and out['sql_executions']==1 and out['views'][0]['chart'] and out['evidence'][0]['periods']==[list(DEFAULT_PERIOD)];print('PASS native tool protocol with SQLite data, model mocked')
 print(json.dumps(all_results[0],ensure_ascii=False));print('SQLite/pandas checks complete; real DeepSeek not tested.')
if __name__=='__main__':main()
