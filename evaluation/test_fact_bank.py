"""Fact Bank contract tests + optional real CSV / MySQL checks. No paid API."""
import sys,json,copy,argparse,os
from pathlib import Path
from types import SimpleNamespace as N
from decimal import Decimal as D
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_fact_bank import FactBank
from src.chatbi_sql_compiler import CONTRACT_FIELDS,compile_plans,execute_plan
from src.chatbi_delivery_analysis import BINS,analyze_delivery
from src.chatbi_main_agent import MainAgent
from src.chatbi_evidence_align import align_evidence
K=load_knowledge();CAT={m['metric_id']:m for m in K['metrics']['metrics']};n=0
P=[['2018-05','2018-06']]
def check(name,ok):
 global n
 assert ok,name;n+=1;print('PASS',name)
def reject(name,fn):
 try:fn()
 except ValueError:check(name,True)
 else:raise AssertionError(name)
def ev(mid='sales_amount',eid='e1',rows=None,**kw):
 e=dict(id=eid,status='success',metric=mid,metric_contract={f:CAT[mid].get(f) for f in CONTRACT_FIELDS},execution_path='deterministic_compiler',sql_verification='compiled_contract_and_safety_checked',periods=P,grain='month',dimension=None,customer_state=None,columns=['month',mid],numeric=[mid],rows=rows if rows is not None else [['2018-05',100],['2018-06',80]],truncated=False)
 e.update(kw);return e
def bank(*es):return FactBank({e['id']:e for e in es},K)
def a(b,op,mid='sales_amount',eid='e1',**kw):return b.analyze(op,eid,mid,**kw)
def close(x,y,tol='0.00000001'):return abs(D(str(x))-D(str(y)))<=D(tol)
e=ev();b=bank(e);b.ingest('e1');check('raw facts have stable IDs and source contract',len(b.raw)==2 and all(x['source_evidence_id']=='e1' and x['contract_hash'] for x in b.raw.values()))
f=a(b,'compare',base_group='2018-05',current_group='2018-06');r=f['rows'][0];check('change and direction exact',r['delta']=='-20' and r['relative_pct']=='-20' and r['direction']=='decrease')
check('source fact IDs resolve',set(f['source_fact_ids'])<=set(b.raw) and f['fact_id']==a(b,'compare',base_group='2018-05',current_group='2018-06')['fact_id'])
check('rank stable',a(b,'rank',top_k=1,order='desc')['rows'][0]['group']=='2018-05')
check('share sums to 100',close(sum(D(x['share_pct']) for x in a(b,'share')['rows']),100))
check('description median correct',a(b,'describe')['rows'][0]['median']=='90')
reject('unknown evidence',lambda:a(b,'share',eid='bad'))
reject('invalid parameter type',lambda:a(b,'compare',base_group=[]))
for title,change in [('truncated',{'truncated':True}),('unconfirmed',{'sql_verification':'business_semantics_unconfirmed'}),('invalid contract',{'metric_contract':{}}),('duplicate',{'rows':[['2018-05',1],['2018-05',2]]}),('null',{'rows':[['2018-05',1],['2018-06',None]]}),('nonfinite',{'rows':[['2018-05',1],['2018-06','NaN']]}),('out-of-period',{'rows':[['2018-05',1],['2018-07',2]]}),('missing month',{'rows':[['2018-05',1]]}),('negative',{'rows':[['2018-05',1],['2018-06',-1]]}),('unverified flexible source',{'execution_path':'llm'})]:
 reject(title,lambda change=change:a(bank({**e,**change}),'share'))
zero=ev(rows=[['2018-05',0],['2018-06',10]])
check('zero base has undefined relative change',a(bank(zero),'compare',base_group='2018-05',current_group='2018-06')['rows'][0]['relative_pct'] is None)
reject('all zero share undefined',lambda:a(bank(ev(rows=[['2018-05',0],['2018-06',0]])),'share'))
rate=ev('negative_review_rate',rows=[['2018-05',10],['2018-06',12]])
check('rate difference is percentage points not percent',a(bank(rate),'compare','negative_review_rate',base_group='2018-05',current_group='2018-06')['rows'][0]['delta_unit']=='百分点')
reject('cannot add rates',lambda:a(bank(rate),'share','negative_review_rate'))
reject('distinct consumer counts nonadditive',lambda:a(bank(ev('purchasing_users')),'share','purchasing_users'))
reject('no backward comparison',lambda:a(b,'compare',base_group='2018-06',current_group='2018-05'))
partial=ev(periods=[['2018-09','2018-10']],rows=[['2018-09',100],['2018-10',80]])
reject('boundary period not complete',lambda:a(bank(partial),'compare',base_group='2018-09',current_group='2018-10'))
partial_q=ev(grain='quarter',periods=[['2018-02','2018-06']],columns=['quarter','sales_amount'],rows=[['2018Q1',100],['2018Q2',80]])
reject('partial quarter in requested scope',lambda:a(bank(partial_q),'rank',top_k=1,order='desc'))

def state(eid,p,rows,mid='sales_amount',**kw):return ev(mid,eid,rows,periods=[p],grain='period',dimension='state',columns=['state',mid],**kw)
s0=state('e0',['2018-05','2018-05'],[['SP',100],['RJ',100],['MG',100]])
s1=state('e1',['2018-06','2018-06'],[['SP',120],['RJ',80],['MG',120]])
b=bank(s0,s1);r=a(b,'rank',top_k=1,order='desc')['rows'];check('ties retained at rank cutoff',len(r)==2 and all(x['rank']==1 and x['ties']==2 for x in r))
f=a(b,'contribution',base_evidence_id='e0');check('signed contribution reconciles and can be negative',sum(D(x['delta']) for x in f['rows'])==20 and sum(D(x['contribution_pct']) for x in f['rows'])==100 and any(D(x['contribution_pct'])<0 for x in f['rows']))
reject('no implicit missing group zero',lambda:a(bank(s0,{**s1,'rows':s1['rows'][:2]}),'contribution',base_evidence_id='e0'))
reject('cross-state filter mismatch',lambda:a(bank(s0,{**s1,'customer_state':'SP'}),'contribution',base_evidence_id='e0'))
z={**s1,'rows':[['SP',120],['RJ',80],['MG',100]]};check('zero net change contributions undefined',all(x['contribution_pct'] is None for x in a(bank(s0,z),'contribution',base_evidence_id='e0')['rows']))
q=ev('total_orders','e2',rows=[['2018-05',100],['2018-06',80]]);aligned={**align_evidence([e,q]),'id':'aligned'}
f=a(bank(e,q,aligned),'compare',eid='aligned',base_group='2018-05',current_group='2018-06');check('aligned evidence resolves original source',f['source_evidence_ids']==['e1'])
reject('alignment missing source',lambda:a(bank(aligned),'share',eid='aligned'))
# Distinct per-period scalar evidence comparison.
s0=ev(eid='s0',periods=[['2018-05','2018-05']],grain='period',columns=['sales_amount'],rows=[[100]])
s1=ev(eid='s1',periods=[['2018-06','2018-06']],grain='period',columns=['sales_amount'],rows=[[120]])
check('cross-evidence scalar compare',a(bank(s0,s1),'compare',eid='s1',base_evidence_id='s0')['rows'][0]['relative_pct']=='20')
reject('different customer state',lambda:a(bank(s0,{**s1,'customer_state':'RJ'}),'compare',eid='s1',base_evidence_id='s0'))
reject('different period lengths',lambda:a(bank(s0,{**s1,'periods':[['2018-06','2018-07']]}),'compare',eid='s1',base_evidence_id='s0'))
# Delivery midpoint decomposition, explicitly based on review record weights.
def delivery_e(rows,eid='d'):
 cols=['month','group_name','delivered_orders','review_count','negative_count','negative_review_rate']
 return dict(id=eid,status='success',execution_path='deterministic_delivery_analysis',sql_verification='compiled_contract_and_safety_checked',dimension='group_name',customer_state=None,grain='month',periods=P,columns=cols,numeric=cols[2:],rows=rows,truncated=False)
rows=[]
for m,counts in [('2018-05',[(30,20,2),(60,40,4),(60,20,4),(50,20,6)]),('2018-06',[(30,40,4),(50,20,2),(50,20,4),(50,20,8)])]:
 for g,(o,r,bad) in zip(BINS,counts):rows.append([m,g,o,r,bad,str(D(bad)*100/D(r))])
d=delivery_e(rows);b=bank(d);f=a(b,'delivery_decomposition','conditional_negative_review_rate',eid='d',base_group='2018-05',current_group='2018-06');r=f['rows'][-1];check('decomposition identity',close(r['delta_pp'],D(r['within_pp'])+D(r['structure_pp'])) and close(r['delta_pp'],2))
check('review weights use records, not order counts',D(f['rows'][0]['base_review_weight_pct'])==20 and D(f['rows'][0]['current_review_weight_pct'])==40)
check('delivery conditional fact distinct from standard rate',all(x['metric']!='negative_review_rate' for x in b.raw.values()))
reject('missing delivery bin',lambda:a(bank(delivery_e(rows[:-1])),'delivery_decomposition','conditional_negative_review_rate',eid='d',base_group='2018-05',current_group='2018-06'))
bad=copy.deepcopy(rows);bad[0][-1]='99';reject('bad ratio/count inconsistency',lambda:a(bank(delivery_e(bad)),'delivery_decomposition','conditional_negative_review_rate',eid='d',base_group='2018-05',current_group='2018-06'))
# Native tool flow: one query, one analysis tool, no second SQL; then reuse across turns.
class Mock:
 def __init__(self,historical=None):self.i=0;self.historical=historical;self.chat=N(completions=N(create=self.create))
 def create(self,**kw):
  self.i+=1;calls=[]
  if self.i==1 and not self.historical:calls=[('query_metric',{'metric':'sales_amount','periods':P,'grain':'month'})]
  elif self.i==1 or self.i==2 and not self.historical:
   eid=self.historical or [json.loads(m['content'])['data']['id'] for m in kw['messages'] if m['role']=='tool'][-1]
   calls=[('analyze_evidence',{'operation':'compare','metric':'sales_amount','evidence_id':eid,'base_group':'2018-05','current_group':'2018-06'})]
  tc=[N(id=f'{self.i}-{i}',function=N(name=t,arguments=json.dumps(a))) for i,(t,a) in enumerate(calls)]
  return N(choices=[N(finish_reason='tool_calls' if tc else 'stop',message=N(content=None if tc else 'mock answer',tool_calls=tc))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
def compiler(plan,k,pw,spec):return {**e,'events':[{'stage':'compiler_guard'},{'stage':'database'}]}
r=MainAgent(Mock(),'mock',K,compiler_execute_fn=compiler).run('比较销售额')
check('native fact tool one SQL + deterministic derivation',r['status']=='success' and r['sql_executions']==1 and len(r['fact_bank']['derived_facts'])==1 and r['prose_verification']=='not_independently_verified')
r2=MainAgent(Mock(r['evidence'][0]['id']),'mock',K,compiler_execute_fn=compiler).run('刚才的变化呢',[r])
check('history fact rederived without SQL',r2['sql_executions']==0 and r2['fact_bank']['derived_facts'][0]['fact_id']==r['fact_bank']['derived_facts'][0]['fact_id'])
# Real data: original CSV pandas aggregates + independent SQLite/MySQL evidence path.
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--csv',action='store_true');ap.add_argument('--live',action='store_true');args=ap.parse_args()
 if args.csv or args.live:
  from test_delivery_analysis import local,oracle
  pw=None
  if args.live:
   from dotenv import load_dotenv
   load_dotenv(ROOT/'.env');pw=os.getenv('CHATBI_DB_PASSWORD');assert pw,'配置CHATBI_DB_PASSWORD'
  results=[]
  for state_code in (None,'SP'):
   gold=oracle(P[0],state_code,'month')
   for mode,fn in [('SQLite',local)]+([('MySQL',analyze_delivery)] if args.live else []):
    result=fn(P[0],K,pw or '',customer_state=state_code,grain='month');assert result['status']=='success',result
    bb=bank({**result,'id':'live','grain':'month'});fact=a(bb,'delivery_decomposition','conditional_negative_review_rate',eid='live',base_group='2018-05',current_group='2018-06');rr=fact['rows'][-1]
    # Independent two-period decomposition using cross-period counterfactual weighting.
    def weighted(rate_month,weight_month):
     return sum(D(gold[(weight_month,g)][1])*D(gold[(rate_month,g)][2])/D(gold[(rate_month,g)][1])*100 for g in BINS)/sum(D(gold[(weight_month,g)][1]) for g in BINS)
    a0='2018-05';a1='2018-06';p00=weighted(a0,a0);p11=weighted(a1,a1);p01=weighted(a0,a1);p10=weighted(a1,a0)
    within=((p10-p00)+(p11-p01))/2;structure=((p01-p00)+(p11-p10))/2
    check(mode+' real conditional decomposition '+str(state_code),all(close(rr[k],v) for k,v in [('base_rate_pct',p00),('current_rate_pct',p11),('delta_pp',p11-p00),('within_pp',within),('structure_pp',structure)]))
    results.append({'mode':mode,'state':state_code,'facts':fact,'oracle':{'base':str(p00),'current':str(p11),'within_pp':str(within),'structure_pp':str(structure)}})
  print('REAL_DATA_RESULTS',json.dumps(results,ensure_ascii=False))
 print('PASS_COUNT',n,'; native model mocked; no API; MySQL only when --live')
