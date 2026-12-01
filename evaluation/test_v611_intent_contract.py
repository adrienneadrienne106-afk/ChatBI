"""Intent-specific schema regression; model output shapes are simulated, not live API captures."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_dialogue_v6 import plan_turn,finalize,anchors,REVISION
from test_v602 import Mock
K=load_knowledge(); M='average_fulfillment_days'; Q='2018年第二季度配送时长'
def check(label,ok):
    assert ok,label;print('PASS:',label)
def run(q,p,h=()):
    model=Mock([p]); out=plan_turn(model,'mock',q,list(h),K)
    assert len(model.requests)==1
    return out
base={'intent':'query','anchor':None,'metrics':[M],'time_mode':'replace','grain':'period','operation':'query','constraints':[],'presentation':{'chart':False,'detail':'auto','advice':False},'standalone':Q,'message':''}
first=run(Q,base);assert first['route']=='query'
h=finalize({'kind':'query','status':'success','question':Q,'columns':[M],'rows':[['10.77']],'truncated':False},first)
h['context_revision']='semantic-dialogue-1'
check('previous semantic revision restores persisted state',anchors([h],K)['T1'][0].wire()==first['spec'].wire())
# The exact live JSON was not logged; exercise plausible non-applicable outputs.
for q,reply in [('你好',{'intent':'chat','message':'你好！'}),('你是谁',{'intent':'chat','message':'我是 ChatBI。','time_mode':None,'grain':None,'operation':None}),('你好呀',{'intent':'chat','message':'你好！','time_mode':'none','grain':'none','operation':'chat','metrics':None,'presentation':None}),('能做什么',{'intent':'chat','message':'可以分析历史数据。','anchor':'T999','metrics':['invented'],'operation':'help'})]:
    a=run(q,reply,[h]);r=finalize(a['result'],a)
    check('chat no SQL, irrelevant fields ignored: '+q,a['route']=='chat' and r['status']=='success' and r['sql_executions']==0 and r['intent_model_calls']==1 and not r.get('dialogue_state') and anchors([h,r],K)['T1'][0].metrics==(M,))
for intent,text in [('clarify','请问想看哪个时期？'),('unsupported','缺少真实成本数据。')]:
    a=run('模拟非取数',{'intent':intent,'message':text});check('minimal '+intent,a['route']==intent and a['result']['sql_executions']==0)
a=run('这个指标怎么算',{'intent':'definition','anchor':'T1','metrics':[M]},[h]);check('minimal definition',a['route']=='definition' and a['result']['status']=='success' and a['result']['sql_executions']==0)
a=run('画刚才的数据',{'intent':'chart','anchor':'T1','constraints':[]},[h]);check('minimal chart reuses verified result',a['route']=='chart' and a['result']['reused_tables'][0]['rows']==[['10.77']] and a['result']['sql_executions']==0)
a=run('刚才查的是什么',{'intent':'recall','anchor':'T1'},[h]);check('minimal recall',a['route']=='recall' and a['result']['status']=='success')
for key in ('time_mode','grain','operation'):
    bad=dict(base);bad.pop(key);a=run(Q,bad);check('data missing '+key+' fails closed',a['route']=='clarify' and a['result']['sql_executions']==0 and key in a['result']['intent_error_detail'])
for key,val in [('time_mode',None),('operation','chat'),('grain','none'),('time_mode',[]),('metrics',['made_up']),('anchor','T999')]:
    a=run(Q,{**base,key:val},[h]);check('data invalid '+key+' fails closed',a['route']=='clarify' and a['result']['sql_executions']==0)
for intent,p in [('chart',{'intent':'chart','anchor':'T1'}),('chart',{'intent':'chart','anchor':'T1','constraints':['只看SP州']}),('recall',{'intent':'recall','anchor':'T999'}),('definition',{'intent':'definition','metrics':['invented']}),('chat',{'intent':'chat','message':None})]:
    a=run('模拟无效请求',p,[h]);check('non-data invalid relevant field: '+intent,a['result']['status']=='clarify' and a['result']['sql_executions']==0)
a=run('在当年排第几',{**base,'intent':'rank','anchor':'T1','time_mode':'annual_rank','grain':'quarter','operation':'rank'},[h]);check('previous revision ranking anchor remains usable',a['spec'].rank_target['label']=='2018Q2')
check('new revision identifier',REVISION=='semantic-dialogue-3')
print('All cases use mock model responses; no real API or database queried.')
