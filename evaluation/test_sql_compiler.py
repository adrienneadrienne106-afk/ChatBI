"""Unit / tool integration tests. SQLGlot gate is tested when installed.
No API or MySQL. Simulated results are explicitly labeled.
"""
import sys,json,copy,importlib.util
from pathlib import Path
from decimal import Decimal
from functools import partial
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_sql_compiler import *
from src.chatbi_main_agent import MainAgent,make_spec,REVISION
from src.chatbi_cli import load_knowledge
from src.chatbi_query_v6 import guard
from types import SimpleNamespace as N
K=load_knowledge(); P=[['2018-04','2018-06']];M='average_fulfillment_days'; checks=0

def check(name,x):
    global checks
    assert x,name;checks+=1;print('PASS',name)
def reject(name,fn):
    try:fn()
    except ValueError:check(name,True)
    else:raise AssertionError(name)
def compile(mid=M,p=P,g='period',**kw):return compile_plans(mid,p,g,K,**kw)
for mid in RULES:
    for grain in GRAINS:
        p=compile(mid,g=grain)[0]
        check(f'{mid}/{grain}: bounded, single aggregate',p.sql.startswith('SELECT ') and "< '2018-07-01'" in p.sql and p.columns[-1]==mid and ' LIMIT 101' in p.sql)
check('fulfillment from order rows, not average of monthly averages','AVG(TIMESTAMPDIFF' in compile()[0].sql and 'GROUP BY' not in compile()[0].sql)
check('review all statuses, valid scores','order_status' not in compile('negative_review_rate')[0].sql and 'BETWEEN 1 AND 5' in compile('negative_review_rate')[0].sql)
check('AOV distinct item-bearing orders','COUNT(DISTINCT i.order_id)' in compile('average_order_value')[0].sql)
check('state validated join',"c.customer_state = 'SP'" in compile(customer_state='SP')[0].sql)
check('category only for sales','LEFT JOIN category_translation' in compile('sales_amount',dimension='category')[0].sql)
check('two periods independently compiled and ordered', [x.periods for x in compile(p=[['2018-04','2018-06'],['2017-04','2017-06']])]==[(('2017-04','2017-06'),),(('2018-04','2018-06'),)])
for n,fn in [('injection metric',lambda:compile('total_orders; DROP TABLE orders')),('injection state',lambda:compile(customer_state="SP' OR 1=1 --")),('injection period',lambda:compile(p=[["2018-04' OR 1=1",'2018-06']])),('injection dimension',lambda:compile(dimension='orders.order_id')),('bad month',lambda:compile(p=[['2018-13','2018-14']])),('overlap',lambda:compile(p=[['2018-01','2018-06'],['2018-04','2018-06']])),('same quarter ambiguous',lambda:compile(p=[['2018-04','2018-04'],['2018-06','2018-06']],g='quarter')),('outside data',lambda:compile(p=[['2019-01','2019-12']])),('category order grain blocked',lambda:compile(dimension='category')),('cross dimension/time not yet supported',lambda:compile(g='month',dimension='state')),('uncompiled metric',lambda:compile('profit'))]:reject(n,fn)
bad=copy.deepcopy(K);bad['metrics']['metrics'][0]['formula']='COUNT(DISTINCT customer_id)';reject('changed metric contract',lambda:compile_plans('total_orders',P,'period',bad))
bad=copy.deepcopy(K);bad['schema']['tables']['customers']['primary_key']=['customer_unique_id'];reject('join key changed',lambda:compile_plans(M,P,'period',bad,customer_state='SP'))
# Execute boundary: dependency failures and malicious/invalid data never fall through to SQL.
def stub_guard(sql,tables):return sql
def stub_scope(*args,**kwargs):pass
def stub_pop(*args):pass
def fake_execute(pw,sql):return [M],[(Decimal('10.77'),)],False
sim=partial(execute_plan,guard_fn=stub_guard,scope_fn=stub_scope,population_fn=stub_pop,execute_fn=fake_execute)
p=compile()[0];spec=make_spec(M,scope_for(p.periods),'period','query')
r=sim(p,K,'',spec);check('simulated execution valid',r['status']=='success' and r['numeric']==[M])
for name,data in [('null denominator',([M],[(None,)],False)),('wrong columns',(['month',M],[('2018-04',1)],False)),('truncated',([M],[(1,)],True)),('negative',([M],[(-1,)],False)),('two scalar rows',([M],[(1,),(2,)],False))]:
    r=execute_plan(p,K,'',spec,guard_fn=stub_guard,scope_fn=stub_scope,population_fn=stub_pop,execute_fn=lambda *_:data)
    check('reject '+name,r['status']=='error')
def denied(*_):raise ValueError('guard denied')
r=execute_plan(p,K,'',spec,guard_fn=denied,execute_fn=lambda *_:(_ for _ in ()).throw(AssertionError('must not run')))
check('guard refusal no database',r['status']=='error' and not any(x['stage']=='database' for x in r['events']))
# Real SQLGlot if installed; same guard as production.
if importlib.util.find_spec('sqlglot'):
    for mid in RULES:
        for grain in GRAINS:
            p=compile(mid,g=grain)[0];s=guard(p.sql,K['schema']['tables']);check_sql_scope(s,scope_for(p.periods),require_full=True);check(f'actual AST {mid}/{grain}',True)
    for dim,mid in [('state',M),('category','sales_amount')]:
        p=compile(mid,dimension=dim,customer_state='SP')[0];s=guard(p.sql,K['schema']['tables']);check_sql_scope(s,scope_for(p.periods),require_full=True);check(f'actual AST {dim}',True)
else:print('SKIP actual SQLGlot checks: dependency missing; production does not bypass guard')
class Mock:
    def __init__(self,steps):self.steps=iter(steps);self.chat=N(completions=N(create=self.create));self.calls=0
    def create(self,**kw):
        self.calls+=1;x=next(self.steps)
        calls=[N(id='c'+str(i),function=N(name=n,arguments=json.dumps(a))) for i,(n,a) in enumerate(x)] if isinstance(x,list) else []
        return N(choices=[N(finish_reason='tool_calls' if calls else 'stop',message=N(content=None if calls else x,tool_calls=calls))],usage=N(prompt_tokens=1,completion_tokens=1,total_tokens=2))
def no_nl2sql(*args,**kw):raise AssertionError('must not generate SQL')
def run(steps,h=(),fn=sim):return MainAgent(Mock(steps),'mock',K,query_fn=no_nl2sql,compiler_execute_fn=fn).run('test',h)
def metric(p=P,**kw):return ('query_metric',dict(metric=M,periods=p,grain='period',**kw))
r=run([[metric()],'10.77']);check('main agent calls compiler without NL2SQL',r['status']=='success' and r['compiled_queries']==1 and r['model_calls']==2 and r['sql_executions']==1)
check('legacy evidence compatibility',run([[('reuse_evidence',{'evidence_id':r['evidence'][0]['id'],'chart':True})],'图'],[{**r,'revision':'main-agent-lab-1'}])['sql_executions']==0)
r=run([[metric([['2017-04','2017-06'],['2018-04','2018-06']])],'完成']);check('two-period result computed in Python',r['status']=='success' and r['compiled_queries']==2 and r['evidence'][0]['comparison']['delta']=='0.00')
r=run([[metric(customer_state="SP' OR 1=1")],'无法执行']);check('invalid tool arguments blocked before SQL',r['sql_executions']==0 and r['trace'][0]['status']=='error')
r=run(['你好']);check('chat zero SQL',r['sql_executions']==0 and r['model_calls']==1)
print(f'PASS_COUNT={checks}')
