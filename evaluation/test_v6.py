"""Offline V6 tests. Live database/API/Streamlit are separate acceptance tests."""
import sys,json,tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from decimal import Decimal
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_sessions_v6 import Store
from src.chatbi_agent_v6 import Agent,decision,context
from src.chatbi_report_v6 import compile_report
from src.chatbi_query_v6 import result_table,guard,query

def check(x,msg):
    assert x,msg
    print('PASS:',msg)

def run():
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'sessions.db'; s=Store(p); a=s.new(); b=s.new()
        t=s.begin(a,'2018年Q2销售额'); s.finish(a,t,{'status':'success','rows':[[Decimal('123.45')]],'kind':'query','sql':'SELECT 1'}); pending=s.begin(b,'独立问题')
        s=Store(p); check(s.turns(a)[0]['result']['rows']==[['123.45']] and s.turns(b)[0]['result'] is None,'SQLite restart recovery, pending state and session isolation')
        s.rename(a,'经营分析'); check(len(s.list('经营分析'))==1 and len(s.list('Q2销售额'))==1,'rename and title/question search')
        try:s.finish(a,pending,{});raise AssertionError('cross session write')
        except ValueError:pass
        s.delete(b); check(not s.turns(b) and len(s.list())==1,'cascade delete and foreign session write protection')
    history=[{'kind':'agent','status':'success','question':'2018年第一季度与第二季度经营分析','interpretation':'按下单时间；基期Q1、本期Q2'}]
    check(decision('2018年5月销售额是多少？')=='query' and decision('分析运费和履约时长')=='agent' and decision('再看看支付方式呢？',history)=='agent' and decision('为什么？',[{'status':'error'}])=='failure_help' and decision('删除所有订单',force='agent')=='blocked','unified route / follow-up / error help / read-only block')
    check(context(history)[0]['question']==history[0]['question'],'cross-module contextual question preserved')
    rows,nums=result_table(['month','average_fulfillment_days'],[('2018-05',Decimal('12.34')),('2018-06',Decimal('9.87'))]); check(nums==['average_fulfillment_days'] and rows[0][1]=='12.34','typed aggregate result precision')
    for cols,data in [(['customer_unique_id','n'],[('ab'*16,1)]),(['category','n'],[('ab'*16,1)]),(['state','n'],[('invalid_state',1)])]:
        try:result_table(cols,data);raise AssertionError('unsafe result')
        except ValueError:pass
    check(True,'reject raw ID and suspicious dimension values')
    metric={'metric_id':'average_fulfillment_days','label_zh':'平均履约时长','unit':'天','definition':'平均天数','formula':'AVG','filters':'有效送达','grain':'订单','time_field':'订单下单时间','source_tables':['orders']}
    k={'metrics':{'metrics':[metric]},'schema':{'tables':{'orders':{}}},'tables':{},'fields':{},'relationships':{},'data_quality':{},'sql_examples':{'examples':[]}}
    def toolcall(i,name,args):return NS(id=str(i),function=NS(name=name,arguments=json.dumps(args,ensure_ascii=False)))
    class Mock:
        def __init__(self,seq): self.seq=iter(seq);self.chat=NS(completions=NS(create=self.create));self.requests=[]
        def create(self,**kw):
            self.requests.append(kw); val=next(self.seq); calls=val if isinstance(val,list) else []; return NS(choices=[NS(finish_reason='tool_calls' if calls else 'stop',message=NS(tool_calls=calls,content='' if calls else json.dumps(val,ensure_ascii=False)))],usage=NS(prompt_tokens=10,completion_tokens=5))
    def mockquery(client,model,k,p,q,ctx,mode):
        assert '履约' in q and ctx and '2018年' in ctx[0]['question']
        return {'status':'success','columns':['month','average_fulfillment_days'],'rows':rows,'numeric':nums,'sql':'SELECT AVG(...)','interpretation':'按有效送达订单计算','truncated':False,'sql_verification':'safety_and_aggregate_gate_only'}
    def no_fixed(*a): raise AssertionError('fixed seven-metric tool not requested')
    plan={'sections':[{'evidence':'E01','claims':[{'type':'value','row':1,'column':nums[0]},{'type':'difference','row':2,'other_row':1,'column':nums[0]},{'type':'relative_change','row':2,'other_row':1,'column':nums[0]}]}],'actions':[{'evidence':'E01','action':'delivery'}],'clarification':''}
    m=Mock([[toolcall(1,'query_data',{'question':'2018年5、6月平均履约时长'})],plan,plan]); out=Agent(m,'mock',k,'not-a-real-password',no_fixed,query_fn=mockquery).run('再分析平均履约时长',history)
    check(out['status']=='success' and out['report']['passed_n']==3 and out['tool_calls']==1 and out['evidence'][0]['tool']=='query_data','non-core metric agent calls generic tool only; no mandatory compare/drill')
    check(m.requests[0]['tool_choice']=='auto' and '2018年' in m.requests[0]['messages'][1]['content'] and '-2.47' in out['report']['sections'][0]['facts'][1] and '-20.02%' in out['report']['sections'][0]['facts'][2],'dynamic report arithmetic and inherited context')
    bad=json.loads(json.dumps(plan)); bad['sections'][0]['claims'] += [{'type':'value','row':99,'column':nums[0]},{'type':'value','row':1,'column':nums[0],'value':999}]; bad['actions'].append({'evidence':'E99','action':'delivery'}); result=compile_report(bad,out['evidence']);check(result['status']=='partially_verified' and result['passed_n']==3 and len(result['errors'])==3,'invalid reference and injected value rejected, valid claims retained')
    m=Mock([{'sections':[],'actions':[],'clarification':'请明确比较的两个时期。'}]); out2=Agent(m,'mock',k,'p',no_fixed,query_fn=mockquery).run('对比配送情况'); check(out2['status']=='clarify' and not out2['evidence'],'same-window clarification without fabricated data')
    from test_v5 import fixture,reader
    db=fixture()
    fixedargs={'base_start':'2018-01','base_end':'2018-03','current_start':'2018-04','current_end':'2018-06','metrics':['sales_amount']}
    fixedplan={'sections':[{'evidence':'E01','claims':[{'type':'value','row':1,'column':'current'}]}],'actions':[],'clarification':''}
    m=Mock([[toolcall(1,'compare_metrics',fixedargs)],fixedplan,fixedplan]); fixed=Agent(m,'mock',k,'p',reader(db),query_fn=mockquery).run('2018年第二季度相比第一季度的销售额变化分析')
    check(fixed['status']=='success' and len(fixed['evidence'][0]['rows'])==1 and fixed['evidence'][0]['rows'][0][0]=='sales_amount' and fixed['evidence'][0]['rows'][0][3]=='50.00','fixed tool supports selected metric and actual SQLite calculation')
    db.close()
    # Test the genuine V3 integration without API/DB, injecting the boundary functions only.
    got=[]
    def gen(client,model,selected,q,repair,ctx):got.append(q);return {'status':'query','sql':'SELECT AVG(1) AS average_fulfillment_days','interpretation':'test'}
    r=query(None,'mock',k,'p','平均履约时长',generate_fn=gen,guard_fn=lambda s,t:s,execute_fn=lambda p,s:(['average_fulfillment_days'],[(Decimal('10.25'),)],False));check(r['status']=='success' and r['rows']==[['10.25']] and got,'NL2SQL bridge orchestration with injected DB/model')
    try: import sqlglot
    except ImportError: print('SKIP: actual SQLGlot guard tests; install local project dependencies and rerun.'); return
    ts={'orders':{},'order_items':{},'customers':{}}
    for s in ['SELECT COUNT(*) AS total_orders FROM orders','SELECT c.customer_state AS state,COUNT(*) AS total_orders FROM customers c GROUP BY c.customer_state','SELECT SUM(i.price) AS sales_amount FROM order_items i']:
        assert guard(s,ts)
    for s in ['SELECT customer_id FROM orders','SELECT * FROM orders','SELECT customer_id AS state,COUNT(*) AS total_orders FROM orders GROUP BY customer_id','DELETE FROM orders','SELECT SUM(1) OVER () AS total_orders FROM orders']:
        try: guard(s,ts); raise AssertionError('accepted unsafe SQL: '+s)
        except ValueError: pass
    check(True,'real SQLGlot aggregate gate: three positive and five negative cases')
if __name__=='__main__':run()
