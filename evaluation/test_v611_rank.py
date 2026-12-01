"""User-reported relative-rank regression; offline only, no API or MySQL."""
import sys
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_query_spec import resolve_query_spec,period_rank,terminal_result
from src.chatbi_context_v6 import continuation,ScopeError
from src.chatbi_agent_v6 import decision,context
from src import chatbi_service_v3 as svc
from src.chatbi_query_v6 import metric_contracts
from test_v602 import Mock
K=load_knowledge(); MID='average_fulfillment_days'
def check(name,ok):
    assert ok,name
    print('PASS:',name)
def turn(q,**kw):return {'question':q,'kind':'query','status':'success',**kw}
h=[turn('2018年第二季度配送时长',columns=[MID],rows=[['10.77']])]
q='在当年排第几'; s=resolve_query_spec(q,h,K)
check('relative reference retains metric and target, authorizes annual comparison',s.state=='ready' and s.metrics==(MID,) and s.rank_target['label']=='2018Q2' and s.time_scope['periods']==[['2018-01','2018-12']] and s.grain=='quarter' and s.operation=='rank')
check('context and route',continuation(q,h) and len(context(h))==1 and decision(q,h,knowledge=K,query_spec=s)=='query')
for q2 in ('当年排名第几？','这个季度在全年排名如何','在同年位列第几','该季度在该年内排第几'):
    v=resolve_query_spec(q2,h,K)
    check(q2,v.rank_target==s.rank_target and v.metrics==s.metrics)
for hh in ([],[turn('2018年配送时长')],[turn('2018年第二季度SP州销售额')],[turn('2018年第二季度销售额及订单量')],[turn('2018年第二季度按月配送时长')]):
    v=resolve_query_spec(q,hh,K)
    check('ambiguous anchor not promoted: '+str([x['question'] for x in hh]),v.state=='clarify' and not v.rank_target and terminal_result(v)['sql_executions']==0)
new=resolve_query_spec('2017年销售额',h,K)
check('explicit new topic does not inherit unrelated rank',new.metrics==('sales_amount',) and not new.rank_target)
cols=['quarter',MID]; rows=[('2018Q1','12.23'),('2018Q2','10.77'),('2018Q3','9.50'),('2018Q4','2.00')]
r=period_rank(s,cols,rows,False,K)
check('synthetic values: both rank directions, partial Q4 excluded',r['ascending']==2 and r['descending']==2 and r['comparable_quarters']==['2018Q1','2018Q2','2018Q3'] and r['partial_or_unconfirmed_quarters']==['2018Q4'])
for rr,trunc in [(rows[1:],False),(rows,True),(rows+ [('2018-Q2','10.77')],False),(rows+[('2017Q4','3')],False)]:
    try: period_rank(s,cols,rr,trunc,K)
    except ScopeError: pass
    else: raise AssertionError('invalid rank population accepted')
check('missing complete quarter, truncated, duplicate, wrong year rejected',True)
model=Mock([dict(status='query',sql='SELECT mock',interpretation='模拟季度数据')])
with patch.object(svc.v1,'validate_sql',side_effect=lambda sql,t:sql),patch('src.chatbi_context_v6.check_sql_scope'),patch.object(svc.v1,'execute_query',return_value=(cols,rows,False)) as db:
    out=svc.ask(model,'mock',K,'unused',q,log_enabled=False,history=h,context_override=context(h),query_spec=s,contracts_fn=metric_contracts)
    check('mock ordinary service returns deterministic ranking and no extra model call',out['status']=='success' and out['period_rank']==r and db.call_count==1 and len(model.requests)==1)
    check('model gets original metric and ranking target',MID in out['retrieval']['matched_metrics'] and '2018Q2' in model.requests[0]['messages'][1]['content'])
print('All rank regression checks passed. Synthetic values; no live SQL parser/API/MySQL.')
