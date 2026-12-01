"""Offline context mechanics; no live model/DB/dense inference."""
import sys,json,copy
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_agent_context import candidates,search,directory
from src.chatbi_main_agent import MainAgent,REVISION,COMPATIBLE_REVISIONS
from src.chatbi_retrieval import select_knowledge
K=load_knowledge();M=K['metrics']['metrics'];ids=[m['metric_id'] for m in M];n=0
# Simulate sparse/dense ranking misses to test guardrails, not accuracy.
def fake(m,a,q):return {'rrf':[x for x in ids if x not in ('average_order_value','repeat_rate')],'dense_status':'ready'}
def check(label,ok):
 global n
 assert ok,label;n+=1;print('PASS',label)
check('full catalog no ranking',candidates(M,'客单价',mode='full',rank_fn=lambda *a:1/0)[0]==ids)
a,t=candidates(M,'客单价',rank_fn=fake);check('explicit ID pinned despite ranking miss',a[0]=='average_order_value' and len(a)==3)
a,t=candidates(M,'客单价和复购率',rank_fn=fake);check('multiple metrics pinned',set(['average_order_value','repeat_rate'])<=set(a) and len(a)==8)
a,t=candidates(M,'全面分析经营情况',rank_fn=fake);check('broad full catalog',len(a)==25 and t['fallback_reason']=='broad_request')
a,t=candidates(M,'你好',rank_fn=lambda *a:1/0);check('exact social no candidate search',a==[] and t['dense_status']=='not_run')
a,t=candidates(M,'每张单平均花了多少钱',mode='top5',rank_fn=fake);check('fixed Top5 unpinned',len(a)==5 and 'average_order_value' not in a)
h=[{'question':'之前的客单价','views':[{'metric':'average_order_value','columns':['average_order_value']}]},{'question':'你好','evidence':[]}]
a,t=candidates(M,'去年同期呢',h,rank_fn=fake);check('inherit earlier business turn after chat','average_order_value' in a and 'average_order_value' in t['inherited_pins'])
a,t=candidates(M,'复购率',h,rank_fn=fake);check('new explicit topic not blindly inherited',t['inherited_pins']==[])
a,t=candidates(M,'xyz',rank_fn=lambda *a:{'rrf':[],'dense_status':'index_missing'});check('empty rank full fallback',a==ids)
a,t=search(M,'全目录',25,rank_fn=lambda *a:1/0);check('full search bypasses rank',a==ids)
for q,k in [('',5),('a',True),('a',26),('a',0)]:
 try:search(M,q,k);ok=False
 except ValueError:ok=True
 check('bad search rejected',ok)
orig=copy.deepcopy(K)
s,t=select_knowledge(K,'unrelated',mode='exact',focus=('repeat_rate',));check('exact retrieval includes dependencies',set(t['injected_metrics'])=={'repeat_rate','repeat_users','purchasing_users','ordering_users'})
check('schema and contract intact',all(s[x]==K[x] for x in ('schema','tables','fields','relationships','data_quality')) and K==orig)
try:select_knowledge(K,'x',mode='exact',focus=('profit',));ok=False
except ValueError:ok=True
check('unknown focus rejected',ok)
class Mock:
 def __init__(self,replies):self.replies=iter(replies);self.requests=[];self.chat=N(completions=N(create=self.create))
 def create(self,**kw):
  self.requests.append(copy.deepcopy(kw));x=next(self.replies);x=x(kw) if callable(x) else x
  calls=[N(id=f'c{len(self.requests)}-{i}',function=N(name=name,arguments=json.dumps(a))) for i,(name,a) in enumerate(x)] if isinstance(x,list) else []
  return N(choices=[N(finish_reason='tool_calls' if calls else 'stop',message=N(content=None if calls else x,tool_calls=calls))],usage=N(prompt_tokens=100,completion_tokens=10,total_tokens=110,prompt_cache_hit_tokens=40,prompt_cache_miss_tokens=60))
def run(mode,replies,q='xyz',**kw):
 c=Mock(replies);r=MainAgent(c,'mock',K,context_mode=mode,**kw).run(q);return r,c
with patch('src.chatbi_main_agent.candidates',side_effect=lambda m,q,h,mode:candidates(m,q,h,mode,rank_fn=fake)):
 r,c=run('adaptive',[[('search_metrics',{'query':'全目录','top_k':25})],[('metric_definition',{'metric':'repeat_rate'})],'done'])
 check('autonomous full discovery then definition, no SQL',r['status']=='success' and r['sql_executions']==0 and len(r['context_retrieval']['searches'])==1 and r['context_retrieval']['outside_initial_selection'][0]['previously_shown'])
 check('native tool result carries catalog',len(json.loads(c.requests[1]['messages'][-1]['content'])['data']['metrics'])==25)
 check('cache usage captured',r['events'][0]['tokens']['prompt_cache_hit_tokens']==40)
 r,c=run('top5',[[('metric_definition',{'metric':'repeat_rate'})],'done']);check('candidate list advisory, valid unseen metric allowed',r['status']=='success' and not r['context_retrieval']['outside_initial_selection'][0]['previously_shown'])
 check('fixed top5 no discovery tool',not any(t['function']['name']=='search_metrics' for t in c.requests[0]['tools']))
 r,c=run('adaptive',[[('search_metrics',{'query':'a','top_k':1}),('search_metrics',{'query':'b','top_k':2}),('search_metrics',{'query':'c','top_k':3})],'done']);check('bounded supplemental retrieval',len(r['context_retrieval']['searches'])==2 and r['trace'][-1]['status']=='error')
 r,c=run('full',['done']);check('full baseline sends all IDs',r['context_retrieval']['candidate_count']==25)
 calls=[]
 def backend(client,model,k,pw,q,ctx,mode,**kw):
  calls.append((mode,kw['focus']));return dict(status='success',columns=['category_sales_share'],rows=[[1.2]],numeric=['category_sales_share'],truncated=False,sql_verification='business_semantics_unconfirmed',events=[])
 r,c=run('adaptive',[[('query_metric',{'metric':'category_sales_share','periods':[['2018-04','2018-06']],'grain':'period'})],'done'],query_fn=backend)
 check('known noncompiled metric exact backend',calls==[('exact',('category_sales_share',))])
 check('untrusted output still partial',r['status']=='partial')
check('prior hybrid revision compatible','main-agent-hybrid-rag-1' in COMPATIBLE_REVISIONS)
print('PASS_COUNT',n,'; mocked model/backend/ranking only')
