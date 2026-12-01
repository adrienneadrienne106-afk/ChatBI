"""V6.0.6 scope-2: offline regression, no DeepSeek/MySQL credentials.
SQLGlot-dependent tests run if installed; absence is explicitly reported.
"""
import json, sys, importlib.util
from pathlib import Path
from unittest.mock import patch
from datetime import datetime
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.chatbi_context_v6 import resolve_scope, scope_instruction, check_tool_scope, check_sql_scope, ScopeError, merge_ranges, intersect_ranges
from src.chatbi_agent_v6 import Agent, context
from src.chatbi_cli import load_knowledge
from src import chatbi_query_v6 as q6, chatbi_service_v3 as svc
from test_v602 import Mock, calls
from test_v5 import fixture, reader

K=load_knowledge()
MONTH='分析2018年5月和6月的平均履约时长及差评率的变化，并提出核查建议。'
FOLLOWUP='进一步分析配送时长与差评率之间的关系，看看差评主要集中在哪些配送时长区间。'
PAIR=[['2018-05','2018-05'],['2018-06','2018-06']]
QUARTERS=[['2018-01','2018-03'],['2018-04','2018-06']]

def turn(q,status='success',**kwargs): return dict(question=q,kind='agent',status=status,**kwargs)
def check(name,condition):
    assert condition,name
    print('PASS:',name)
def denied(fn,*args,**kw):
    try: fn(*args,**kw)
    except ScopeError: return True
    return False

def run():
    history=[turn('2018年第二季度商品销售额是多少？'),turn('和第一季度相比呢？')]
    history.extend(turn('为什么增长了？',status) for status in ('success','partial','clarify','partial','error'))
    q='客单价为什么会上升？'
    scope=resolve_scope(q,history)
    check('季度比较从长会话、partial/clarify/error后继承，且只以用户原话授权',scope['periods']==QUARTERS and scope['inherited'])
    check('缩短模型摘要仍保留话题锚点',context(history)[0]['question']==history[0]['question'])
    month_scope=resolve_scope(FOLLOWUP,[turn(MONTH,interpretation='错误的2017年全历史',sql='SELECT 1')])
    check('轻量分析转复杂分析继承两个月，而不是模型解释中的错误日期',month_scope['periods']==PAIR and month_scope['inherited'])
    check('显式切换年份、季度、州筛选时正确处理时间',resolve_scope('改成2017年第三季度和第四季度',history)['periods']==[['2017-07','2017-09'],['2017-10','2017-12']] and resolve_scope('只分析SP州呢？',history)['periods']==QUARTERS)
    check('独立问题、新会话不继承，用户明确全历史可覆盖',resolve_scope('支付方式有哪些？',history)['state']=='none' and resolve_scope(FOLLOWUP)['state']=='none' and resolve_scope('改为全历史',history)['state']=='all')
    check('无年份不臆造；复杂日期不退回旧期间',resolve_scope('对比第一季度和第二季度')['state']=='unparsed' and resolve_scope('改成2018年5月1日至6月20日',history)['state']=='unparsed')
    check('紧凑月份与非连续月份保留正确范围',resolve_scope('2018年5、6月')['periods']==PAIR and resolve_scope('2018年5-7月')['periods']==[['2018-05','2018-07']] and resolve_scope('2018年5月和8月')['periods']==[['2018-05','2018-05'],['2018-08','2018-08']])
    check('连续日期范围不受后续指标连接词影响',resolve_scope('2018年5月至8月的履约时长与差评率')['periods']==[['2018-05','2018-08']] and resolve_scope('2018年5月至7月和9月')['periods']==[['2018-05','2018-07'],['2018-09','2018-09']])
    check('配送时长不是日历时间；显式事件时间不误用下单时间',resolve_scope('进一步分析超过30天的订单',[turn(MONTH)])['periods']==PAIR and resolve_scope('按送达日期统计2018年5月',[])['state']=='unparsed')
    check('子问题显式扩大范围或改为全历史被拒绝',denied(check_tool_scope,'2017年1月至2018年8月统计差评率',month_scope) and denied(check_tool_scope,'查询全历史数据',month_scope))
    check_tool_scope('只核查2018年5月差评率',month_scope)
    a,b,c=map(datetime.fromisoformat,['2018-05-01','2018-06-01','2018-07-01'])
    check('半开时间区间合并、交集；非日期谓词不能授权日期',merge_ranges([(a,b),(b,c)])==[(a,c)] and intersect_ranges([(a,c)],[(b,c)])==[(b,c)])
    # Replay deterministic preflight: no DB/model child calls for explicit widening; cache second failure.
    wrong={'tool':'query_data','args':{'question':'2017年1月至2018年8月按配送时长分组统计差评率'}}
    good={'tool':'query_data','args':{'question':'2018年5月和6月按配送时长分组统计差评率'}}
    used=[]
    def lookup(client,model,k,p,question,ctx,mode):
        used.append(question)
        assert ctx[-1]['confirmed_time_scope']['periods']==PAIR
        return {'status':'success','columns':['group_name','negative_review_rate'],'rows':[['0-3',5],['4-7',9]],'numeric':['negative_review_rate'],'sql':'mock','interpretation':'模拟结果','truncated':False,'sql_verification':'mock'}
    plan={'sections':[{'evidence':'E01','claims':[{'type':'value','row':1,'column':'negative_review_rate'}]}],'actions':[],'clarification':''}
    m=Mock([calls([wrong,wrong,good]),'READY',plan]); out=Agent(m,'mock',K,'',None,query_fn=lookup).run(FOLLOWUP,[turn(MONTH)])
    check('错误子查询不执行且缓存；修正后的子查询执行', [x['status'] for x in out['trace']]==['error','cached_error','success'] and len(used)==1 and out['confirmed_time_scope']['periods']==PAIR)
    wire=json.loads(m.requests[0]['messages'][1]['content'])
    check('Planner收到独立结构化日期及来源',wire['confirmed_time_scope']['periods']==PAIR and '2018-07-01' in wire['time_scope_instruction'])
    # Fixed tools execute against real SQLite fixture (mock LLM transport).
    args=dict(base_start='2018-01',base_end='2018-03',current_start='2018-04',current_end='2018-06')
    call={'tool':'decompose_sales','args':args}
    clarify={'sections':[],'actions':[],'clarification':'请指定要比较的两个时期（YYYY-MM）'}
    fixed_plan={'sections':[],'actions':[],'clarification':''}
    db=fixture()
    try:
        m=Mock([clarify,calls([call]),'READY',fixed_plan]); out=Agent(m,'mock',K,'',reader(db)).run(q,history)
        check('已有日期时一次有界澄清复核，固定工具成功执行',out['trace'][0]['status']=='success' and len(out['fixed_sql_trace'])>0 and out['exploration'][0]['event']=='confirmed_time_replan')
        out=Agent(Mock([calls([call,dict(call,args=dict(base_start='2018-01-01',base_end='2018-03-31',current_start='2018-04-01',current_end='2018-06-30'))]),'READY']),'mock',K,'',reader(db)).run('为什么增长了？')
        check('等价完整月日期参数规范化后复用确定性错误', [x['status'] for x in out['trace']]==['error','cached_error'] and not out['fixed_sql_trace'])
    finally: db.close()
    # Test wiring of ordinary and generic SQL validation and bounded repair with an injected scope checker.
    # The next block separately exercises the real SQLGlot parser if installed.
    def fake_guard(sql,tables):return sql
    def simulated_scope(sql,scope,**kw):
        assert scope['periods']==PAIR
        if 'wrong' in sql: raise ScopeError('模拟时间越界')
    fake_data=lambda s:{'status':'query','sql':s,'interpretation':'模拟口径'}
    with patch.object(svc.v1,'validate_sql',fake_guard),patch('src.chatbi_context_v6.check_sql_scope',side_effect=simulated_scope),patch.object(svc.v1,'execute_query',return_value=(['sales_amount'],[(10,)],False)) as execute:
        m=Mock([fake_data('SELECT wrong'),fake_data('SELECT right')]); r=svc.ask(m,'mock',K,'',MONTH,log_enabled=False,confirmed_scope=month_scope,context_override=[])
        check('普通问数越界后只修复一次，错误SQL不执行',r['status']=='success' and execute.call_count==1 and execute.call_args.args[1]=='SELECT right' and len(m.requests)==2)
    with patch.object(q6,'check_sql_scope',side_effect=simulated_scope),patch.object(q6,'check_population'):
        m=Mock([fake_data('SELECT wrong'),fake_data('SELECT wrong')]); executed=[]
        r=q6.query(m,'mock',K,'','商品销售额',confirmed_scope=month_scope,guard_fn=fake_guard,execute_fn=lambda *x:executed.append(x))
        check('通用SQL两次越界均拒绝，不进入数据库',r['status']=='error' and not executed and len(r['attempts'])==2)
    if importlib.util.find_spec('sqlglot') is None:
        print('SKIP: actual SQLGlot scope tests (dependency unavailable); run on local project environment.')
        return
    prefix='SELECT COUNT(*) AS n FROM orders AS o WHERE '
    bounded="o.order_purchase_timestamp >= '2018-05-01' AND o.order_purchase_timestamp < '2018-07-01'"
    check_sql_scope(prefix+bounded,month_scope,require_full=True)
    check_sql_scope(prefix+'('+bounded+') AND o.order_status = \'delivered\'',month_scope,require_full=True)
    check_sql_scope("WITH a AS ("+prefix+bounded+") SELECT n FROM a",month_scope,require_full=True)
    check('actual SQLGlot: literal bounds and bounded CTE accepted',True)
    for sql in [prefix+'1=1',prefix+bounded.replace('2018-05-01','2017-01-01'),prefix+'('+bounded+') OR 1=1',prefix+"o.order_delivered_customer_date >= '2018-05-01' AND o.order_delivered_customer_date < '2018-07-01'",'SELECT COUNT(*) FROM orders',prefix+bounded.replace('2018-07-01','2018-06-01')]:
        assert denied(check_sql_scope,sql,month_scope,require_full=True),sql
    check('actual SQLGlot: unbounded/widened/OR/wrong field/narrowing rejected',True)
    noncont=resolve_scope('2018年5月和8月')
    assert denied(check_sql_scope,prefix+bounded.replace('2018-07-01','2018-09-01'),noncont)
    check_sql_scope(prefix+"(o.order_purchase_timestamp >= '2018-05-01' AND o.order_purchase_timestamp < '2018-06-01') OR (o.order_purchase_timestamp >= '2018-08-01' AND o.order_purchase_timestamp < '2018-09-01')",noncont,require_full=True)
    check('actual SQLGlot: disjoint periods reject gap and accept OR union',True)
    # Ensure real SQL from the uploaded regression evidence remains compatible.
    evidence=json.loads((ROOT/'evaluation/v605_evidence.json').read_text(encoding='utf8'))
    check_sql_scope(evidence['standard']['sql'],month_scope,require_full=True)
    check('actual SQLGlot: prior multi-metric evidence query scope accepted',True)

if __name__=='__main__':run()
