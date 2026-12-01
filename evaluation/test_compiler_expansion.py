"""Offline tests for expanded metric contracts and strict evidence alignment.
Native tool protocol mocked; real SQLGlot checks run only if installed.
"""
import sys,json,copy
from pathlib import Path
from types import SimpleNamespace as N
from decimal import Decimal
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_sql_compiler import RULES,COUNT_METRICS,compile_plans,execute_plan,scope_for,CONTRACT_FIELDS
from src.chatbi_cli import load_knowledge
from src.chatbi_evidence_align import align_evidence
from src.chatbi_main_agent import MainAgent,make_spec
K=load_knowledge();P=[['2018-05','2018-06']];cat={m['metric_id']:m for m in K['metrics']['metrics']};n=0

def check(name,ok):
 global n
 assert ok,name
 n+=1;print('PASS',name)
def reject(name,fn):
 try:fn()
 except ValueError:check(name,True)
 else:raise AssertionError(name)
check('22 of 25 reviewed metric contracts',len(RULES)==22 and set(cat)-set(RULES)=={'category_sales_share','seller_sales','seller_orders'})
for mid in ('ordering_users','purchasing_users','repeat_users','repeat_rate','spend_per_user'):
 for kw in ({'customer_state':'SP'},{'dimension':'state'}):
  p=compile_plans(mid,P,'period',K,**kw)[0]
  check(mid+' one customer join '+str(kw),p.sql.count('JOIN customers')==1)
p=compile_plans('repeat_rate',P,'month',K)[0]
check('repeat computed per month, no individual identifiers exposed',p.columns==('month','repeat_rate') and 'GROUP BY DATE_FORMAT' in p.sql and 'GROUP BY u.month' in p.sql and 'consumer_key' not in p.sql.split(' FROM (')[0])
check('average review all statuses', 'order_status' not in compile_plans('average_review_score',P,'period',K)[0].sql)
check('coverage retains unreviewed orders', 'LEFT JOIN order_reviews' in compile_plans('review_coverage',P,'period',K)[0].sql and 'COUNT(DISTINCT o.order_id)' in compile_plans('review_coverage',P,'period',K)[0].sql)
check('payment independent of items', 'order_items' not in compile_plans('payment_amount',P,'period',K)[0].sql)

def evidence(mid,vals=(1,2),**kw):
 e=dict(id='E-'+mid,status='success',execution_path='deterministic_compiler',sql_verification='compiled_contract_and_safety_checked',metric_contract={f:cat[mid].get(f) for f in CONTRACT_FIELDS},metric=mid,grain='month',periods=P,dimension=None,customer_state=None,columns=['month',mid],numeric=[mid],rows=[['2018-05',vals[0]],['2018-06',vals[1]]],truncated=False)
 e.update(kw);return e
a=evidence('average_fulfillment_days',(11.4,9.2));b=evidence('negative_review_rate',(11.9,10.8),rows=[['2018-06',10.8],['2018-05',11.9]])
r=align_evidence([a,b]);check('key join, not row positions',r['rows']==[['2018-05',11.4,11.9],['2018-06',9.2,10.8]])
check('source trace and units',r['source_evidence_ids']=={a['metric']:a['id'],b['metric']:b['id']} and r['units'][b['metric']]=='%')
for name,change in [('different state',{'customer_state':'SP'}),('different period',{'periods':[['2018-04','2018-06']]}),('different grain',{'grain':'quarter'}),('missing key',{'rows':[['2018-05',11.9]]}),('duplicate key',{'rows':[['2018-05',1],['2018-05',2]]}),('null',{'rows':[['2018-05',None],['2018-06',2]]}),('untrusted',{'sql_verification':'business_semantics_unconfirmed'}),('wrong contract',{'metric_contract':{}}),('extra column',{'columns':['month',b['metric'],'other']}),('truncated',{'truncated':True})]:
 reject(name,lambda change=change:align_evidence([a,{**b,**change}]))
reject('same source twice',lambda:align_evidence([a,a]))
for mid,bad in [('average_review_score',Decimal('0.9')),('repeat_users',Decimal('1.5')),('repeat_rate',Decimal('101'))]:
 p=compile_plans(mid,P,'period',K)[0]
 out=execute_plan(p,K,'',guard_fn=lambda s,t:s,scope_fn=lambda *a,**k:None,population_fn=lambda *a:None,execute_fn=lambda *a:([mid],[(bad,)],False))
 check('reject invalid value '+mid,out['status']=='error')
class Mock:
 def __init__(self):self.chat=N(completions=N(create=self.create));self.i=0
 def create(self,**kw):
  self.i+=1
  if self.i==1: calls=[('query_metric',{'metric':m,'periods':P,'grain':'month'}) for m in (a['metric'],b['metric'])]
  elif self.i==2:
   es=[json.loads(m['content'])['data']['id'] for m in kw['messages'] if m['role']=='tool'];calls=[('align_metrics',{'evidence_ids':es})]
  else:calls=[]
  tc=[N(id=f'{self.i}-{i}',function=N(name=name,arguments=json.dumps(args))) for i,(name,args) in enumerate(calls)]
  return N(choices=[N(finish_reason='tool_calls' if tc else 'stop',message=N(content=None if tc else 'done',tool_calls=tc))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
def compiler(plan,k,pw,spec):
 e=evidence(plan.metric);e.update(events=[{'stage':'compiler_guard'},{'stage':'database'}]);return e
r=MainAgent(Mock(),'mock',K,compiler_execute_fn=compiler,query_fn=lambda *a,**k:(_ for _ in ()).throw(AssertionError('unexpected NL2SQL'))).run('5、6月两个指标并列')
check('native tool alignment with no extra SQL',r['status']=='success' and r['sql_executions']==2 and r['evidence'][-1]['execution_path']=='deterministic_evidence_alignment')
class BatchMock(Mock):
 def __init__(self,args):super().__init__();self.args=args
 def create(self,**kw):
  self.i+=1
  tc=[N(id='batch',function=N(name='query_metrics',arguments=json.dumps(self.args)))] if self.i==1 else []
  return N(choices=[N(finish_reason='tool_calls' if tc else 'stop',message=N(content=None if tc else 'done',tool_calls=tc))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
args={'metrics':[a['metric'],b['metric']],'periods':P,'grain':'month'}
r=MainAgent(BatchMock(args),'mock',K,compiler_execute_fn=compiler).run('按月并列')
check('batch two independent SQL, two main model calls, one combined view',r['status']=='success' and r['sql_executions']==2 and r['main_model_calls']==2 and len(r['views'])==1 and len(r['evidence'])==3)
r=MainAgent(BatchMock({**args,'metrics':[a['metric'],'profit']}),'mock',K,compiler_execute_fn=compiler).run('invalid')
check('invalid batch preflight zero SQL',r['sql_executions']==0 and r['trace'][0]['status']=='error')
r=MainAgent(BatchMock({**args,'metrics':[a['metric'],b['metric'],'sales_amount'],'periods':[['2017-05','2017-06'],['2018-05','2018-06']],'grain':'period'}),'mock',K,compiler_execute_fn=compiler).run('over budget')
check('batch budget preflight zero SQL',r['sql_executions']==0 and r['trace'][0]['status']=='error')
print('PASS_COUNT',n,'; simulated tool protocol/results; real SQLGlot in test_sql_compiler.py when installed')
