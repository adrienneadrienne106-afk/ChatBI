"""No external model, database or network. Dense mock only for mechanics."""
import json,sys,tempfile,copy
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_retrieval import ALIASES,DEPS,select_knowledge
from src.chatbi_hybrid import tokens,bm25,rrf,expand,documents,fingerprint,choose,dense_rank,REVISION,PREFIX
from src.chatbi_main_agent import MainAgent,COMPATIBLE_REVISIONS
K=load_knowledge();M=K['metrics']['metrics'];D=documents(M,ALIASES);n=0
def check(label,ok):
 global n
 assert ok,label;n+=1;print('PASS',label)
check('Chinese bigrams and English identifiers',{'销售','sales_amount','amount'}<=set(tokens('销售额 sales_amount')))
check('BM25 exact sales hit',bm25(D,'商品销售额')[0]=='sales_amount')
check('BM25 paraphrase hit', 'average_fulfillment_days' in bm25(D,'从下单到收到货平均经过几天')[:5])
check('empty match',bm25(D,'xyzxyz')==[])
check('RRF overlap first',rrf(['a','b'],['c','b'])[0]=='b')
check('cycle safe dependency expansion',expand(['a'],{'a':['b'],'b':['a','c']},{'a','b','c'})==['a','b','c'])
check('dependency ignores unknown id',expand(['a'],{'a':['x']},{'a'})==['a'])
check('stable knowledge hash',fingerprint(D)==fingerprint(dict(reversed(list(D.items())))))
check('hash detects content changes',fingerprint(D)!=fingerprint({**D,'sales_amount':'different'}))
with tempfile.TemporaryDirectory() as t:
 p=Path(t)
 check('missing local index',dense_rank(D,'test',p)==([], 'index_missing'))
 (p/'index.json').write_text(json.dumps({'fingerprint':'stale','revision':REVISION,'prefix':PREFIX}),encoding='utf8')
 check('stale index rejected',dense_rank(D,'test',p)==([], 'index_stale'))
 vec={m:([1,0] if m=='sales_amount' else [0,1]) for m in D}
 (p/'index.json').write_text(json.dumps({'fingerprint':fingerprint(D),'revision':REVISION,'prefix':PREFIX,'vectors':vec,'dimension':2}),encoding='utf8')
 with patch('src.chatbi_hybrid._encoder',return_value=N(encode=lambda *a,**kw:[[1,0]])):
  rank,status=dense_rank(D,'test',p);check('cosine rank with mock encoder',status=='ready' and rank[0]=='sales_amount')
mock=lambda d,q:(['negative_review_rate','sales_amount','average_order_value'],'ready')
ids,tr=choose(M,ALIASES,DEPS,'客单价',['average_order_value'],dense_fn=mock)
check('explicit metric pinned', 'average_order_value' in ids)
check('RRF used with available dense',tr['effective_mode']=='rrf' and tr['dense_status']=='ready')
check('dependency expanded','sales_amount' in ids and 'delivered_orders' in ids and 'total_orders' in ids)
ids,tr=choose(M,ALIASES,DEPS,'利润是多少',[],dense_fn=mock);check('unrecognized metric full fallback',len(ids)==25 and tr['fallback_reason']=='no_explicit_anchor')
ids,tr=choose(M,ALIASES,DEPS,'客单价',['average_order_value'],dense_fn=mock,cap=1);check('dependency budget full fallback',len(ids)==25 and tr['fallback_reason']=='dependency_budget')
ids,tr=choose(M,ALIASES,DEPS,'客单价',['average_order_value'],broad=True,dense_fn=mock);check('broad query full fallback',len(ids)==25)
original=copy.deepcopy(K);sel,tr=select_knowledge(K,'客单价',(), 'hybrid')
check('technical knowledge intact',all(sel[k]==K[k] for k in ('schema','tables','fields','relationships','data_quality')))
check('full dictionary not mutated',K==original)
check('selected definitions preserve formula',all(x['formula']==next(m['formula'] for m in M if m['metric_id']==x['metric_id']) for x in sel['metrics']['metrics']))
check('example cap',tr['example_count']<=3)
check('legacy selection retained',select_knowledge(K,'客单价',(), 'retrieval')[1]['mode']=='retrieval')
check('historical revision retained','main-agent-request-risk-2' in COMPATIBLE_REVISIONS)
class Mock:
 def __init__(self): self.i=0; self.chat=N(completions=N(create=self.create))
 def create(self,**kw):
  self.i+=1;args={'question':'2018年第二季度支付金额','periods':[['2018-04','2018-06']]};calls=[N(id='c',function=N(name='query_flexible',arguments=json.dumps(args)))] if self.i==1 else []
  return N(choices=[N(finish_reason='tool_calls' if calls else 'stop',message=N(tool_calls=calls,content=None if calls else '查询完成'))],usage=N(prompt_tokens=1,completion_tokens=1,total_tokens=2))
for mode in ['hybrid','retrieval','full']:
 seen=[]
 def backend(client,model,k,password,q,context,mode,**kw):
  seen.append(mode);return dict(status='success',columns=['payment_amount'],rows=[[1]],numeric=['payment_amount'],truncated=False,interpretation='fixture',sql_verification='bounded_business_contract_checked',events=[])
 result=MainAgent(Mock(),'mock',K,query_fn=backend,retrieval_mode=mode).run('支付金额')
 check('agent mode wiring '+mode,seen==[mode] and result['status']=='success')
rows=json.loads((ROOT/'evaluation/retrieval_challenge_v63.json').read_text(encoding='utf8'))
check('60 frozen labeled queries',len(rows)==60 and len({r['id'] for r in rows})==60 and all(set(r['gold'])<=set(D) for r in rows))
print('PASS_COUNT',n,'; dense encoder mocked, no real embedding accuracy claims')
