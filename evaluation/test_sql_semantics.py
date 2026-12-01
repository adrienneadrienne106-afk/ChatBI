"""Offline integration tests. Explicitly distinguish mocked verdicts from real AST."""
import importlib.util,json,sys,sqlite3
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_query_v6 import query
from src.chatbi_sql_semantics import verdict,enforcement,validate_semantics
from src.chatbi_main_agent import make_spec
from src.chatbi_sql_compiler import scope_for
K=load_knowledge();count=0

def check(name,ok):
    global count
    assert ok,name;count+=1;print('PASS',name)

for status in ('pass','fail','unknown'):
    for mode in ('off','shadow','enforce'):
        check(status+'/'+mode,enforcement(verdict(status,'test','test'),mode)==(status=='fail' and mode=='enforce'))
mid='total_orders';s=scope_for([['2018-04','2018-06']]);spec=make_spec(mid,s,'period','test')
q='查询 total_orders 2018年第二季度';sql='SELECT COUNT(*) AS total_orders FROM orders'
def run(states,mode='enforce',deny=False):
    generated=[];executed=[];seq=iter(states)
    def gen(*args):
        generated.append(args[4]);return {'status':'query','interpretation':'test','sql':sql}
    def guard(sql,tables):
        if deny:raise ValueError('blocked by safety')
        return sql
    def validate(*args,**kw):return verdict(next(seq),'test','test')
    def execute(*args):executed.append(args);return [mid],[(10,)],False
    with patch('src.chatbi_query_v6.check_population'),patch('src.chatbi_query_v6.check_sql_scope'),patch('src.chatbi_query_v6.check_focus'):
        r=query(None,'mock',K,'',q,generate_fn=gen,guard_fn=guard,execute_fn=execute,fast=True,focus=(mid,),confirmed_scope=s,query_spec=spec,semantic_mode=mode,semantic_fn=validate)
    return r,generated,executed
r,g,e=run(['fail','pass']);check('semantic rejection repairs once; rejected SQL never executes',r['status']=='success' and len(g)==2 and len(e)==1 and r['attempts'][0]['stage']=='semantic_validation' and g[1]['error']['code']=='business_semantics')
check('final status is bounded pass',r['sql_verification']=='bounded_business_contract_checked' and r['semantic_verification']['status']=='pass')
r,g,e=run(['fail','fail']);check('confirmed failure never executes, bounded retry',r['status']=='error' and len(g)==2 and len(e)==0 and r['error_stage']=='semantic_validation')
r,g,e=run(['unknown']);check('unknown remains visible; existing safety still required',r['status']=='success' and len(e)==1 and r['sql_verification']=='business_semantics_unconfirmed')
r,g,e=run(['fail'],'shadow');check('shadow records fail, does not block',r['status']=='success' and len(e)==1 and r['sql_verification']=='business_semantics_failed_shadow')
r,g,e=run([],'off');check('off preserves baseline',r['status']=='success' and len(e)==1 and 'semantic_verification' not in r)
r,g,e=run([],deny=True);check('original guard remains first and cannot be bypassed',r['status']=='error' and not e and r['error_stage']=='aggregate_guard' and not any(x['stage']=='semantic_validation' for x in r['events']))
# Independent SQL three-valued logic demonstration, not a parser test.
with sqlite3.connect(':memory:') as db:
    rows=db.execute('SELECT CASE WHEN NULL<=3 THEN \'short\' WHEN NULL<=14 THEN \'middle\' ELSE \'long\' END, CASE WHEN NULL IS NULL THEN \'missing\' ELSE \'long\' END').fetchone()
check('NULL fallthrough reproduced in SQL',rows==('long','missing'))
data=json.loads((ROOT/'evaluation'/'semantic_challenge_v613.json').read_text(encoding='utf8'))['cases']
check('60 unique manually authored challenge cases',len(data)==60 and len({c['id'] for c in data})==60 and len({c['sql'] for c in data})==60)
check('balanced ground-truth families',all(sum(c['kind']==x for c in data)==20 for x in ('correct','wrong','equivalent')))
check('fixed development/held-out assignment',sum(c['split']=='dev' for c in data)==40 and sum(c['split']=='holdout' for c in data)==20)
print('MOCK_AND_METADATA_PASS_COUNT',count)
if importlib.util.find_spec('sqlglot') is None:
    v=validate_semantics(sql,K,focus=(mid,),spec=spec);check('missing parser cannot produce a pass',v.status=='unknown' and v.findings[0].code=='dependency_missing')
    print('SKIP REAL AST: missing SQLGlot; no AST metrics have been measured')
else:
    from run_semantic_eval import evaluate
    failures=[]
    for c in data:
        r=evaluate(c,K)
        if not r['target_match']: failures.append((c['id'],c['expected'],r['semantic'],r['semantic_detail']))
    extras=json.loads((ROOT/'evaluation'/'semantic_null_bin_cases_v613.json').read_text(encoding='utf8'))['cases']
    for c in extras:
        v=validate_semantics(c['sql'],K)
        if v.status!=c['expected']:failures.append((c['id'],c['expected'],v.status,v.wire()))
    print('REAL_AST_TARGETS',len(data)+len(extras)-len(failures),'/',len(data)+len(extras));print(json.dumps(failures,ensure_ascii=False,indent=2))
    assert not failures,'AST target mismatch: inspect evaluation output; do not suppress unknowns'
