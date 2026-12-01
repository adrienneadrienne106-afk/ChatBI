"""Deterministic policy, reference matching and mocked execution integration."""
import sys
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_main_agent import make_spec,MainAgent,REVISION
from src.chatbi_sql_compiler import scope_for
from src.chatbi_sql_semantics import verdict
from src.chatbi_risk_execution import Budget,BudgetError,policy,compare_results
from src.chatbi_query_v6 import query
K=load_knowledge();n=0
mid='total_orders';s=scope_for([['2018-04','2018-06']]);spec=make_spec(mid,s,'period','test')
def check(label,b):
    global n
    assert b,label;n+=1;print('PASS',label)
def row(v,metric=mid):return {'status':'success','columns':[metric],'rows':[[v]],'numeric':[metric],'truncated':False,'events':[{'stage':'database'}]}
check('pass does not use reference',policy('pass',spec)['action']=='execute')
check('fail repairs or blocks',policy('fail',spec)['action']=='reject_or_repair')
check('unknown eligible',policy('unknown',spec)['action']=='reference_check')
check('unstructured cannot invent reference',policy('unknown')['action']=='provisional')
check('filtered request cannot drop filter',policy('unknown',replace(spec,filters=('SP',)))['action']=='provisional')
check('wrong time field cannot cross-check',policy('unknown',replace(spec,time_scope={**s,'time_field':'review_creation_date'}))['action']=='provisional')
check('exact counts',compare_results(row(10),row(11),spec)['status']=='mismatch')
check('count match',compare_results(row(10),row(10),spec)['status']=='matched')
check('truncated reference rejected',compare_results(row(10),{**row(10),'truncated':True},spec)['status']=='mismatch')
check('extra columns rejected',compare_results({**row(10),'columns':[mid,'x'],'rows':[[10,1]]},row(10),spec)['status']=='mismatch')
check('nonfinite rejected',compare_results(row('NaN'),row(10),spec)['status']=='mismatch')
a=make_spec('negative_review_rate',s,'period','test')
check('decimal tolerance',compare_results(row('10.123','negative_review_rate'),row('10.127','negative_review_rate'),a)['status']=='matched')
check('decimal mismatch',compare_results(row('10.123','negative_review_rate'),row('10.129','negative_review_rate'),a)['status']=='mismatch')
g=make_spec(mid,s,'month','test');rr={'columns':['month',mid],'rows':[['2018-04',3],['2018-05',4]],'truncated':False}
check('align groups independent of order',compare_results(rr,{**rr,'rows':rr['rows'][::-1]},g)['status']=='matched')
check('missing groups rejected',compare_results(rr,{**rr,'rows':rr['rows'][:1]},g)['status']=='mismatch')
check('duplicate groups rejected',compare_results(rr,{**rr,'rows':[rr['rows'][0]]*2},g)['status']=='mismatch')
b=Budget(max_sql=1,max_reference=2);b.take('reference')
try:b.take('sql');ok=False
except BudgetError:ok=True
check('reference charged against SQL cap',ok and b.sql==1 and b.reference==1)

def run(states,reference=10,budget=None,sp=spec,deny=False):
    budget=budget or Budget();seq=iter(states);calls=[];refs=[];gens=[]
    def gen(*args):gens.append(1);return {'status':'query','sql':'SELECT COUNT(*) AS total_orders FROM orders','interpretation':'test'}
    def guard(sql,tables):
        if deny:raise ValueError('blocked')
        return sql
    def exe(*args):calls.append(1);return [mid],[(10,)],False
    def ref(*args):refs.append(1);return row(reference) if reference is not None else {'status':'error','events':[]}
    with patch('src.chatbi_query_v6.check_population'),patch('src.chatbi_query_v6.check_sql_scope'),patch('src.chatbi_query_v6.check_focus'):
        r=query(None,'mock',K,'','查询 total_orders',generate_fn=gen,guard_fn=guard,execute_fn=exe,fast=True,focus=(mid,) if sp else (),confirmed_scope=s,query_spec=sp,semantic_mode='enforce',semantic_fn=lambda *a,**k:verdict(next(seq),'test','test'),adaptive_budget=budget,reference_execute=ref)
    return r,calls,refs,gens,budget
r,c,f,g,b=run(['unknown']);check('unknown result matches independent path',r['status']=='success' and r['sql_verification']=='reference_result_matched' and len(c)==len(f)==1 and b.sql==2 and b.model==1)
check('reference database counted and tagged',sum(e['stage']=='database' for e in r['events'])==2 and any(e.get('purpose')=='reference' for e in r['events']))
r,c,f,g,b=run(['unknown'],reference=11);check('mismatch withholds candidate',r['status']=='error' and not r['rows'] and r['error_stage']=='reference_validation' and r['attempts'][-1]['status']=='rejected')
r,c,f,g,b=run(['unknown'],reference=None);check('reference unavailable remains unconfirmed',r['status']=='success' and r['sql_verification']=='business_semantics_unconfirmed')
r,c,f,g,b=run(['unknown'],budget=Budget(max_reference=0));check('reference budget does not get bypassed',len(c)==1 and not f and b.denied==['reference'] and r['sql_verification']=='business_semantics_unconfirmed')
r,c,f,g,b=run(['unknown'],sp=None);check('free-form unknown has no fabricated reference',r['risk_execution']['action']=='provisional' and not f and r['sql_verification']=='business_semantics_unconfirmed')
r,c,f,g,b=run(['pass']);check('AST pass executes once',r['status']=='success' and len(c)==1 and not f)
r,c,f,g,b=run(['fail','pass']);check('repair remains bounded',len(g)==2 and len(c)==1 and not f and b.model==2)
r,c,f,g,b=run(['fail','fail']);check('confirmed wrong blocked',r['status']=='error' and not c and not f)
r,c,f,g,b=run(['pass'],budget=Budget(max_sql=0));check('SQL budget before execution',not c and not f and r['status']=='error')
r,c,f,g,b=run(['fail','pass'],budget=Budget(max_model=1));check('model budget before repair',len(g)==1 and not c and r['status']=='error')
r,c,f,g,b=run([],deny=True);check('safety before adaptive check',not c and not f and r['status']=='error')
# Main-agent policy propagation uses simulated model and backend.
from types import SimpleNamespace as N
import json
class Mock:
    def __init__(self,seq):self.seq=iter(seq);self.chat=N(completions=N(create=self.create))
    def create(self,**kw):
        v=next(self.seq);calls=[N(id='c'+str(i),function=N(name=x,arguments=json.dumps(a))) for i,(x,a) in enumerate(v)] if isinstance(v,list) else []
        return N(choices=[N(finish_reason='tool_calls' if calls else 'stop',message=N(content='' if calls else v,tool_calls=calls))],usage=N(prompt_tokens=1,completion_tokens=1,total_tokens=2))
def backend(*args,**kw):
    kw['adaptive_budget'].take('model');kw['adaptive_budget'].take('sql');return {**row(10),'sql_verification':'business_semantics_unconfirmed','risk_execution':policy('unknown'),'interpretation':'fixture'}
call=('query_flexible',{'question':'复杂查询','periods':[['2018-04','2018-06']]})
r=MainAgent(Mock([[call],'确定结果']), 'mock',K,query_fn=backend).run('复杂查询')
check('unconfirmed displayed result forces partial and warning',r['status']=='partial' and '核验提示' in r['answer'] and r['views'][0]['risk_execution']['action']=='provisional')
check('shared model and SQL reservations',r['risk_budget']['reserved']=={'model':3,'sql':1,'reference':0})
r=MainAgent(Mock(['你好']), 'mock',K).run('你好');check('chat no query budget',r['status']=='success' and r['risk_budget']['reserved']=={'model':1,'sql':0,'reference':0})
print('PASS_COUNT',n,'; mocked database/model; no live SQLGlot')
