"""Hand-authored, bounded conclusion challenge and native mocked integration.
No paid calls. Not a blind or end-to-end accuracy test.
"""
import sys,json,copy, argparse,time
from pathlib import Path
from types import SimpleNamespace as N
from decimal import Decimal as D
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_sql_compiler import CONTRACT_FIELDS,execute_plan
from src.chatbi_fact_bank import FactBank
from src.chatbi_conclusion import verify
from src.chatbi_main_agent import MainAgent
from src.chatbi_delivery_analysis import BINS
K=load_knowledge();CAT={m['metric_id']:m for m in K['metrics']['metrics']};P=[['2018-05','2018-06']]

def ev(mid='sales_amount',eid='e1',rows=None,**kw):
 e=dict(id=eid,status='success',metric=mid,metric_contract={f:CAT[mid].get(f) for f in CONTRACT_FIELDS},execution_path='deterministic_compiler',sql_verification='compiled_contract_and_safety_checked',periods=P,grain='month',dimension=None,customer_state=None,columns=['month',mid],numeric=[mid],rows=rows if rows is not None else [['2018-05',100],['2018-06',80]],truncated=False)
 e.update(kw);return e

def val(e='e1',m='sales_amount',g='2018-05',v='100',**kw):return dict(type='value',evidence_id=e,metric=m,group=g,value=v,**kw)
def der(f,row,field,v):return dict(type='derived',fact_id=f['fact_id'],row=row,field=field,value=v)
def table(e):return dict(type='table',evidence_id=e)
def payload(*c):return json.dumps({'claims':list(c)},ensure_ascii=False)

def fixtures():
 e=ev();n=ev('total_orders','n',rows=[['2018-05',123],['2018-06',100]])
 rate=ev('negative_review_rate','r',rows=[['2018-05','10.12345'],['2018-06','12.34567']])
 s0=ev(eid='s0',periods=[P[0][:1]*2],grain='period',dimension='state',columns=['state','sales_amount'],rows=[['SP',100],['RJ',100],['MG',100]])
 s1=ev(eid='s1',periods=[P[0][1:]*2],grain='period',dimension='state',columns=['state','sales_amount'],rows=[['SP',120],['RJ',80],['MG',120]])
 z=ev(eid='z',rows=[['2018-05',0],['2018-06',10]])
 drows=[]
 for m,counts in [('2018-05',[(30,20,2),(60,40,4),(60,20,4),(50,20,6)]),('2018-06',[(30,40,4),(50,20,2),(50,20,4),(50,20,8)])]:
  for g,(o,r,b) in zip(BINS,counts):drows.append([m,g,o,r,b,str(D(b)*100/D(r))])
 cols=['month','group_name','delivered_orders','review_count','negative_count','negative_review_rate']
 delivery=dict(id='d',status='success',execution_path='deterministic_delivery_analysis',sql_verification='compiled_contract_and_safety_checked',dimension='group_name',customer_state=None,grain='month',periods=P,columns=cols,numeric=cols[2:],rows=drows,truncated=False)
 provisional=ev(eid='u',sql_verification='business_semantics_unconfirmed');history=ev(eid='old');truncated=ev(eid='trunc',truncated=True);contract=ev(eid='badcontract',metric_contract={})
 b=FactBank({x['id']:x for x in (e,n,rate,s0,s1,z,delivery,provisional,history,truncated,contract)},K)
 f=b.analyze('compare','e1','sales_amount',base_group='2018-05',current_group='2018-06')
 rf=b.analyze('compare','r','negative_review_rate',base_group='2018-05',current_group='2018-06')
 zf=b.analyze('compare','z','sales_amount',base_group='2018-05',current_group='2018-06')
 rank=b.analyze('rank','s1','sales_amount',top_k=1,order='desc')
 share=b.analyze('share','s1','sales_amount');desc=b.analyze('describe','s1','sales_amount')
 con=b.analyze('contribution','s1','sales_amount',base_evidence_id='s0')
 df=b.analyze('delivery_decomposition','d','conditional_negative_review_rate',base_group='2018-05',current_group='2018-06')
 allowed=set(b.registry)-{'old'}
 return b,allowed,f,rf,zf,rank,share,desc,con,df

def challenge():
 b,allowed,f,rf,zf,rank,share,desc,con,df=fixtures()
 cases=[]
 def add(name,expected,*claims):cases.append((name,expected,payload(*claims)))
 for name,claim in [('raw exact',val()),('raw count',val('n','total_orders',v='123')),('raw rounded',val('r','negative_review_rate',v='10.12')),('raw scope group',val('s1',g='SP',v='120')),('raw delivery denominator',val('d','valid_review_records',v='20',delivery_bin=BINS[0])),('raw conditional rate',val('d','conditional_negative_review_rate',v='10',delivery_bin=BINS[0])),('delta',der(f,0,'delta','-20')),('direction',der(f,0,'direction','decrease')),('growth',der(f,0,'relative_pct','-20')),('base',der(f,0,'base','100')),('current',der(f,0,'current','80')),('rate pp',der(rf,0,'delta','2.22')),('undefined',der(zf,0,'relative_pct',None)),('ties',der(rank,0,'ties',2)),('rank',der(rank,1,'rank',1)),('share',der(share,0,'share_pct',share['rows'][0]['share_pct'])),('denominator',der(share,0,'observed_total',320)),('median',der(desc,0,'median',120)),('group mean',der(desc,0,'unweighted_group_mean','106.67')),('contribution negative',der(con,1,'contribution_pct',con['rows'][1]['contribution_pct'])),('decomposition',der(df,4,'delta_pp','2')),('decomposition within',der(df,4,'within_pp',df['rows'][4]['within_pp'])),('decomposition structure',der(df,4,'structure_pp',df['rows'][4]['structure_pp']))]:add(name,'verified_structured_claims',claim)
 add('multiple correct','verified_structured_claims',val(),der(f,0,'delta',-20))
 add('mixed table and fact','verified_structured_claims',val(),table('u'))
 add('provisional table not verified','evidence_only',table('u'))
 for name,claim in [('wrong raw',val(v=101)),('wrong count fractional',val('n','total_orders',v='123.001')),('wrong round',val('r','negative_review_rate',v='10.13')),('wrong metric',val(m='total_orders')),('wrong group',val(g='2018-07')),('unseen history',val('old')),('missing evidence',val('missing')),('provisional raw',val('u')),('truncated evidence',val('trunc')),('contract mismatch',val('badcontract')),('wrong bin',val('d','conditional_negative_review_rate',v=10,delivery_bin='unknown')),('conditional vs overall',val('d','negative_review_rate',v=10,delivery_bin=BINS[0])),('bin for standard',val(delivery_bin=BINS[0])),('wrong delta',der(f,0,'delta',20)),('wrong direction',der(f,0,'direction','increase')),('wrong relative',der(f,0,'relative_pct','-0.2')),('percentage points confusion',der(rf,0,'delta','21.95')),('undefined as zero',der(zf,0,'relative_pct',0)),('wrong rank',der(rank,0,'rank',2)),('wrong ties',der(rank,0,'ties',1)),('wrong denominator',der(share,0,'observed_total',300)),('wrong share',der(share,0,'share_pct',100)),('wrong mean',der(desc,0,'unweighted_group_mean',120)),('wrong contribution',der(con,1,'contribution_pct',999)),('wrong decomposition',der(df,4,'within_pp',99)),('invented causality',der(df,4,'causal_effect',2)),('wrong row',der(f,1,'delta',-20)),('negative row',der(f,-1,'delta',-20)),('boolean row',der(f,False,'delta',-20)),('invented field',der(f,0,'percent',-20)),('invented fact',dict(type='derived',fact_id='D-fake',row=0,field='delta',value=-20)),('boolean numeric',val(v=True)),('nonfinite',val(v='NaN')),('extra free prose',dict(val(),text='销售暴涨')),('unknown table',table('old')),('unknown type',{'type':'causal'})]:add(name,'evidence_only_fallback',claim)
 add('mixed good bad atomic','evidence_only_fallback',val(),der(f,0,'delta',999))
 add('duplicate claim','evidence_only_fallback',val(),val())
 for name,txt in [('plain prose','销售额999元'),('markdown fence','```json\n'+payload(val())+'\n```'),('trailing text',payload(val())+' 因为营销成功'),('extra top-level field',json.dumps({'claims':[val()],'explanation':'任意结论'})),('empty claims','{"claims":[]}'),('duplicate JSON key','{"claims":[],"claims":'+json.dumps([val()])+'}'),('too many claims',payload(*([val()]*21))),('nonfinite JSON','{"claims":[{"type":"value","value":NaN}]}')]:cases.append((name,'evidence_only_fallback',txt))
 results=[]
 for name,expect,txt in cases:
  t=time.perf_counter();r=verify(txt,b,allowed);elapsed=time.perf_counter()-t
  assert r['status']==expect,(name,expect,r)
  if expect=='evidence_only_fallback':assert not r['claims'],name
  results.append({'name':name,'expected':expect,'actual':r['status'],'seconds':elapsed,'error':r.get('error')});print('PASS',name)
 return results

class Mock:
 def __init__(self,mode):self.mode=mode;self.i=0;self.calls=[];self.chat=N(completions=N(create=self.create))
 def create(self,**kw):
  self.i+=1;self.calls.append(copy.deepcopy(kw));calls=[];content=None
  if self.mode=='chat':content='你好，有什么可以帮你？'
  elif self.i==1:
   calls=[('query_metric',{'metric':'sales_amount','periods':P,'grain':'month'})]
  else:
   tooldata=[json.loads(m['content'])['data'] for m in kw['messages'] if m['role']=='tool']
   if self.mode=='failed_query':content='销售额999元'
   elif self.i==2 and self.mode=='derived':calls=[('analyze_evidence',{'operation':'compare','metric':'sales_amount','evidence_id':tooldata[-1]['id'],'base_group':'2018-05','current_group':'2018-06'})]
   elif self.mode=='derived':content=payload(der(tooldata[-1],0,'delta',-20),der(tooldata[-1],0,'direction','decrease'))
   elif self.mode=='free':content='销售额999元，因为营销成功'
   elif self.mode=='table':content=payload(table(tooldata[-1]['id']))
   else:content=payload(val(tooldata[-1]['id'],v=100 if self.mode=='correct' else 999))
  tc=[N(id=f'{self.i}-{i}',function=N(name=t,arguments=json.dumps(a))) for i,(t,a) in enumerate(calls)]
  return N(choices=[N(finish_reason='tool_calls' if tc else 'stop',message=N(content=content,tool_calls=tc))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
def compiler(plan,k,pw,spec):return execute_plan(plan,k,pw,spec,guard_fn=lambda s,t:s,scope_fn=lambda *a,**kw:None,population_fn=lambda *a:None,execute_fn=lambda *a:(list(plan.columns),[('2018-05',100),('2018-06',80)],False))
def integration():
 n=0
 for mode,expect in [('correct','verified_structured_claims'),('wrong','evidence_only_fallback'),('free','evidence_only_fallback'),('table','evidence_only'),('derived','verified_structured_claims'),('chat','unverified_no_evidence'),('failed_query','evidence_only_fallback')]:
  c=Mock(mode);fn=compiler if mode!='failed_query' else lambda *a,**kw:{'status':'error','error_detail':'模拟数据库故障'}
  r=MainAgent(c,'mock',K,compiler_execute_fn=fn,enable_conclusion=True).run('你好' if mode=='chat' else '比较销售额')
  assert r['conclusion_verification']['status']==expect,(mode,r['conclusion_verification'])
  assert r['model_calls']==(1 if mode=='chat' else 3 if mode=='derived' else 2),mode
  if mode in ('wrong','free','failed_query'):assert '999' not in r['answer'] and r['status']=='partial' and '999' in r['conclusion_verification']['candidate_raw'],mode
  if mode=='derived':assert r['sql_executions']==1 and '上升' not in r['answer'] and '下降' in r['answer'],mode
  n+=1;print('PASS integration',mode)
 r=MainAgent(Mock('free'),'mock',K,compiler_execute_fn=compiler,enable_conclusion=False).run('销售额')
 assert r['conclusion_verification']['status']=='disabled' and '999' in r['answer'];n+=1;print('PASS legacy off mode')
 # Historical evidence must be explicitly reused; no new database query.
 prior=MainAgent(Mock('correct'),'mock',K,compiler_execute_fn=compiler,enable_conclusion=True).run('销售额')
 eid=prior['evidence'][0]['id']
 class Reuse(Mock):
  def create(self,**kw):
   self.i+=1
   tc=[N(id='reuse',function=N(name='reuse_evidence',arguments=json.dumps({'evidence_id':eid,'chart':True})))] if self.i==1 else []
   return N(choices=[N(finish_reason='tool_calls' if tc else 'stop',message=N(content=None if tc else payload(val(eid),table(eid)),tool_calls=tc))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
 reused=MainAgent(Reuse('reuse'),'mock',K,compiler_execute_fn=compiler,enable_conclusion=True).run('把刚才的销售额画图',[prior])
 assert reused['conclusion_verification']['status']=='verified_structured_claims' and reused['sql_executions']==0 and reused['views'][0]['chart'];n+=1;print('PASS history explicit reuse chart no SQL')
 # Controlled SQL modes receive exactly the same initial prompts with enforcement on.
 a,b=Mock('correct'),Mock('correct')
 def query_fn(client,model,k,pw,q,ctx,mode,**kw):
  return {'status':'success','columns':['month','sales_amount'],'rows':[['2018-05',100],['2018-06',80]],'numeric':['sales_amount'],'truncated':False,'sql_verification':'bounded_business_contract_checked','events':[{'stage':'database'}]}
 ra=MainAgent(a,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True).run('销售额')
 rb=MainAgent(b,'mock',K,query_fn=query_fn,benchmark_llm_primary=True,enable_conclusion=True).run('销售额')
 assert a.calls[0]==b.calls[0] and ra['conclusion_verification']['status']==rb['conclusion_verification']['status']=='verified_structured_claims';n+=1;print('PASS benchmark shared conclusion contract')
 return n
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path);args=ap.parse_args()
 rs=challenge();n=integration();summary={'challenge_n':len(rs),'valid_claim_cases':sum(x['expected']=='verified_structured_claims' for x in rs),'table_only_cases':sum(x['expected']=='evidence_only' for x in rs),'invalid_cases':sum(x['expected']=='evidence_only_fallback' for x in rs),'matches':sum(x['expected']==x['actual'] for x in rs),'verification_seconds':sum(x['seconds'] for x in rs),'mock_integration_n':n,'note':'Author-designed fixed fixtures and mutations; no live model, SQL, general free prose, or intent accuracy evaluated.','cases':rs}
 if args.output:args.output.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
 print('PASS_COUNT',len(rs)+n);print('SUMMARY',json.dumps({k:v for k,v in summary.items() if k!='cases'},ensure_ascii=False))
