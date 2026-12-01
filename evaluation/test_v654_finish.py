"""Offline regression for V6.5.4. Synthetic and recorded-scope-shaped inputs, no API/DB."""
import copy,json,sys,tempfile,unittest,ast
from pathlib import Path
from types import SimpleNamespace as N
from decimal import Decimal as D
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'evaluation')]
from test_conclusion import K,ev,fixtures
from test_answer_contract import req
from test_v653_finish import n03,P,Reviewer,model_response,report,ref,value
from test_enterprise_ui import FakeStreamlit
from src.chatbi_fact_bank import FactBank
from src.chatbi_fact_report import render_fact,finalize
from src.chatbi_answer_contract import validate,complete
from src.chatbi_main_agent import MainAgent,history_context
from src.chatbi_plan_review import review_plan
from src.chatbi_risk_execution import Budget
from src.chatbi_recovery_status import recovered_parameter_errors
from src.chatbi_business_insights import contribution_totals,insight
from src.chatbi_enterprise_ui import render_result
from src.chatbi_sql_compiler import execute_plan
from src.chatbi_sessions_v6 import Store,dump
M=[['2018-01','2018-06']];MID='purchasing_users';ROWS=[[f'2018-{i:02}',v] for i,v in enumerate([6974,6400,6914,6744,6693,6061],1)]
def r(op,**kw):return req(op,metric=MID,periods=M,grain='month',**kw)
def e(rows=ROWS,**kw):return ev(MID,'e',periods=M,rows=rows,columns=['month',MID],numeric=[MID],**kw)
def calls(steps,i):return N(choices=[N(finish_reason='tool_calls',message=N(content=None,tool_calls=[N(id=f'{i}-{j}',function=N(name=t,arguments=json.dumps(a))) for j,(t,a) in enumerate(steps)]))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
class Mock:
    def __init__(self,kind,review,declare=True):self.kind=kind;self.review=review;self.declare=declare;self.i=0;self.chat=N(completions=N(create=self.create))
    def create(self,**kw):
        if 'tools' not in kw:return model_response(json.dumps(self.review,ensure_ascii=False))
        self.i+=1;i=self.i
        data=[json.loads(x['content'])['data'] for x in kw['messages'] if x['role']=='tool']
        if self.kind=='extrema':
            if i==1:return calls(([('declare_analysis',{'requirements':[r('values'),r('rank',top_k=6,order='desc')]})] if self.declare else [])+[('query_metric',{'metric':MID,'periods':M,'grain':'month'})],i)
            if i==2:return calls([('analyze_evidence',{'operation':'rank','metric':MID,'evidence_id':next(d['id'] for d in data if 'id' in d),'top_k':6,'order':'desc'})],i)
            return model_response(report(ref(data[-1]),value(next(d['id'] for d in data if 'id' in d),MID)))
        a={'metric':'total_orders','periods':P,'grain':'period','dimension':'state'}
        if i==1:return calls([('declare_analysis',{'requirements':[req('contribution',**a)]}),('query_metric',a)],i)
        if i==2:return calls([('query_metric',{**a,'periods':[p]}) for p in P],i)
        if i==3:
            ids=[d['id'] for d in data if 'id' in d];return calls([('analyze_evidence',{'operation':'contribution','metric':'total_orders','base_evidence_id':ids[0],'evidence_id':ids[1]})],i)
        return model_response(report(ref(data[-1])))
def compiler(plan,k,pw,spec):
    rows=ROWS if MID in plan.columns else n03()['sep' if '2017-09-01' in plan.sql else 'oct']['rows']
    return execute_plan(plan,k,pw,spec,guard_fn=lambda sql,t:sql,scope_fn=lambda *a,**kw:None,population_fn=lambda *a:None,execute_fn=lambda *a:(list(plan.columns),rows,False))
def run(mock):return MainAgent(mock,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True,enable_fact_report=True,enable_plan_review=True).run('复合分析问题')
class Tests(unittest.TestCase):
    def test_rank_plus_extrema_full_agent(self):
        x=run(Mock('extrema',{'status':'ok','additions':[r('extrema')]}));v=x['conclusion_verification']
        self.assertEqual(v['plan_review']['status'],'added');self.assertEqual(v['completeness']['status'],'satisfied_declared_contract');self.assertEqual(x['status'],'success');self.assertEqual(x['sql_executions'],1);self.assertEqual(x['model_calls'],4)
        f=next(f for f in x['fact_bank']['derived_facts'] if f['kind']=='extrema');row=f['rows'][0];self.assertEqual(row['min_groups'],['2018-06']);self.assertEqual(row['max_groups'],['2018-01']);self.assertEqual(row['range'],'913');self.assertAlmostEqual(float(row['relative_pct']),913/6061*100);self.assertIn('15.06 %',x['answer'])
    def test_undeclared_can_add_from_evidence(self):
        x=run(Mock('extrema',{'status':'ok','additions':[r('extrema')]},declare=False));v=x['conclusion_verification'];self.assertEqual(v['plan_review']['status'],'added');self.assertIsNone(v['original_declared_plan']);self.assertIn('913 人',x['answer']);self.assertEqual(x['sql_executions'],1)
    def test_rank_review_unresolved_visible(self):
        x=run(Mock('extrema',{'status':'unresolved','additions':[]}));self.assertEqual(x['status'],'partial');self.assertIn('不能确认是否遗漏',x['answer'])
    def test_extrema_ties_zero_and_rate(self):
        a=e([[f'2018-{i:02}',v] for i,v in enumerate([0,10,10,3,0,1],1)]);b=FactBank({'e':a},K);f=b.analyze('extrema','e',MID);z=f['rows'][0];self.assertEqual(z['min_groups'],['2018-01','2018-05']);self.assertEqual(z['max_groups'],['2018-02','2018-03']);self.assertIsNone(z['relative_pct']);self.assertIn('未定义',render_fact(b,f)['text'])
        b,*_=fixtures();f=b.analyze('extrema','r','negative_review_rate');self.assertIn('百分点',render_fact(b,f)['text'])
    def test_extrema_reject_incomplete_wrong_scope(self):
        for a in (e(ROWS[:-1]),dict(e(),truncated=True),dict(e(),sql_verification='business_semantics_unconfirmed')):
            with self.assertRaises(ValueError):FactBank({'e':a},K).analyze('extrema','e',MID)
        b=FactBank({'e':e()},K);a=r('extrema',customer_state='RJ');self.assertEqual(complete(b,{'e'},validate([a]),[],[],renderer=render_fact)['status'],'incomplete_declared_contract')
    def test_undeclared_cannot_invent_scope(self):
        b=FactBank({'e':e()},K);client=Reviewer(json.dumps({'status':'ok','additions':[r('extrema',customer_state='SP')]}));plan,v=review_plan(client,'mock','q',[],None,b,{'e'},Budget(),[],lambda _:None);self.assertIsNone(plan);self.assertEqual(v['status'],'failed')
    def test_full_plan_review_capacity(self):
        b=FactBank({'e':e()},K);p=validate([r('values'),r('rank',top_k=6,order='desc'),r('describe'),r('extrema')]);client=Reviewer(json.dumps({'status':'unresolved','additions':[]}));new,v=review_plan(client,'mock','q',[],p,b,{'e'},Budget(),[],lambda _:None);self.assertEqual(new,p);self.assertEqual(v['status'],'unresolved')
    def test_contribution_error_recovered_real_agent(self):
        x=run(Mock('contribution',{'status':'ok','additions':[]}));v=x['conclusion_verification'];self.assertEqual(x['status'],'success',x['answer']);self.assertEqual(len(v['recovered_tool_errors']),1);self.assertEqual(len([t for t in x['trace'] if t['status']=='error']),1);self.assertEqual(x['sql_executions'],2)
        f=x['fact_bank']['derived_facts'][0];self.assertEqual(contribution_totals(f)[:3],(D(4285),D(4631),D(346)));self.assertIn('8.07 %',x['answer']);self.assertIn('RS',x['answer'])
    def test_no_mask_unresolved_or_wrong_evidence(self):
        x=run(Mock('contribution',{'status':'ok','additions':[]}));v=x['conclusion_verification'];tr=x['trace'];evs=x['evidence'];views=x['views']
        for vv,ee,tt in [(dict(v,status='recovered_fact_report'),evs,tr),(dict(v,plan_review={'status':'unresolved'}),evs,tr),(v,[dict(z,customer_state='RJ') for z in evs],tr),(v,evs,tr+[{'status':'error','tool':'query_flexible','result':{'error':'unknown'}}]),(v,evs,tr[:2])]:
            self.assertFalse(recovered_parameter_errors(tt,ee,views,vv,Budget()))
        b=Budget(max_model=0)
        try:b.take('model')
        except ValueError:pass
        self.assertFalse(recovered_parameter_errors(tr,evs,views,v,b))
    def test_contribution_and_delivery_insights(self):
        b,*rest=fixtures();con,df=rest[-2:];a=render_fact(b,df)['text'];self.assertIn('业务洞察',a);self.assertIn('最大',a);self.assertIn('不代表因果',a);self.assertIn('业务洞察',render_fact(b,con)['text'])
        f=copy.deepcopy(con);f['rows'][0]['total_delta']='999'
        with self.assertRaises(ValueError):contribution_totals(f)
    def test_ui_cards_fold_and_preserve(self):
        x=run(Mock('contribution',{'status':'ok','additions':[]}));before=copy.deepcopy(x);st=FakeStreamlit();render_result(st,x);self.assertEqual(x,before)
        self.assertTrue(any(c[0]=='expander' and '27 行' in c[1][0] for c in st.calls));self.assertTrue(any(c[0]=='metric' and '4285' in c[1][1] for c in st.calls));self.assertTrue(any(c[0]=='dataframe' and '分组' in c[1][0].columns and 'TO' in c[1][0]['分组'].tolist() for c in st.calls));self.assertFalse(any(c[0]=='warning' for c in st.calls))
    def test_export_reread_and_rerun(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(Path(d)/'sessions.sqlite');sid=s.new();self.assertEqual(json.loads(dump(s.turns(sid))),[]);tid=s.begin(sid,'测试');s.finish(sid,tid,{'answer':'done'});self.assertEqual(json.loads(dump(s.turns(sid)))[0]['result']['answer'],'done')
        code=(ROOT/'app_agent_lab.py').read_text();ast.parse(code);self.assertIn('store.finish(sid,tid,r)\n            st.rerun()',code)
    def test_old_history_compatible(self):
        self.assertIn('old',history_context([{'revision':'main-agent-fact-report-2','evidence':[dict(ev(eid='old'),rows=[['2018-05',100],['2018-06',80]])]}])[0])
if __name__=='__main__':unittest.main(verbosity=2)
