"""Offline semantic-router contract tests: mock parser outputs, never a claim of LLM accuracy."""
import sys,json,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_dialogue_v6 import plan_turn,finalize,anchors,REVISION
from src.chatbi_sessions_v6 import Store
from src.chatbi_service_v3 import ask
from src import chatbi_service_v3 as svc
from src.chatbi_query_v6 import metric_contracts
from test_v602 import Mock
K=load_knowledge();M='average_fulfillment_days';S='sales_amount';R='negative_review_rate'
def check(label,ok):
    assert ok,label;print('PASS:',label)
def p(intent='query',anchor=None,metrics=(M,),time_mode='replace',grain='period',operation='query',constraints=(),chart=False,message='',standalone='查询已知业务需求'):
    return dict(intent=intent,anchor=anchor,metrics=list(metrics),time_mode=time_mode,grain=grain,operation=operation,constraints=list(constraints),presentation=dict(chart=chart,detail='auto',advice=False),message=message,standalone=standalone)
def run(q,proposal,history=(),**kw):
    model=Mock([proposal]);plan=plan_turn(model,'mock',q,list(history),K,**kw)
    assert len(model.requests)==1 or plan['route']=='blocked'
    return plan,model
q='2018年第二季度配送时长';first,model=run(q,p());s=first['spec']
check('semantic first turn uses one parser call and validated explicit quarter',first['route']=='query' and s.state=='ready' and s.time_scope['periods']==[['2018-04','2018-06']])
h=finalize(dict(kind='query',status='success',question=q,columns=[M],rows=[['10.77']],truncated=False,model_calls=1),first)
check('successful state persisted and parser call accounted separately',h['dialogue_state']==s.wire() and h['total_model_calls_including_intent']==2)
for q2 in ['在当年排第几','那放到全年里能排哪里','这一季和同年的其他三季相比处于什么位置']:
    a,_=run(q2,p('rank','T1',time_mode='annual_rank',grain='quarter',operation='rank'),[h]);check('semantic rank: '+q2,a['route']=='query' and a['spec'].rank_target['label']=='2018Q2' and a['spec'].time_scope['periods']==[['2018-01','2018-12']] and a['context'][0]['question']==q)
    if q2=='在当年排第几': rank=a
mock=Mock([{'status':'query','sql':'SELECT fake','interpretation':'mock'}])
with patch.object(svc.v1,'validate_sql',side_effect=lambda sql,t:sql),patch('src.chatbi_context_v6.check_sql_scope'),patch.object(svc.v1,'execute_query',return_value=(['quarter',M],[('2018Q1','12'),('2018Q2','10.77'),('2018Q3','9'),('2018Q4','4')],False)) as db:
    out=ask(mock,'mock',K,'unused','在当年排第几',log_enabled=False,history=[h],context_override=rank['context'],contracts_fn=metric_contracts,query_spec=rank['spec'])
    check('backend rank replay with boundary quarter excluded',out['status']=='success' and out['period_rank']['ascending']==2 and out['period_rank']['partial_or_unconfirmed_quarters']==['2018Q4'] and db.call_count==1)
# No SQL is even requested for local routes.
for question,proposal,expected in [('你好',p('chat',metrics=(),message='你好，我可以分析历史数据。'),'chat'),('这个指标怎么算',p('definition','T1',time_mode='keep'),'definition'),('我刚才不是说了吗',p('recall','T1',time_mode='keep'),'recall'),('用图画一下刚才结果',p('chart','T1',time_mode='keep',chart=True),'chart'),('请问具体哪一年',p('clarify',metrics=(),message='请确认年份。'),'clarify'),('计算利润',p('unsupported',metrics=(),message='缺少成本数据。'),'unsupported')]:
    a,_=run(question,proposal,[h],force='agent',depth='deep');check('zero SQL non-data route: '+expected,a['route']==expected and a['result']['sql_executions']==0 and a['spec'] is None)
    if expected in ('recall','chart'): check('replay existing number',a['result']['kind']=='memory' and a['result']['reused_tables'][0]['rows']==[['10.77']])
# Failure/clarification/greeting do not destroy business anchor, even across prompt truncation.
long=[h]+[dict(kind='notice',status='clarify',question='什么意思',interpretation='请澄清') for _ in range(9)]+[dict(kind='notice',status='success',question='你好',interpretation='你好')]
a,model=run('换成2017年',p(anchor='T1'),long)
payload=json.loads(model.requests[0]['messages'][1]['content'])
check('latest valid anchor survives long clarification chain',payload['latest_valid_anchor']=='T1' and a['spec'].metrics==(M,) and a['spec'].time_scope['periods']==[['2017-01','2017-12']] and a['context'][0]['question']==q)
a,_=run('2019年呢',p(anchor='T1'),[h]);check('out of snapshot preflight',a['result']['status']=='unsupported' and a['result']['sql_executions']==0)
failed=finalize(a['result'],a);a,_=run('2017年呢',p(anchor='T1'),[h,failed]);check('unsupported turn cannot overwrite last valid business state',a['spec'].metrics==(M,) and a['spec'].time_scope['periods']==[['2017-01','2017-12']])
# Initial incomplete query can select pending raw time after user supplies metric.
ph=[dict(kind='notice',status='clarify',question='2017年',interpretation='想查询哪个指标？')]
a,_=run('商品销售额',p(anchor='T1',metrics=(S,),time_mode='keep'),ph);check('pending user time recovered without treating it as evidence',a['spec'].metrics==(S,) and a['spec'].time_scope['periods']==[['2017-01','2017-12']])
# Multi-metric independent light route.
a,_=run('详细画图分析2018年5月和6月的平均履约时长及差评率的变化',p(metrics=(M,R),operation='compare',chart=True));check('semantic multi-metric light route',a['route']=='light' and a['spec'].state=='ready' and a['spec'].metrics==(M,R))
# Constraints must survive delegation, including new semantic synonyms.
a,_=run('2018年第二季度SP州销售额',p(metrics=(S,),constraints=['SP州']),[]);check('complex filters delegated, preserved',a['spec'].state=='delegated' and 'SP州' in a['spec'].filters)
ch=finalize(dict(kind='query',status='success',question='2018年第二季度SP州销售额'),a);b,_=run('2017年呢',p(anchor='T1',metrics=(S,)),[ch]);check('inherited filter not dropped when parser omits it',b['spec'].state=='delegated' and 'SP州' in b['spec'].filters)
a,_=run('进一步看时长和差评的关系',p('analysis','T1',metrics=(M,R),time_mode='keep',grain=None,operation='association'),[h]);check('complex analysis inherits scope and context',a['route']=='agent' and a['spec'].time_scope['periods']==[['2018-04','2018-06']] and a['context'])
# Actual Agent planner receives semantic-selected context, even without legacy trigger words.
from src.chatbi_agent_v6 import Agent
b,_=run('这两项指标的关系',p('analysis','T1',metrics=(M,R),time_mode='keep',grain=None,operation='association'),[h])
agent_model=Mock([{'sections':[],'actions':[],'clarification':'模拟：请确认分箱'}])
Agent(agent_model,'mock',K,'unused',None,insight_mode=True,depth='balanced').run('这两项指标的关系',history=[h],query_spec=b['spec'],context_override=b['context'])
planner_payload=json.loads(agent_model.requests[0]['messages'][1]['content'])
check('Agent receives selected historical anchor and confirmed time',planner_payload['context'][0]['question']==q and planner_payload['confirmed_time_scope']['periods']==[['2018-04','2018-06']])
# Invalid proposals fail closed rather than going to NL2SQL.
for name,question,proposal in [('unknown metric','销售额',p(metrics=('invented',))),('unknown anchor','那个呢',p(anchor='T99',time_mode='keep')),('contradictory explicit year','2017年呢',p(anchor='T1',time_mode='keep')),('omitted explicit metric','2017年商品销售额',p()),('invalid JSON','随便','not json')]:
    a,_=run(question,proposal,[h]);check('fail closed: '+name,a['result']['status']=='clarify' and a['result']['sql_executions']==0)
a,_=run('删除所有订单',p(),[h]);check('write blocking before LLM',a['route']=='blocked' and not a['events'])
a,_=run('用2017年数据画图',p('chart','T1',time_mode='keep',chart=True),[h]);check('cannot reuse different year as chart',a['result']['status']=='clarify')
bad=dict(h,columns=[M,'customer_id'],rows=[['10.77','id']]);a,_=run('画图',p('chart','T1',time_mode='keep',chart=True),[bad]);check('raw or unapproved columns not replayed',a['result']['status']=='clarify')
with tempfile.TemporaryDirectory() as t:
    store=Store(Path(t)/'s.sqlite3');sid=store.new();tid=store.begin(sid,q);store.finish(sid,tid,h);hh=[{**x['result'],'question':x['question']} for x in store.turns(sid)];check('SQLite persisted semantic state round trip',anchors(hh,K)['T1'][0].wire()==s.wire())
print('Semantic model responses are simulated; no live API or MySQL used.')
