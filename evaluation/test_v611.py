"""V6.1.1 local spec cases and integration replays. No API/MySQL credentials.
60 authored expectations; held-out labels are illustrative, not an independent blind test.
Run from repository root: python -B -X utf8 evaluation/test_v611.py
"""
import sys,json,importlib.util,tempfile
from pathlib import Path
from collections import Counter,defaultdict
from contextlib import ExitStack
from decimal import Decimal
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_query_spec import resolve_query_spec,validate_standard_result,spec_instruction,terminal_result
from src.chatbi_context_v6 import ScopeError
from src.chatbi_agent_v6 import decision,Agent,context
from src.chatbi_query_v6 import metric_contracts,check_population
from src.chatbi_sessions_v6 import Store
from src import chatbi_query_v6 as q6,chatbi_service_v3 as svc
from test_v602 import Mock
K=load_knowledge(); AST=importlib.util.find_spec('sqlglot') is not None
S='sales_amount'; T='average_fulfillment_days'; R='negative_review_rate'
CASES=json.loads((ROOT/'evaluation/query_spec_cases_v611.json').read_text(encoding='utf8'))
EVIDENCE=json.loads((ROOT/'evaluation/v606_chart_evidence.json').read_text(encoding='utf8'))['evidence']


def check(name,ok):
    assert ok,name
    print('PASS:',name)


def turn(q,status='success',kind='query',**kw):return dict(question=q,status=status,kind=kind,**kw)

def projection(s):
    w=s.wire(); a={k:w[k] for k in ('metrics','operation','grain','state','dimensions')}; a.update(periods=s.time_scope['periods'],chart=s.presentation['chart']);return a

def run():
    split=defaultdict(Counter); cats=defaultdict(Counter); fields=Counter(); failures=[]; ready=0
    for c in CASES:
        s=resolve_query_spec(c['question'],c['history'],K); actual=projection(s); expected=c['expected']; hit=actual==expected
        split[c['split']].update(n=1,matched=int(hit));cats[c['category']].update(n=1,matched=int(hit));ready+=s.state=='ready'
        for k in expected: fields[k]+=actual[k]==expected[k]
        if not hit: failures.append({'id':c['id'],'actual':actual,'expected':expected})
    print(json.dumps({'n':len(CASES),'splits':split,'categories':cats,'field_matches':fields,'ready':ready,'failures':failures},ensure_ascii=False))
    check('60 authored structured requests match all evaluated fields',not failures)
    h=[turn('2018年第二季度商品销售额是多少？')]; q='跟第一季度相比呢'; s=resolve_query_spec(q,h,K)
    check('simple comparison route uses same spec',decision(q,h,knowledge=K,query_spec=s)=='query' and s.period_intent()['periods']==[['2018-01','2018-03'],['2018-04','2018-06']])
    check('explicit modes preserved',decision(q,h,force='agent',knowledge=K,query_spec=s)=='agent' and decision(q,h,depth='deep',knowledge=K,query_spec=s)=='agent')
    bad=['2018年第二季度SP州销售额','2018年第二季度销售额只统计已送达订单','2018年第二季度销售额按品类','2018年第二季度销售额超过100元的订单']
    for a in bad:
        z=resolve_query_spec('2017年呢',[turn(a)],K)
        check('unresolved business context not flattened: '+a,z.state=='delegated' and (z.filters or z.dimensions) and not z.period_intent())
    forged=turn('2018年第二季度销售额',query_spec={'metrics':['negative_review_rate'],'periods':[{'start':'2019-01-01','end':'2020-01-01'}]},sql='SELECT fake',interpretation='2019年差评率')
    z=resolve_query_spec('2017年呢',[forged],K)
    check('model output and stored spec cannot authorize date or metric',z.metrics==(S,) and z.time_scope['periods']==[['2017-01','2017-12']])
    b=resolve_query_spec('2019年呢',h,K); check('out of snapshot distinct from zero or execution error',b.state=='unsupported')
    notice=terminal_result(b)
    m=Mock([])
    with patch.object(svc.v1,'execute_query',side_effect=AssertionError('must not execute')):
        direct=svc.ask(m,'mock',K,'unused','2019年呢',log_enabled=False,query_spec=b)
        agent=Agent(m,'mock',K,'unused',None).run('2019年呢',query_spec=b)
        child=q6.query(m,'mock',K,'unused','2019年呢',query_spec=b)
    check('preflight enforced in UI helper and three backend paths, zero calls',notice['sql_executions']==0 and direct['status']==agent['status']==child['status']=='unsupported' and direct['model_calls']==direct['sql_executions']==0 and not m.requests and not child['events'])
    check('no metric in fresh year question',resolve_query_spec('2017',[],K).state=='clarify')
    check('write request not standard',resolve_query_spec('删除2017年订单量',[],K).state=='blocked')
    with tempfile.TemporaryDirectory() as tmp:
        store=Store(Path(tmp)/'test.sqlite3'); sid=store.new(); tid=store.begin(sid,h[0]['question']); store.finish(sid,tid,{'kind':'query','status':'success','query_spec':resolve_query_spec(h[0]['question'],[],K).wire()})
        turns=store.turns(sid); history=[{**t['result'],'question':t['question']} for t in turns]
        check('SQLite round trip and context restored without schema migration',resolve_query_spec(q,history,K).wire()==s.wire())
    monthly=[(f'2018-{m:02}',m) for m in range(1,7)]; good=[('2018Q2',Decimal('2807156.64')),('2018Q1',Decimal('2704438.38'))]
    for cols,rows,trunc in [(['month',S],monthly,False),(['quarter',S],[('2018Q1',1),('2018Q3',2)],False),(['quarter',S],good,True),(['quarter','state',S],[('2018Q1','SP',1),('2018Q2','SP',2)],False)]:
        try: validate_standard_result(s,cols,rows,trunc)
        except ScopeError: pass
        else: raise AssertionError('bad grain accepted')
    check('four invalid result shapes rejected',True)
    for v in ('abc',None,'NaN'):
        try: validate_standard_result(s,['quarter',S],[('2018Q1',v),('2018Q2',2)],False)
        except ScopeError: pass
        else: raise AssertionError('invalid numeric value accepted')
    check('non-numeric, missing and nonfinite values rejected',True)
    validate_standard_result(s,['quarter',S],good,False)
    trend=resolve_query_spec('2017年各月的呢',h,K)
    try: validate_standard_result(trend,['month',S],[('2018-01',1)],False)
    except ScopeError: print('PASS: out-of-scope trend label rejected')
    else: raise AssertionError('wrong trend label')
    data={'status':'query','sql':'SELECT fake','interpretation':'mock'}; model=Mock([data,data])
    with patch.object(svc.v1,'validate_sql',side_effect=lambda sql,t:sql),patch('src.chatbi_context_v6.check_sql_scope'),patch.object(svc.v1,'execute_query',side_effect=[(['month',S],monthly,False),(['quarter',S],good,False)]) as execute:
        out=svc.ask(model,'mock',K,'unused',q,log_enabled=False,history=h,context_override=context(h),contracts_fn=metric_contracts,query_spec=s)
        check('ordinary integration: one bounded repair then quarter delta',out['status']=='success' and execute.call_count==2 and out['period_comparison']['delta']=='102718.26' and out['query_spec']==s.wire())
        check('RAG and generation receive inherited metric',S in out['retrieval']['matched_metrics'] and '统一查询请求' in model.requests[0]['messages'][1]['content'])
    q='详细画图分析2018年5月和6月的平均履约时长及差评率的变化'; s=resolve_query_spec(q,[],K)
    responses=[dict(status='query',sql=e['sql'],interpretation=e['interpretation']) for e in EVIDENCE]
    def replay(_,sql):
        e=EVIDENCE[0] if T in sql and R not in sql else EVIDENCE[1]
        return e['columns'],[[Decimal(str(v)) if c in e['numeric'] else v for c,v in zip(e['columns'],row)] for row in e['rows']],False
    with ExitStack() as stack:
        stack.enter_context(patch('src.chatbi_query_v6.v1.execute_query',side_effect=replay))
        if not AST:
            original=q6.query.__defaults__;stack.enter_context(patch.object(q6.query,'__defaults__',original[:-2]+(lambda sql,tables:sql,original[-1])))
            for name in ('check_population','check_sql_scope','check_focus'):stack.enter_context(patch.object(q6,name))
        model=Mock(responses); out=Agent(model,'mock',K,'unused',None,insight_mode=True,depth='balanced').run(q,light=True,query_spec=s)
        check('spec routes presentation-independent multi-metric requests to light',decision(q,knowledge=K,query_spec=s)=='light')
        check('historical replay: separate metric scopes, same time, 2 calls',out['status']=='success' and [x['metrics'] for x in out['trace']]==[[T],[R]] and out['counters']['model_calls']==2 and out['counters']['sql_executions']==2 and out['query_spec']==s.wire())
        check('facts preserved on replay',any(f['metric']==T and f.get('delta')=='-2.18' for f in out['report']['insights']['facts']) and any(f['metric']==R and f.get('delta')=='-1.16' for f in out['report']['insights']['facts']))
        check('both query calls share original spec and distinct focus',all(t['query_spec']==s.wire() for t in out['query_trace']) and [[m['metric_id'] for m in t['metric_contracts']] for t in out['query_trace']]==[[T],[R]])
    from src.chatbi_insights_v6 import make_bank
    bank=make_bank([{'id':'E01','tool':'query_data','title':'range replay','columns':['period',S],'rows':[['2018-04~2018-06','2807156.64'],['2018-01~2018-03','2704438.38']],'numeric':[S],'units':{S:'BRL'},'labels':{S:'商品销售额'},'validated_periods':[['2018-01','2018-03'],['2018-04','2018-06']],'truncated':False}])
    check('validated range labels produce chronological facts',any(f.get('delta')=='102718.26' for f in bank))
    # Complex model path is deliberately not reduced to independent scalar metrics.
    q='进一步分析配送时长与差评率之间的关系'; h=[turn('分析2018年5月和6月平均履约时长及差评率的变化',kind='agent',execution_path='light')]; s=resolve_query_spec(q,h,K)
    model=Mock([json.dumps({'sections':[],'actions':[],'clarification':'模拟：需要分箱口径'},ensure_ascii=False)])
    out=Agent(model,'mock',K,'unused',None,insight_mode=True,depth='balanced').run(q,history=h,query_spec=s)
    check('delegated analysis retains inherited date and original goal in planner',s.state=='delegated' and s.operation=='association' and s.time_scope['periods']==[['2018-05','2018-05'],['2018-06','2018-06']] and decision(q,h,knowledge=K,query_spec=s)=='agent' and '暂定信息' in model.requests[0]['messages'][1]['content'])
    print('No live API or MySQL. '+('SQLGlot installed; actual replay guards used.' if AST else 'SQLGlot unavailable; replay guards mocked.'))

if __name__=='__main__':run()
