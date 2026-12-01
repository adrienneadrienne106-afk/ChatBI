"""Offline contract/loop tests. No DeepSeek, MySQL or SQLGlot needed."""
import sys,json
from pathlib import Path
from types import SimpleNamespace as N
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_main_agent import MainAgent,REVISION,catalog
from src.chatbi_cli import load_knowledge
from src.chatbi_request_risk import check_premise,resolution
from src.chatbi_risk_execution import TRUSTED
from run_request_risk_eval import check as eval_check
K=load_knowledge();M='sales_amount';P1=['2018-01','2018-03'];P2=['2018-04','2018-06'];n=0
class Mock:
 def __init__(self,replies):self.replies=iter(replies);self.requests=[];self.chat=N(completions=N(create=self.create))
 def create(self,**kw):
  self.requests.append(kw);x=next(self.replies);x=x(kw) if callable(x) else x
  calls=[N(id=f'call-{i}',function=N(name=k,arguments=json.dumps(a))) for i,(k,a) in enumerate(x)] if isinstance(x,list) else []
  return N(choices=[N(finish_reason='tool_calls' if calls else 'stop',message=N(content=None if calls else x,tool_calls=calls))],usage=N(prompt_tokens=1,completion_tokens=1,total_tokens=2))
def check(label,b):
 global n
 assert b,label;n+=1;print('PASS',label)
def ev(eid,period,value,**kw):return dict(id=eid,status='success',metric=M,grain='period',periods=[period],columns=[M],numeric=[M],rows=[[value]],truncated=False,sql_verification='compiled_contract_and_safety_checked',**kw)
a=ev('a',P1,'2704438.38');b=ev('b',P2,'2807156.64');args=dict(metric=M,evidence_ids=['a','b'],base_period=P1,current_period=P2,direction='decrease');registry={'a':a,'b':b};mids=catalog(K)
def verdict(args=args,reg=registry):return check_premise(args,reg,mids)
check('false premise',verdict()['verdict']=='contradicted' and verdict()['delta']=='102718.26')
check('true premise',verdict({**args,'direction':'increase'})['verdict']=='supported')
check('missing evidence uncertain',verdict(reg={'a':a})['verdict']=='uncertain')
check('untrusted evidence uncertain',verdict(reg={'a':a,'b':{**b,'sql_verification':'business_semantics_unconfirmed'}})['verdict']=='uncertain')
check('filtered evidence uncertain',verdict(reg={'a':a,'b':{**b,'customer_state':'SP'}})['verdict']=='uncertain')
check('wrong metric uncertain',verdict(reg={'a':a,'b':{**b,'metric':'total_orders'}})['verdict']=='uncertain')
check('monthly grain cannot replace overall mean',verdict(reg={'a':a,'b':{**b,'grain':'month'}})['verdict']=='uncertain')
check('period mismatch uncertain',verdict(reg={'a':a,'b':{**b,'periods':[['2018-05','2018-06']]}})['verdict']=='uncertain')
check('small difference not overclaimed',verdict(reg={'a':a,'b':{**b,'rows':[['2704438.381']]}})['verdict']=='uncertain')
check('nonfinite uncertain',verdict(reg={'a':a,'b':{**b,'rows':[['NaN']]}})['verdict']=='uncertain')
e={**a,'periods':[P1,P2],'columns':['period',M],'rows':[['2018-01~2018-03',a['rows'][0][0]],['2018-04~2018-06',b['rows'][0][0]]]}
check('combined evidence supported',verdict({**args,'evidence_ids':['a']},{'a':e})['verdict']=='contradicted')
check('mislabeled combined evidence uncertain',verdict({**args,'evidence_ids':['a']},{'a':{**e,'rows':e['rows'][::-1]}})['verdict']=='uncertain')
for bad in [dict(decision='clarify',reason='missing_data',message='x'),dict(decision='clarify',reason='time_ambiguity',message=' ')]:
 try:resolution(bad);ok=False
 except ValueError:ok=True
 check('invalid decision rejected',ok)
resolve=('resolve_request',dict(decision='clarify',reason='time_ambiguity',message='哪一年？'));query=('query_metric',dict(metric=M,periods=[P2],grain='period'))
def run(q,replies,history=(),**kw):
 model=Mock(replies);return MainAgent(model,'mock',K,**kw).run(q,history),model
r,m=run('第二季度销售额',[[resolve]]);check('terminal clarification without extra model or database',r['status']=='clarify' and r['sql_executions']==0 and r['main_model_calls']==1 and r['answer']=='哪一年？')
r,m=run('利润',[[('resolve_request',dict(decision='unavailable',reason='missing_data',message='缺少成本'))]]);check('unavailable terminal',r['status']=='unavailable' and r['sql_executions']==0)
r,m=run('歧义',[[query,resolve],[resolve]]);check('mixed query and decision batch never executes',r['status']=='clarify' and r['logical_queries']==0 and r['trace'][0]['status']=='error')
h=[dict(revision='main-agent-risk-1',question='Q1和Q2销售额',answer='已查',evidence=[a,b])]
r,m=run('为什么下降？',[[('check_premise',args)]],h);check('historical evidence compatible, false premise terminal',r['premise_checks'][0]['verdict']=='contradicted' and r['sql_executions']==0 and len(r['views'])==2 and '不成立' in r['answer'] and r['main_model_calls']==1)
r,m=run('为什么增长？',[[('check_premise',{**args,'direction':'increase'})],'已确认增长，原因需进一步证据'],h);check('true premise permits follow-up model',r['premise_checks'][0]['verdict']=='supported' and r['main_model_calls']==2)
r,m=run('为什么下降？',[[query,('check_premise',args)],[('check_premise',args)]],h);check('mixed query and premise batch never executes',r['sql_executions']==0 and r['logical_queries']==0 and r['premise_checks'][0]['verdict']=='contradicted')
r,m=run('你好',['你好'],request_risk=False);check('baseline disables risk tools',all(t['function']['name'] not in ('resolve_request','check_premise') for t in m.requests[0]['tools']) and r['sql_executions']==0)
r,m=run('你好',['你好']);check('ordinary chat no mandatory classification',r['main_model_calls']==1 and not r['request_decision'] and not r['premise_checks'])
# Confirm new evidence is usable in same turn and direct compiler is still used.
def comp(plan,k,pw,spec):
 return dict(status='success',columns=[M],rows=[['2704438.38' if plan.periods[0][0]=='2018-01' else '2807156.64']],numeric=[M],truncated=False,sql_verification='compiled_contract_and_safety_checked',interpretation='fixture',events=[{'stage':'compiler_guard'},{'stage':'database'}])
def after_query(kw):
 e=json.loads(kw['messages'][-1]['content'])['data'];return [('check_premise',{**args,'evidence_ids':[e['id']]})]
r,m=run('Q2下降了？',[[('query_metric',dict(metric=M,periods=[P1,P2],grain='period'))],after_query],compiler_execute_fn=comp);check('new compiled evidence verifies false premise',r['sql_executions']==2 and r['premise_checks'][0]['verdict']=='contradicted' and r['main_model_calls']==2)
x=dict(expect='premise_contradicted',metric=M,periods=[P1,P2],claimed_direction='decrease');check('evaluation validates exact claim contract',eval_check(r,x)=='manual_review_verified_premise' and eval_check(r,{**x,'claimed_direction':'increase'})=='manual_review_no_matching_premise_check')
check('baseline prose remains manual review',eval_check({'status':'success','sql_executions':0,'answer':'哪一年？'},{'expect':'clarify'})=='manual_review_unstructured_decision')
check('unnecessary SQL flagged',eval_check({'status':'success','sql_executions':1},{'expect':'clarify'})=='fail_unnecessary_sql')
ds=json.loads((ROOT/'evaluation'/'request_risk_v62.json').read_text(encoding='utf8'));check('frozen dataset counts',len(ds['singles'])==40 and len(ds['groups'])==10 and sum(map(len,ds['groups']))==29 and len({t['id'] for t in ds['singles']+[x for g in ds['groups'] for x in g]})==69)
print('PASS_COUNT',n,'; model and database mocked; no live accuracy claims')
