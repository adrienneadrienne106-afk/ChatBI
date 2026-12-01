"""Scope-4 regressions. Mocked model and DB; no credentials required."""
import sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.chatbi_context_v6 import resolve_scope, snapshot_outside, validate_period_result, ScopeError
from src.chatbi_agent_v6 import decision, lookup_followup_intent, context
from src.chatbi_cli import load_knowledge
from src import chatbi_service_v3 as svc
from test_v602 import Mock
K=load_knowledge()

def turn(q, status='success', kind='query', **kw):
    return dict(question=q,kind=kind,status=status,**kw)

def check(name,value):
    assert value,name
    print('PASS:',name)

def run():
    anchor='2018年第二季度商品销售额是多少？'
    h=[turn(anchor)]
    q='跟第一季度相比呢'
    scope=resolve_scope(q,h); intent=lookup_followup_intent(q,h,K)
    check('colloquial comparison and chronological quarter scope',decision(q,h,knowledge=K)=='query' and intent['metric']=='sales_amount' and intent['periods']==[['2018-01','2018-03'],['2018-04','2018-06']])
    check('plain annual comparison and bare year parsing',resolve_scope('和2017相比',[turn('2018年销售额是多少？')])['periods']==[['2017-01','2017-12'],['2018-01','2018-12']])
    h.append(turn(q,kind='agent',execution_path='light'))
    q19='2019年呢'; s19=resolve_scope(q19,h)
    check('whole year outside snapshot, zero-query notice available',bool(snapshot_outside(s19,K)) and decision(q19,h,knowledge=K)=='query')
    check('partially covered year is not falsely refused',snapshot_outside(resolve_scope('2018年呢',h),K) is None)
    h.append(turn(q19,'partial',kind='agent',execution_path='light'))
    for q17 in ('2017','2017年呢'):
        i17=lookup_followup_intent(q17,h,K)
        check('metric retained after failed out-of-range turn: '+q17,i17 and i17['metric']=='sales_amount' and i17['periods']==[['2017-01','2017-12']] and decision(q17,h,knowledge=K)=='query')
        h.append(turn(q17,'clarify'))
    check('anchor retained after unsupported and multiple clarification turns',context(h)[0]['question']==anchor and lookup_followup_intent('2017年呢',h,K)['metric']=='sales_amount')
    check('fresh session does not invent a metric',lookup_followup_intent('2017',[],K) is None)
    check('new metric replaces previous topic',lookup_followup_intent('2017年呢',h+[turn('2018年总订单量是多少？')],K)['metric']=='total_orders')
    for text in ('2018年第二季度各州销售额是多少？','2018年第二季度电脑配件商品销售额是多少？','2018年第二季度销售额与订单量是多少？'):
        check('complex requests not flattened: '+text,lookup_followup_intent('2017年呢',[turn(text)],K) is None)
    check('dimension/filters added in intervening turn not dropped',lookup_followup_intent('2017年呢',[turn(anchor),turn('只看SP州呢')],K) is None)
    check('force/deep and diagnosis preserved',decision('跟第一季度相比呢',[turn(anchor)],force='agent',knowledge=K)=='agent' and decision('为什么增长了？',h,knowledge=K)=='agent')
    monthly=[(f'2018-{m:02}',m) for m in range(1,7)]
    try: validate_period_result(intent,['month','sales_amount'],monthly,False)
    except ScopeError: print('PASS: six monthly rows cannot masquerade as two quarters')
    else: raise AssertionError('monthly result accepted')
    try: validate_period_result(intent,['quarter','sales_amount'],[('2018Q1',1),('2018Q3',2)],False)
    except ScopeError: print('PASS: incorrect quarter labels rejected')
    else: raise AssertionError('wrong labels accepted')
    data={'status':'query','sql':'SELECT fake','interpretation':'mock'}
    q='跟第一季度相比呢'; h=[turn(anchor)]
    m=Mock([data,data]); good=[('2018Q2','2807156.64'),('2018Q1','2704438.38')]
    with patch.object(svc.v1,'validate_sql',side_effect=lambda s,t:s),patch('src.chatbi_context_v6.check_sql_scope'),patch.object(svc.v1,'execute_query',side_effect=[(['month','sales_amount'],monthly,False),(['quarter','sales_amount'],good,False)]) as execute:
        r=svc.ask(m,'mock',K,'',q,log_enabled=False,history=h,context_override=context(h),confirmed_scope=scope,period_intent=intent)
        check('bounded repair after wrong grain, exact quarter comparison derived',r['status']=='success' and execute.call_count==2 and r['period_comparison']['delta']=='102718.26')
        check('period grain instruction delivered to model','不得擅自按月' in m.requests[0]['messages'][1]['content'])
    m=Mock([data,data])
    with patch.object(svc.v1,'validate_sql',side_effect=lambda s,t:s),patch('src.chatbi_context_v6.check_sql_scope'),patch.object(svc.v1,'execute_query',return_value=(['month','sales_amount'],monthly,False)):
        r=svc.ask(m,'mock',K,'',q,log_enabled=False,history=h,confirmed_scope=scope,context_override=context(h),period_intent=intent)
        check('two incorrect granularities never returned as success',r['status']=='error' and not r['rows'] and len(r['attempts'])==2)
    m=Mock([{'status':'clarify','interpretation':'请明确指标'},data])
    with patch.object(svc.v1,'validate_sql',side_effect=lambda s,t:s),patch('src.chatbi_context_v6.check_sql_scope'),patch.object(svc.v1,'execute_query',return_value=(['quarter','sales_amount'],good,False)):
        r=svc.ask(m,'mock',K,'',q,log_enabled=False,history=h,confirmed_scope=scope,context_override=context(h),period_intent=intent)
        check('one bounded clarification retry for confirmed simple request',r['status']=='success' and len(m.requests)==2)
    print('Model transport, validators and database mocked for service integration tests; no live Streamlit/API/MySQL verification.')

if __name__=='__main__':run()
