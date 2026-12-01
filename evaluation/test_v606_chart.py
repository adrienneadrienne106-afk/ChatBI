"""Scope-5: presentation words must not suppress independent metric retrieval.
Replay of recorded SQL/rows. No live model or database; real AST checks if installed.
"""
import json, sys, importlib.util
from pathlib import Path
from decimal import Decimal
from contextlib import ExitStack
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from src.chatbi_agent_v6 import Agent, decision, independent_scopes
from src.chatbi_query_v6 import simple_catalog_request, guard
from src.chatbi_retrieval import named_metrics
from src.chatbi_analysis_v6 import comparison_chart_series
from src.chatbi_cli import load_knowledge
from test_v602 import Mock
K=load_knowledge(); M={m['metric_id']:m for m in K['metrics']['metrics']}
D=json.loads((ROOT/'evaluation/v606_chart_evidence.json').read_text(encoding='utf8'))
T='average_fulfillment_days'; R='negative_review_rate'
Q='详细画图分析2018年5月和6月的平均履约时长及差评率的变化'
BASE='分析2018年5月和6月的平均履约时长及差评率的变化'
AST=importlib.util.find_spec('sqlglot') is not None

def check(name,condition):
    assert condition,name
    print('PASS:',name)

def groups(q): return independent_scopes(named_metrics(q,M.values()),M,q)

def run():
    for q in (Q,BASE,BASE+'，用图表展示',BASE+'，绘制柱状图',BASE+'，可视化展示',BASE+'，并提出核查建议'):
        check('separate scopes: '+q,decision(q,knowledge=K)=='light' and groups(q)==[[T],[R]])
    for q in (BASE+'，只看SP州',BASE+'，仅统计已送达订单',BASE+'，按品类拆分',BASE+'，按配送时长区间分析'):
        check('retain complex business request: '+q,not simple_catalog_request(q,M.values()) and not groups(q))
    q='详细画图分析2018年5月和6月平均履约时长与差评率的关系'
    check('joint association remains exploratory',decision(q,knowledge=K)=='agent' and not groups(q))
    es=D['evidence']; responses=[dict(status='query',sql=e['sql'],interpretation=e['interpretation']) for e in es]
    def replay(_,sql):
        # Match the historical metric, not a fabricated outcome based on the question.
        e=es[0] if T in sql and R not in sql else es[1]
        return e['columns'],[[Decimal(str(v)) if c in e['numeric'] else v for c,v in zip(e['columns'],row)] for row in e['rows']],False
    with ExitStack() as stack:
        stack.enter_context(patch('src.chatbi_query_v6.v1.execute_query',side_effect=replay))
        if not AST:
            # The default guard function imports SQLGlot; substitute the guard
            # at the function defaults only for the offline integration replay.
            import src.chatbi_query_v6 as q6
            original=q6.query.__defaults__
            stack.enter_context(patch.object(q6.query,'__defaults__',original[:-2]+(lambda sql,tables:sql,original[-1])))
            for name in ('check_population','check_sql_scope','check_focus'):
                stack.enter_context(patch.object(q6,name))
        model=Mock(responses)
        out=Agent(model,'mock',K,'unused',None,insight_mode=True,depth='balanced').run(Q,light=True)
        check('two independent tool calls, both evidence tables, same requested time',out['status']=='success' and len(out['evidence'])==2 and [x['metrics'] for x in out['trace']]==[[T],[R]] and all(x['confirmed_time_scope']['periods']==[['2018-05','2018-05'],['2018-06','2018-06']] for x in out['query_trace']))
        check('no planner/reporter/repair calls on replay',out['counters']['model_calls']==2 and out['counters']['sql_executions']==2 and out['counters']['repairs']==0 and out['planner_usage']['api_calls']==0)
        check('focus contracts exclude other metric',[[m['metric_id'] for m in t['metric_contracts']] for t in out['query_trace']]==[[T],[R]])
        facts=out['report']['insights']['facts']
        check('both changes and units verified from returned rows',any(f['metric']==T and f.get('delta')=='-2.18' and f.get('delta_unit')=='天' for f in facts) and any(f['metric']==R and f.get('delta')=='-1.16' and f.get('delta_unit')=='个百分点' for f in facts))
        charts=comparison_chart_series(facts)
        check('two unit-separated chart series',[(x['unit'],x['rows']) for x in charts]==[('天',[['2018-05',11.42],['2018-06',9.24]]),('%',[['2018-05',11.93],['2018-06',10.77]])])
        f=next(x for x in facts if x['metric']==T)
        check('missing, duplicate or truncated series not charted',not comparison_chart_series([{**f,'truncated':True},{**f,'samples':[f['samples'][0],f['samples'][0]]},{**f,'samples':[f['samples'][0],{**f['samples'][1],'value':None}]}]))
    def failed(*a,**kw): return {'status':'error','error_detail':'模拟聚合安全门拒绝'}
    out=Agent(Mock([]),'mock',K,'unused',None,query_fn=failed,insight_mode=True,depth='balanced').run(Q,light=True)
    check('no evidence still fails and does not create fictitious report JSON error',out['status']=='error' and not out['evidence'] and not out['report']['errors'] and set(out['report']['coverage_missing'])=={T,R})
    if AST:
        try: guard(D['rejected_sql'],K['schema']['tables'])
        except ValueError: print('PASS: real SQLGlot guard still rejects original UNION lineage')
        else: raise AssertionError('original unsupported projection unexpectedly accepted')
        for e in es: guard(e['sql'],K['schema']['tables'])
        print('PASS: real SQLGlot accepts independent historical SQLs')
    else:
        print('SKIP: actual SQLGlot guard/focus/scope/population (dependency unavailable); rerun locally.')
    print('Historical rows and model responses replayed; no live API, MySQL, or Streamlit browser verification.')

if __name__=='__main__': run()
