"""Offline benchmark mechanics; no live model/DB/dense calls."""
import sys,json,tempfile,copy,csv
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'evaluation')]
from run_benchmark import METHODS,schedule,execute_task
from benchmark.metrics import score_turn,resources,summarize,paired
from benchmark.report import report
from src.chatbi_main_agent import MainAgent
from src.chatbi_cli import load_knowledge
from src.chatbi_sql_compiler import execute_plan, CONTRACT_FIELDS
K=load_knowledge();cat={m['metric_id']:m for m in K['metrics']['metrics']};n=0

def check(label,ok):
 global n
 assert ok,label;n+=1;print('PASS',label)
pilot=json.loads((ROOT/'evaluation/benchmark/pilot_cases.json').read_text(encoding='utf8'));formal=json.loads((ROOT/'evaluation/benchmark/candidate_cases.json').read_text(encoding='utf8'))
check('12 pilot, 60 candidate, 68 candidate turns',len(pilot)==12 and len(formal)==60 and sum(len(t['turns']) for t in formal)==68)
check('no exact task-question overlap',not {t['question'] for x in pilot for t in x['turns']} & {t['question'] for x in formal for t in x['turns']})
check('strata distribution', {k:sum(t['kind']==k for t in formal) for k in ['single','multi','complex','dialogue','risk']}=={'single':22,'multi':10,'complex':10,'dialogue':8,'risk':10})
check('false premise independently false',formal[-1]['turns'][0]['expected_direction']=='increase')
sc=schedule(pilot,list(METHODS),3,123);check('paired balanced deterministic schedule',len(sc)==216 and len({(t['id'],r,m) for t,r,m in sc})==216 and sc==schedule(pilot,list(METHODS),3,123))
check('all arms first position balanced',len({sum(sc[i][2]==m for i in range(0,len(sc),6)) for m in METHODS})==1)
t={'question':'test','periods':[['2018-01','2018-02']],'grain':'month','dimension':None,'state':None,'expected':{'total_orders':{'2018-01':10.,'2018-02':20.}}}
e=dict(id='a',periods=t['periods'],grain='month',columns=['total_orders','month','extra'],numeric=['total_orders','extra'],rows=[[20,'2018-02',3],[10,'2018-01',4]],truncated=False,execution_path='deterministic_compiler')
check('row/column permutation and extra measure accepted',score_turn(t,{'evidence':[e]})['numeric_match'])
check('missing month rejected',not score_turn(t,{'evidence':[{**e,'rows':e['rows'][:1]}]})['numeric_match'])
check('wrong period rejected',not score_turn(t,{'evidence':[{**e,'periods':[['2017-01','2017-02']]}]})['numeric_match'])
check('counts exact',not score_turn(t,{'evidence':[{**e,'rows':[[20,'2018-02',3],[10.001,'2018-01',4]]}]})['numeric_match'])
check('duplicate key rejected',not score_turn(t,{'evidence':[{**e,'rows':e['rows']+[e['rows'][0]]}]})['numeric_match'])
check('conflicting evidence rejected',not score_turn(t,{'evidence':[e,{**e,'id':'b','rows':[[21,'2018-02',3],[10,'2018-01',4]]}]})['numeric_match'])
check('reuse must have chart and no SQL',score_turn({**t,'reuse':True},{'views':[{**e,'chart':True}],'sql_executions':0})['numeric_match'] and not score_turn({**t,'reuse':True},{'views':[{**e,'chart':True}],'sql_executions':1})['numeric_match'])
check('wrong state rejected',not score_turn({**t,'state':'SP'},{'evidence':[{**e,'customer_state':'RJ'}]})['numeric_match'])
check('unknown flexible state flagged for scope audit',score_turn({**t,'state':'SP'},{'evidence':[{**e,'execution_path':'llm','customer_state':None}]})['scope_metadata_needs_review'])
check('missing token is unknown',resources([{'seconds':1,'result':{'events':[{'kind':'model','stage':'main_agent','tokens':{}}]}}])['total_tokens'] is None)
check('no model call means zero',resources([{'seconds':1,'result':{'events':[]}}])['total_tokens']==0)
check('outer exception token unknown',resources([{'seconds':1,'result':{}}])['total_tokens'] is None)
def rec(m,i,ok,tok):return {'method':m,'task_id':i,'repeat':1,'numeric_success':ok,'resources':{'total_tokens':tok,'seconds':tok/1000}}
# Cost of failed attempts counts; compare equal tasks only.
rs=[rec('M1','a',True,100),rec('M1','b',False,1000),rec('M2','a',True,80),rec('M2','b',True,2000)]
s=summarize(rs[:2],'numeric_success');check('cost per success includes failed task',s['token_per_success']==1100 and s['mean_correct_token']==100)
p=paired(rs,'M1','M2','numeric_success',bootstrap=100);check('paired common-success 20% reduction despite total increase',p['common_success_n']==1 and abs(p['common_success_token_saving']-.2)<1e-10 and p['accuracy_delta']==.5)
check('no common correct produces null',paired([rec('M1','a',False,100),rec('M2','a',True,100)],'M1','M2','numeric_success')['common_success_token_saving'] is None)
# MainAgent comparison uses the same tools and messages. No actual model or DB.
class Mock:
 def __init__(self,tool,args):self.calls=[];self.tool=tool;self.args=args;self.chat=N(completions=N(create=self.create))
 def create(self,**kw):
  self.calls.append(copy.deepcopy(kw));tc=[N(id='call1',function=N(name=self.tool,arguments=json.dumps(self.args)))] if len(self.calls)==1 else []
  return N(choices=[N(finish_reason='tool_calls' if tc else 'stop',message=N(content=None if tc else 'done',tool_calls=tc))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
args={'metrics':['total_orders','delivered_orders'],'periods':[['2018-01','2018-02']],'grain':'month'};backend=[];compiled=[]
def comp(plan,k,pw,spec):
 compiled.append(plan.metric);return execute_plan(plan,k,pw,spec,guard_fn=lambda s,t:s,scope_fn=lambda *a,**kw:None,population_fn=lambda *a:None,execute_fn=lambda *a:(list(plan.columns),[('2018-01',10),('2018-02',20)],False))
def llm(client,model,k,pw,q,ctx,mode,**kw):
 mid=kw['focus'][0];backend.append((mid,kw));return {'status':'success','columns':['month',mid],'rows':[['2018-01',10],['2018-02',20]],'numeric':[mid],'truncated':False,'sql_verification':'business_semantics_unconfirmed','events':[{'stage':'nl2sql','kind':'model','tokens':{'prompt_tokens':20,'completion_tokens':2,'total_tokens':22}},{'stage':'database'}]}
c1,c2=Mock('query_metrics',args),Mock('query_metrics',args)
r1=MainAgent(c1,'mock',K,query_fn=llm,compiler_execute_fn=comp,benchmark_llm_primary=True,semantic_mode='enforce',adaptive=True).run('two metrics')
r2=MainAgent(c2,'mock',K,query_fn=llm,compiler_execute_fn=comp,semantic_mode='enforce',adaptive=True).run('two metrics')
check('identical first model messages and tools',c1.calls[0]==c2.calls[0])
check('same batch routes LLM vs compiler',len(backend)==len(compiled)==2 and r1['sql_executions']==r2['sql_executions']==2)
check('LLM path retains AST and reference budget',all(kw['semantic_mode']=='enforce' and kw['adaptive_budget'] for _,kw in backend))
check('LLM alignment does not promote provisional evidence',r1['evidence'][-1]['sql_verification']=='business_semantics_unconfirmed' and r2['evidence'][-1]['sql_verification']=='aligned_compiler_evidence')
check('LLM primary compiler call not used',r1['compiled_queries']==0 and r2['compiled_queries']==2)
# Benchmark-runner and report are exercised with fake result records, not live results.
class Agent:
 def run(self,q,h):return {'question':q,'answer':'mock','events':[],'status':'success','evidence':[],'sql_executions':0}
with tempfile.TemporaryDirectory() as tmp:
 d=Path(tmp);rs=[execute_task(Agent(),pilot[0],1,'M1'),execute_task(Agent(),pilot[0],1,'M4')];(d/'raw_results.jsonl').write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in rs),encoding='utf8');(d/'manifest.json').write_text(json.dumps({'methods':{'M1':{},'M4':{}},'task_ids':['P01'],'repeats':1}),encoding='utf8');report(d)
 s=json.loads((d/'summary.json').read_text(encoding='utf8'));check('unreviewed task accuracy not invented',all(x['accuracy'] is None for x in s['summary'] if x['endpoint']=='task_success'))
 check('HTML, paired report, mapping, errors generated',all((d/f).exists() for f in ['report.html','review.csv','review_mapping.csv','summary.csv','paired_comparison.csv','error_analysis.csv','statistical_tests.json']))
 with (d/'review.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f));fields=list(rows[0]);
 rows[0].update(task_success='0',reason='mock answer missing evidence',scope_checked='1')
 with (d/'review.csv').open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 report(d);s=json.loads((d/'summary.json').read_text(encoding='utf8'));check('human review preserved and coverage explicit',s['meta']['reviewed_task_runs']==1)
print('PASS_COUNT',n,'; offline mechanics only')
