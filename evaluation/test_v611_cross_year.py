"""Regression for JSON-restored period comparisons. Model and DB are simulated."""
import sys,json,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_dialogue_v6 import plan_turn,finalize,anchors
from src.chatbi_context_v6 import _parse
from src.chatbi_sessions_v6 import Store
from src.chatbi_service_v3 import ask
from src import chatbi_service_v3 as svc
from src.chatbi_query_v6 import metric_contracts
from test_v602 import Mock
K=load_knowledge(); M='average_fulfillment_days'; Q='2018年第二季度配送时长'
def check(label,ok):
    assert ok,label;print('PASS:',label)
def proposal(anchor=None,operation='query',**kw):
    return dict(intent='query',anchor=anchor,metrics=[M],time_mode='replace',grain='period',operation=operation,constraints=[],presentation=dict(chart=False,detail='auto',advice=False),standalone='查询已确认的履约时长',message='',**kw)
def plan(q,p,history=()):
    return plan_turn(Mock([p]),'mock',q,list(history),K)
f=plan(Q,proposal()); h=finalize(dict(kind='query',status='success',question=Q,columns=[M],rows=[['10.77']],truncated=False),f)
h['context_revision']='semantic-dialogue-2'
with tempfile.TemporaryDirectory() as t:
    store=Store(Path(t)/'s.sqlite3');sid=store.new();tid=store.begin(sid,Q);store.finish(sid,tid,h)
    h=[{**x['result'],'question':x['question']} for x in store.turns(sid)][0]
prior=anchors([h],K)['T1'][0].time_scope['periods'];check('restored periods use JSON lists',isinstance(prior[0],list))
for q,expected in [('跟2017相比呢',(('2017-01','2017-12'),('2018-04','2018-06'))),('跟2017年第二季度相比',(('2017-04','2017-06'),('2018-04','2018-06'))),('跟第一季度相比呢',(('2018-01','2018-03'),('2018-04','2018-06'))),('跟2018年第二季度相比',(('2018-04','2018-06'),))]:
    for v in (prior,tuple(tuple(x) for x in prior)):
        check(q+' '+type(v).__name__,_parse(q,v)==('confirmed',expected))
a=plan('跟2017相比呢',proposal('T1','compare'),[h]);check('ambiguous year vs quarter: one focused clarification, zero SQL',a['route']=='clarify' and a['result']['sql_executions']==0 and '同期' in a['result']['interpretation'] and '全年' in a['result']['interpretation'] and 'intent_error' not in a['result'])
failed=finalize(a['result'],a)
check('clarification retains original valid anchor',anchors([h,failed],K)['T1'][0].metrics==(M,))
for q,want in [('2017年第二季度',[['2017-04','2017-06'],['2018-04','2018-06']]),('2017年全年',[['2017-01','2017-12'],['2018-04','2018-06']]),('与2017年第二季度相比',[['2017-04','2017-06'],['2018-04','2018-06']])]:
    a=plan(q,proposal('T1','compare'),[h,failed]);check('confirmed comparison '+q,a['route']=='query' and a['spec'].state=='ready' and a['spec'].metrics==(M,) and a['spec'].time_scope['periods']==want and a['spec'].period_intent()['operation']=='compare')
a=plan('跟2017年第二季度相比',proposal('T1','compare'),[h]);mock=Mock([{'status':'query','sql':'SELECT fake','interpretation':'模拟'}])
with patch.object(svc.v1,'validate_sql',side_effect=lambda sql,t:sql),patch('src.chatbi_context_v6.check_sql_scope'),patch.object(svc.v1,'execute_query',return_value=(['period',M],[('2017Q2','12'),('2018Q2','10.77')],False)) as db:
    out=ask(mock,'mock',K,'unused','跟2017年第二季度相比',log_enabled=False,history=[h],context_override=a['context'],contracts_fn=metric_contracts,query_spec=a['spec'])
    check('simulated execution produces deterministic comparison',out['status']=='success' and out['period_comparison']['delta']=='-1.23' and db.call_count==1)
a=plan('2017年呢',proposal('T1'),[h]);check('replacement still replaces rather than compares',a['spec'].time_scope['periods']==[['2017-01','2017-12']])
print('All cases simulated except actual JSON/SQLite round trip. No live API or MySQL.')
