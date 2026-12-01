"""Offline unit + simulated Agent tests, including real V5 evidence replay."""
import sys,json
from pathlib import Path
from types import SimpleNamespace as NS
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_router import route,quarter_periods
from src.chatbi_verifier import verify,canonical_report
from src.chatbi_agent_v51 import Agent
from src.chatbi_agent_tools import Analytics,DIMS
from test_v5 import fixture,reader
from run_agent_eval_v51 import evaluate

def run():
    routes=[('销售额最高的5个品类是什么？','query'),('各州销售额和客单价','query'),('2018年第二季度订单量是多少','query'),('2018年第二季度相比第一季度的订单量','query'),('对2018年第二季度进行全面诊断，与第一季度相比','agent'),('比较2018年Q1与Q2经营情况，找出经营问题','agent'),('经营体检','agent'),('销售额为什么下降','query'),('为什么','clarify'),('删除所有取消订单','blocked'),('DROP TABLE orders','blocked'),('综合诊断广告转化率和净利润','clarify'),('各州复购率','query'),('平台净利润是多少','query'),('比较销售额环比并给出改善建议','agent'),('修改所有评价为5分','blocked')]
    for q,w in routes: assert route(q)['route']==w,(q,route(q),w)
    assert route('为什么',previous_failed=True)['route']=='failure_help'
    assert route('2018年第二季度全面诊断，对比第一季度')['periods']==[('2018-01','2018-03'),('2018-04','2018-06')]
    assert quarter_periods('2018年Q2与2017年Q2') is None and quarter_periods('2018年Q3与Q2') is None
    print('PASS: 16种路由、失败追问、季度提取及日期边界')
    ev=json.loads((ROOT/'evaluation/verifier_regression_evidence.json').read_text(encoding='utf8'))
    cases=[({'type':'intersection','evidences':['E02','E05','E08'],'group':'RJ','condition':'top_adverse'},False),({'type':'intersection','evidences':['E02','E05','E08'],'group':'RS','condition':'top_adverse'},True),({'type':'intersection','evidences':['E03','E06','E09'],'group':'telephony','condition':'down'},False),({'type':'direction','evidence':'E03','group':'telephony','direction':'up'},True),({'type':'additive','dimension':'state','metric':'total_orders','value':False},False),({'type':'additive','dimension':'state','metric':'total_orders','value':True},True),({'type':'additive','dimension':'category','metric':'total_orders','value':True},False),({'type':'additive','dimension':'category','metric':'total_orders','value':False},True),({'type':'value','evidence':'E01','metric':'sales_amount','field':'current','value':2807156.64},True),({'type':'value','evidence':'E01','metric':'sales_amount','field':'current','value':2807156.65},False),({'type':'rank','evidence':'E02','group':'RJ','rank':1},False),({'type':'rank','evidence':'E02','group':'RN','rank':1},True),({'type':'value','evidence':'E99','field':'delta','value':1},False),({'type':'value','evidence':'E11','field':'residual','value':0},True),({'type':'direction','evidence':'E03','group':'invented','direction':'up'},False),({'type':'additive','dimension':'state','metric':'total_orders','value':'true'},False)]
    for c,w in cases: assert verify({'claims':[c]},ev)['passed']==w,(c,verify({'claims':[c]},ev))
    assert not verify('{"claims":[{"value":NaN}]}',ev)['passed']; assert not verify({'claims':[]},ev)['passed']; assert not verify({'claims':[cases[1][0],cases[0][0]]},ev)['rendered']
    text=canonical_report(ev); assert '客户所在州：上述3项指标不利前五的交集为 RS' in text and '残差 0.00 BRL' in text
    gold=json.loads((ROOT/'evaluation/agent_cases_v51.json').read_text(encoding='utf8'))[0]; old=json.loads((ROOT/'evaluation/verifier_regression_evidence.json').read_text(encoding='utf8')); out={'status':'success','report':text,'evidence':old,'trace':[],'api_calls':0,'prompt_tokens':0,'completion_tokens':0,'usage_responses':0,'seconds':0}; score=evaluate(gold,out); assert score['task_pass'],score
    print('PASS: 16条真实证据声明正反例、原三类Badcase、非法JSON、报告交集、独立金标比对')
    def call(id,name,args):return NS(id=id,function=NS(name=name,arguments=json.dumps(args)))
    def response(calls=(),text='',reason=None):return NS(choices=[NS(finish_reason=reason or ('tool_calls' if calls else 'stop'),message=NS(tool_calls=list(calls),content=text))],usage=NS(prompt_tokens=10,completion_tokens=10))
    class Mock:
        def __init__(self,mode):self.i=0;self.mode=mode;self.chat=NS(completions=NS(create=self.create))
        def create(self,**kw):
            self.i+=1
            if self.i==1:return response([call('first','compare_metrics',{})])
            if self.i==2:
                if self.mode=='partial':return response(reason='length')
                metrics=[r['metric'] for r in json.loads(kw['messages'][-1]['content'])['priority_issues']]; return response([call(f'{i}{j}','drilldown',{'metric':m,'dimension':d}) for i,m in enumerate(metrics) for j,d in enumerate(DIMS)])
            if self.i==4:assert 'response_format' in kw and 'tools' not in kw
            correct=self.mode=='valid' or (self.mode=='repair' and self.i==4)
            return response(text=json.dumps({'claims':[{'type':'value','evidence':'E01','metric':'total_orders','field':'base','value':3 if correct else 999}]}))
    db=fixture(); engine=Analytics(reader(db),'2018-01','2018-03','2018-04','2018-06')
    for mode,status,verification,calls in [('valid','success','verified',3),('repair','success','verified_after_repair',4),('fallback','fallback','deterministic_fallback',4),('partial','partial','deterministic_fallback',2)]:
        out=Agent(engine,Mock(mode)).run('test'); assert (out['status'],out['verification_status'],out['api_calls'])==(status,verification,calls),out
        assert '999.00' not in out['report']
    db.close(); print('PASS: 模拟Agent成功、一次修正、确定性回退、部分证据保留')
    print('V5.1 offline tests passed; live MySQL/DeepSeek and Streamlit require acceptance.')
if __name__=='__main__':run()
