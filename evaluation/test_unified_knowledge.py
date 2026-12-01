"""Unified knowledge routing. Real selection; mock LLM, guard, SQL execution."""
import sys,copy,json
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_main_agent import MainAgent,COMPATIBLE_REVISIONS
from src.chatbi_query_v6 import query
from src.chatbi_retrieval import select_knowledge
from src.chatbi_agent_context import candidates
K=load_knowledge();M=K['metrics']['metrics'];P=[['2018-04','2018-06']];n=0

def check(label,ok):
 global n
 assert ok,label;n+=1;print('PASS',label)

class Mock:
 def __init__(self,turns):self.turns=iter(turns);self.requests=[];self.chat=N(completions=N(create=self.create))
 def create(self,**kw):
  self.requests.append(copy.deepcopy(kw));r=next(self.turns)
  calls=[N(id=f'c{len(self.requests)}-{i}',function=N(name=name,arguments=json.dumps(a))) for i,(name,a) in enumerate(r)] if isinstance(r,list) else []
  return N(choices=[N(finish_reason='tool_calls' if calls else 'stop',message=N(tool_calls=calls,content=None if calls else r))],usage=N(prompt_tokens=100,completion_tokens=10,total_tokens=110))

Q='2018年第二季度按州分析订单及销售'
base={'question':Q,'periods':P}
seen=[];prompts=[]
def fake_backend(client,model,k,pw,q,context,mode,**kw):
 seen.append((mode,kw.get('knowledge_ids'),kw['focus'],kw['query_spec']))
 # Real knowledge selection through actual query(), preserving the user's flexible query.
 def gen(client,model,knowledge,question,repair,context):
  prompts.append((copy.deepcopy(knowledge),question))
  return {'status':'query','sql':'SELECT COUNT(*) AS custom_count FROM orders','interpretation':'fixture'}
 with patch('src.chatbi_query_v6.check_population'),patch('src.chatbi_query_v6.check_sql_scope'),patch('src.chatbi_query_v6.check_focus',side_effect=AssertionError('flexible knowledge IDs must not become focus')):
  return query(client,model,k,pw,q,context,mode,generate_fn=gen,guard_fn=lambda s,t:s,execute_fn=lambda *a:(['custom_count'],[(10,)],False),**kw)

def run(replies,mode='unified',context='full',question=Q):
 seen.clear();prompts.clear();m=Mock(replies);r=MainAgent(m,'mock',K,query_fn=fake_backend,retrieval_mode=mode,context_mode=context,semantic_mode='off',adaptive=False).run(question)
 return r,m

# Exact IDs avoid ranking entirely, even on the real backend selector.
with patch('src.chatbi_hybrid.choose',side_effect=AssertionError('unexpected second similarity search')):
 r,m=run([[('query_flexible',{**base,'knowledge_ids':['sales_amount','average_order_value','sales_amount']})],'done'])
 check('explicit selected IDs route to exact and deduplicate',seen==[('exact',('sales_amount','average_order_value'),(),None)])
 check('custom aggregate remains allowed; no standard focus',r['status']=='success' and r['evidence'][0]['columns']==['custom_count'])
 tr=r['query_trace'][0];check('trace distinguishes knowledge from output',tr['retrieval']['selection_role']=='knowledge_only_not_output_focus' and tr['knowledge_route']['source']=='agent_selected_ids')
 check('dependency closure and no unrelated metric',set(tr['retrieval']['injected_metrics'])=={'sales_amount','average_order_value','delivered_orders','total_orders'})
 check('full schema and safety knowledge preserved',all(prompts[0][0][x]==K[x] for x in ('schema','tables','fields','relationships','data_quality')))
 check('original question preserved in SQL generation',Q in prompts[0][1])
 check('no single-metric output restriction prompt','本次只计算指定的一组标准指标' not in prompts[0][1])
 schema=next(t['function'] for t in m.requests[0]['tools'] if t['function']['name']=='query_flexible')
 check('native tool schema includes knowledge_ids','knowledge_ids' in schema['parameters']['properties'])
 for a in [base,{**base,'knowledge_ids':[]}]:
  r,m=run([[('query_flexible',a)],'done'])
  check('no IDs explicit full fallback, no second search',seen==[('full',None,(),None)] and r['query_trace'][0]['knowledge_route']['source']=='full_fallback' and len(r['query_trace'][0]['retrieval']['injected_metrics'])==25)
 for v in ['sales_amount',None,['profit'],[[]],['sales_amount']*26]:
  r,m=run([[('query_flexible',{**base,'knowledge_ids':v})],'done'])
  check('invalid knowledge IDs rejected before backend',not seen and r['trace'][0]['status']=='error' and r['sql_executions']==0)
 # Simulate search followed by selection of an initially omitted metric.
 def fake_rank(ms,a,q):return {'rrf':['total_orders','sales_amount','delivery_rate','delivered_orders','items_sold'],'dense_status':'ready'}
 with patch('src.chatbi_main_agent.candidates',side_effect=lambda ms,q,h,mode:candidates(ms,q,h,mode,rank_fn=fake_rank)):
  r,m=run([[('search_metrics',{'query':'全部指标','top_k':25})],[('query_flexible',{**base,'knowledge_ids':['repeat_rate']})],'done'],context='adaptive',question='未知口语问题')
  check('supplemental discovery then direct knowledge',seen==[('exact',('repeat_rate',),(),None)] and len(r['context_retrieval']['searches'])==1)
  check('outside-initial valid ID traced',r['context_retrieval']['outside_initial_selection']==[{'metric':'repeat_rate','previously_shown':True,'tool':'query_flexible'}])
  r,m=run([[('query_flexible',{**base,'knowledge_ids':['repeat_rate']})],'done'],context='adaptive',question='未知口语问题')
  check('valid unseen ID allowed',seen==[('exact',('repeat_rate',),(),None)] and not r['context_retrieval']['outside_initial_selection'][0]['previously_shown'])
for mode in ['hybrid','retrieval','full']:
 # Legacy modes do not expose new parameter. Keep same backend entry for A/B.
 r,m=run([[('query_flexible',base)],'done'],mode=mode)
 check('legacy mode retained '+mode,seen==[(mode,None,(),None)] and 'knowledge_ids' not in next(t['function'] for t in m.requests[0]['tools'] if t['function']['name']=='query_flexible')['parameters']['properties'])
check('previous session compatible','main-agent-context-rag-1' in COMPATIBLE_REVISIONS)
# Direct backend rejects ambiguous simultaneous selection and output restriction.
r=query(None,'mock',K,'',Q,mode='exact',knowledge_ids=('sales_amount',),focus=('total_orders',),generate_fn=lambda *a:1/0)
check('cannot conflate focus and knowledge IDs',r['status']=='error' and not r['attempts'])
check('no changes to original knowledge',K==load_knowledge())
print('PASS_COUNT',n,'; actual selection, mocked LLM/SQL guard/database; no live SQLGlot')
