"""Scope-3: ordinary comparison route regression (no real API/DB)."""
import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.chatbi_agent_v6 import decision, context
from src.chatbi_context_v6 import resolve_scope, check_sql_scope
from src.chatbi_query_v6 import check_population, metric_contracts
from src.chatbi_cli import load_knowledge
from src import chatbi_service_v3 as svc
from test_v602 import Mock

K=load_knowledge()

def turn(q, kind='query', status='success'):
    return {'question':q,'kind':kind,'status':status,'interpretation':'商品销售额（已送达商品明细金额）','rows':[['2807156.64']]}

def run():
    h=[turn('2018年第二季度商品销售额是多少？')]
    q='和第一季度相比呢？'
    scope=resolve_scope(q,h)
    assert scope['periods']==[['2018-01','2018-03'],['2018-04','2018-06']]
    for text in (q,'与第一季度对比','那和第一季度相比怎么样？','和2017年第一季度相比呢？'):
        assert decision(text,h,knowledge=K)=='query',text
    for text in ('与4月相比呢？','和2017年4月相比如何？'):
        assert decision(text,[turn('2017年5月的订单量是多少？')],knowledge=K)=='query',text
    assert decision(q,h,force='agent',knowledge=K)=='agent'
    assert decision(q,h,depth='deep',knowledge=K)=='agent'
    assert decision(q,[],knowledge=K)=='light'
    assert decision(q,[turn(h[0]['question'],status='error')],knowledge=K)=='light'
    assert decision(q,[turn(h[0]['question'],kind='agent')],knowledge=K)=='light'
    assert decision('和第一季度相比，为什么增长？',h,knowledge=K)=='agent'
    assert decision('和第一季度相比，并提出核查建议',h,knowledge=K)=='light'
    assert decision('和第一季度相比，按州分组',h,knowledge=K)=='light'
    assert decision('分析2018年5月和6月的平均履约时长及差评率的变化，并提出核查建议。',knowledge=K)=='light'
    print('PASS: period-only follow-up routing, explicit analysis/depth, missing history and light path preserved')
    sql="""WITH q AS (SELECT CASE WHEN o.order_purchase_timestamp >= '2018-01-01' AND o.order_purchase_timestamp < '2018-04-01' THEN '2018Q1' WHEN o.order_purchase_timestamp >= '2018-04-01' AND o.order_purchase_timestamp < '2018-07-01' THEN '2018Q2' END AS quarter, SUM(i.price) AS sales_amount FROM orders AS o JOIN order_items AS i ON o.order_id=i.order_id WHERE o.order_status='delivered' AND o.order_purchase_timestamp >= '2018-01-01' AND o.order_purchase_timestamp < '2018-07-01' GROUP BY quarter) SELECT quarter,sales_amount FROM q ORDER BY quarter LIMIT 101"""
    def exercise():
        m=Mock([{'status':'query','sql':sql,'interpretation':'模拟季度比较'}])
        with patch.object(svc.v1,'execute_query',return_value=(['quarter','sales_amount'],[('2018Q1','2704438.38'),('2018Q2','2807156.64')],False)) as execute:
            r=svc.ask(m,'mock',K,'',q,log_enabled=False,history=h,population_check=check_population,contracts_fn=metric_contracts,confirmed_scope=scope,context_override=context(h))
            assert r['status']=='success',r
            assert execute.call_count==1 and r['context_turns']==1 and r['confirmed_time_scope']==scope
            request=json.loads(m.requests[0]['messages'][1]['content'])
            assert '2018-01-01' in request['current_question'] and '2018-07-01' in request['current_question'] and '商品销售额' in request['prior_context'][0]['question']
    if importlib.util.find_spec('sqlglot') is None:
        with patch.object(svc.v1,'validate_sql',side_effect=lambda s,t:s),patch('src.chatbi_context_v6.check_sql_scope') as check:
            exercise()
            assert check.call_count==1 and check.call_args.kwargs['require_full']
        print('PASS: V3 query path with mocked validators, model and DB; scope validator invoked')
        print('SKIP: real SQLGlot validation, dependency unavailable')
    else:
        exercise()
        print('PASS: real read-only SQLGlot and time-scope checks; model and DB mocked')

if __name__=='__main__':run()
