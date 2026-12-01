"""Offline native tool protocol tests. Model and database simulated; no network."""
import sys,json,tempfile
from pathlib import Path
from types import SimpleNamespace as N
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_main_agent import MainAgent,REVISION
from src.chatbi_cli import load_knowledge
from src.chatbi_sessions_v6 import Store
K=load_knowledge();M='average_fulfillment_days';S='sales_amount'
class Mock:
    def __init__(self,replies): self.replies=iter(replies);self.requests=[];self.chat=N(completions=N(create=self.create))
    def create(self,**kw):
        self.requests.append(json.loads(json.dumps(kw,ensure_ascii=False))); x=next(self.replies)
        if callable(x): x=x(kw)
        calls=[N(id=f'call-{i}',function=N(name=n,arguments=json.dumps(a))) for i,(n,a) in enumerate(x)] if isinstance(x,list) else []
        return N(choices=[N(finish_reason='tool_calls' if calls else 'stop',message=N(content=None if calls else x,tool_calls=calls))],usage=N(prompt_tokens=1,completion_tokens=1,total_tokens=2))
queries=[]
def backend(client,model,k,password,q,context,mode,**kw):
    queries.append(kw);s=kw['query_spec'];mid=s.metrics[0] if s else S
    if s and s.grain=='quarter': cols=['quarter',mid];rows=[['2018Q1','12'],['2018Q2','10.77'],['2018Q3','9'],['2018Q4','4']]
    elif s and s.grain=='period':cols=[mid];rows=[['10.77' if s.time_scope['periods'][0][0]=='2018-04' else '13']]
    else:cols=['state',mid];rows=[['SP',10]]
    return {'status':'success','columns':cols,'rows':rows,'numeric':[mid],'truncated':False,'interpretation':'fixture','sql_verification':'mock','events':[{'stage':'database'}]}
def check(label,ok):assert ok,label;print('PASS',label)
def run(q,replies,h=()):
    m=Mock(replies);r=MainAgent(m,'mock',K,query_fn=backend,enable_compiler=False).run(q,h);return r,m
def metric(p,grain='period',mid=M):return ('query_metric',dict(metric=mid,periods=p,grain=grain))
a,m=run('你好',['你好']);check('chat no tool no SQL',a['main_model_calls']==1 and a['sql_executions']==0 and a['status']=='success')
b,m=run('2018年第二季度配送时长',[[metric([['2018-04','2018-06']])],'10.77天'],[a]);check('metric tool executes only backend',b['status']=='success' and b['sql_executions']==1 and len(b['evidence'])==1)
check('native assistant tool call followed by tool result',m.requests[1]['messages'][-2]['role']=='assistant' and m.requests[1]['messages'][-1]['role']=='tool')
check('tool result correlation',m.requests[1]['messages'][-2]['tool_calls'][0]['id']==m.requests[1]['messages'][-1]['tool_call_id'])
check('ordinary conversation passed in messages',any(x['role']=='user' and x['content']=='你好' for x in m.requests[0]['messages']))
eid=b['evidence'][0]['id']
c,m=run('把刚才画成图',[[('reuse_evidence',{'evidence_id':eid,'chart':True})],'已绘图'],[a,b]);check('reuse chart no DB',c['sql_executions']==0 and c['views'][0]['chart'] and c['views'][0]['rows']==[['10.77']])
check('source id preserved in historical evidence directory',eid in m.requests[0]['messages'][0]['content'])
d,m=run('在当年排第几',[[metric([['2018-01','2018-12']],'quarter')],lambda kw:[('rank_quarter',{'evidence_id':json.loads(kw['messages'][-1]['content'])['data']['id'],'target':'2018Q2'})],'排名已计算'],[a,b,c]);check('rank excludes partial Q4',d['status']=='success' and d['ranks'][0]['ascending']==2 and d['ranks'][0]['partial_or_unconfirmed_quarters']==['2018Q4'])
e,m=run('跟2017相比呢',['与2017年同期还是全年相比？'],[b]);check('ambiguity no DB',e['sql_executions']==0)
f,m=run('同期',[[metric([['2017-04','2017-06'],['2018-04','2018-06']])],'比较完成'],[b,e]);check('two periods independent query',f['logical_queries']==2 and f['evidence'][0]['rows']==[['2017-04~2017-06','13'],['2018-04~2018-06','10.77']])
g,m=run('解释指标',[[('metric_definition',{'metric':M})],'定义'],[b]);check('definition no SQL',g['sql_executions']==0 and g['trace'][0]['status']=='success')
for label,call in [('unknown metric',metric([['2018-04','2018-06']],mid='profit')),('outside snapshot',metric([['2019-01','2019-12']])),('malformed month',metric([['2018-13','2018-14']])),('unknown evidence',('reuse_evidence',{'evidence_id':'invented','chart':True})),('unknown tool',('execute_sql',{'sql':'DROP TABLE orders'}))]:
    r,_=run(label,[[call],'无法执行'],[b]);check(label+' fails closed',r['sql_executions']==0 and r['trace'][0]['status']=='error')
r,_=run('duplicate',[[metric([['2018-04','2018-06']])],[metric([['2018-04','2018-06']])],'结束']);check('duplicate not executed',r['logical_queries']==1 and r['trace'][1]['status']=='error')
r,_=run('many',[[metric([[f'2017-{i:02}',f'2017-{i:02}']]) for i in range(1,6)],'结束']);check('query budget enforced',r['logical_queries']==4 and r['trace'][-1]['status']=='error')
with tempfile.TemporaryDirectory() as tmp:
    st=Store(Path(tmp)/'lab.sqlite');sid=st.new();tid=st.begin(sid,b['question']);st.finish(sid,tid,b);h=[t['result'] for t in st.turns(sid)]
    r,_=run('画图',[[('reuse_evidence',{'evidence_id':eid,'chart':True})],'图'],h);check('SQLite roundtrip evidence reused',r['sql_executions']==0 and r['views'][0]['rows']==[['10.77']])
# Long intervening clarifications leave evidence available.
h=[b]+[dict(revision=REVISION,question='澄清',answer='补充条件',evidence=[]) for _ in range(20)]
r,m=run('之前的履约结果',[[('reuse_evidence',{'evidence_id':eid,'chart':False})],'找到'],h);check('old valid evidence survives intervening turns',r['status']=='success' and eid in m.requests[0]['messages'][0]['content'])
print('Offline tests only: native protocol mocked; no DeepSeek / MySQL / real SQLGlot execution.')
