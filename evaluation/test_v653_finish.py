"""Targeted V6.5.3 offline tests. No API/DB. Includes N01/N03 fixtures and adversarial coverage."""
import copy,json,sys,unittest
from pathlib import Path
from types import SimpleNamespace as N
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'evaluation')]
from test_conclusion import K,ev,fixtures
from test_answer_contract import req
from src.chatbi_answer_contract import validate,complete
from src.chatbi_fact_report import finalize,render_fact,verify,display_period
from src.chatbi_fact_bank import FactBank
from src.chatbi_sql_compiler import execute_plan
from src.chatbi_main_agent import MainAgent,REVISION,history_context
from src.chatbi_risk_execution import Budget
from src.chatbi_plan_review import review_plan
from src.chatbi_enterprise_ui import ordered_chart,render_result
from test_enterprise_ui import FakeStreamlit
G={c['id']:c for c in json.loads((ROOT/'evaluation/v653_acceptance_gold.json').read_text(encoding='utf8'))['cases']}
P=[['2017-09','2017-09'],['2017-10','2017-10']]
M=[['2017-10','2017-12']]

def raw_plan(op='values',**kw):return req(op,periods=M,grain='month',customer_state='MG',**kw)
def n01():return ev(eid='n01',periods=M,customer_state='MG',rows=[[r['month'],r['sales_amount']] for r in G['N01']['expected']['rows']])
def n03():
    rows=G['N03']['expected']['rows'];return {e:ev('total_orders',e,periods=[p],grain='period',dimension='state',columns=['state','total_orders'],rows=[[r['state'],r[k]] for r in rows]) for e,p,k in [('sep',P[0],'base'),('oct',P[1],'current')]}
def report(*r):return json.dumps({'reports':list(r)},ensure_ascii=False)
def value(e,mid='sales_amount'):return {'type':'values','evidence_id':e,'metric':mid}
def ref(f):return {'type':'fact','fact_id':f['fact_id']}
def model_response(text):return N(choices=[N(finish_reason='stop',message=N(content=text,tool_calls=[]))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
class Reviewer:
    def __init__(self,reply):self.reply=reply;self.calls=[];self.chat=N(completions=N(create=self.create))
    def create(self,**kw):self.calls.append(kw);return model_response(self.reply)
class N01Mock:
    def __init__(self,review):self.review=review;self.calls=[];self.chat=N(completions=N(create=self.create))
    def create(self,**kw):
        self.calls.append(kw)
        if 'tools' not in kw:return model_response(json.dumps(self.review,ensure_ascii=False))
        if len(self.calls)==1:
            args=[('declare_analysis',{'requirements':[raw_plan()]}),('query_metric',{'metric':'sales_amount','periods':M,'grain':'month','customer_state':'MG'})]
            return N(choices=[N(finish_reason='tool_calls',message=N(content=None,tool_calls=[N(id=str(i),function=N(name=n,arguments=json.dumps(a))) for i,(n,a) in enumerate(args)]))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))
        eid=next(json.loads(m['content'])['data']['id'] for m in kw['messages'] if m['role']=='tool' and 'id' in json.loads(m['content'])['data'])
        return model_response(report(value(eid)))
def compiler(plan,k,pw,spec):return execute_plan(plan,k,pw,spec,guard_fn=lambda sql,t:sql,scope_fn=lambda *a,**kw:None,population_fn=lambda *a:None,execute_fn=lambda *a:(list(plan.columns),n01()['rows'],False))
class Regression(unittest.TestCase):
    def check_split(self,reg,periods=P,allowed=None,views=None,**kw):
        a=req('values',metric='total_orders',periods=periods,dimension='state',**kw)
        return complete(FactBank(reg,K),set(reg) if allowed is None else set(allowed),validate([a]),[],list(reg.values()) if views is None else views,renderer=render_fact)
    def test_n03_split_values_full_contribution(self):
        reg=n03();bank=FactBank(reg,K);a=req('values',metric='total_orders',periods=P,dimension='state');b=dict(a,operation='contribution')
        f=bank.analyze('contribution','oct','total_orders',base_evidence_id='sep');self.assertEqual(len(f['rows']),27)
        self.assertEqual(f['rows'][0]['total_delta'],'346');g={r['state']:r for r in G['N03']['expected']['rows']}
        for r in f['rows']:
            self.assertAlmostEqual(float(r['contribution_pct']),g[r['group']]['contribution_pct']);self.assertEqual(int(r['delta']),g[r['group']]['delta'])
        for plan in ([a,b],[b,a]):
            r=finalize(report(ref(f)),bank,set(reg),validate(plan),[],list(reg.values()),model_final=True,enable_contract=True)
            self.assertEqual(r['completeness']['status'],'satisfied_declared_contract');self.assertEqual(r['answer'].count('| AC |'),1)
            self.assertIn('2017-09 → 2017-10',r['answer']);self.assertIn('346 笔',r['answer'])
            self.assertNotIn('2017-09~2017-09',r['answer'])
    def test_split_raw_tables(self):
        reg=n03();r=self.check_split(reg);self.assertEqual(r['status'],'satisfied_declared_contract');self.assertEqual(r['obligations'][0]['evidence_ids'],['sep','oct']);self.assertEqual(r['answer'].count('| AC |'),2)
    def test_split_missing_ambiguous_provisional_truncated(self):
        bad='incomplete_declared_contract';base=n03()
        variants=[({'sep':base['sep']},None,None),({**base,'alt':dict(base['oct'],id='alt')},None,None),({**base,'oct':dict(base['oct'],sql_verification='business_semantics_unconfirmed')},None,None),({**base,'oct':dict(base['oct'],truncated=True)},None,None),({**base,'oct':dict(base['oct'],customer_state='MG')},None,None),(base,{'oct'},None),(base,None,[base['sep']])]
        for i,(reg,allowed,views) in enumerate(variants):
            with self.subTest(i=i):self.assertEqual(self.check_split(reg,allowed=allowed,views=views)['status'],bad)
    def test_not_combined_period_or_wrong_scope(self):
        self.assertEqual(self.check_split(n03(),periods=[['2017-09','2017-10']])['status'],'incomplete_declared_contract')
        self.assertEqual(self.check_split(n03(),customer_state='RJ')['status'],'incomplete_declared_contract')
    def test_split_chart_both_required(self):
        reg=n03();a=req('chart',metric='total_orders',periods=P,dimension='state');b=FactBank(reg,K)
        self.assertEqual(complete(b,set(reg),validate([a]),[],[dict(reg['sep'],chart=True),dict(reg['oct'],chart=False)])['status'],'incomplete_declared_contract')
        self.assertEqual(complete(b,set(reg),validate([a]),[],[dict(x,chart=True) for x in reg.values()])['status'],'satisfied_declared_contract')
    def test_n01_raw_only_model_review_integration(self):
        m=N01Mock({'status':'ok','additions':[raw_plan('share')]});r=MainAgent(m,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True,enable_fact_report=True,enable_plan_review=True).run(G['N01']['question'])
        cv=r['conclusion_verification'];self.assertEqual(cv['plan_review']['status'],'added');self.assertEqual(cv['original_declared_plan'],[raw_plan()]);self.assertEqual(cv['completeness']['status'],'satisfied_declared_contract')
        self.assertEqual(r['model_calls'],3);self.assertEqual(r['sql_executions'],1);self.assertEqual(r['risk_budget']['reserved']['model'],3)
        f=next(f for f in r['fact_bank']['derived_facts'] if f['kind']=='share');self.assertAlmostEqual(float(f['rows'][0]['observed_total']),304549.1);self.assertIn('合计（分母）：**304549.1 BRL**',r['answer']);self.assertEqual(r['answer'].count('| 2017-10 |'),1)
        for row,g in zip(f['rows'],G['N01']['expected']['rows']):self.assertAlmostEqual(float(row['share_pct']),g['share_pct'])
        self.assertNotIn('未完成的声明任务',r['answer']);self.assertEqual(r['status'],'success')
    def test_review_opt_out_and_simple(self):
        for enabled,calls in [(True,3),(False,2)]:
            m=N01Mock({'status':'ok','additions':[]});r=MainAgent(m,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True,enable_fact_report=True,enable_plan_review=enabled).run('查询MG州三个月每月销售额')
            self.assertEqual(r['model_calls'],calls);self.assertEqual(r['sql_executions'],1);self.assertFalse(r['fact_bank']['derived_facts']);self.assertEqual(r['conclusion_verification']['plan_review']['status'],'no_additions' if enabled else 'not_applicable')
    def test_review_unsafe_and_invalid_fail_closed(self):
        reg={'n01':n01()};plan=validate([raw_plan()]);b=FactBank(reg,K)
        cases=[dict(raw_plan('share'),customer_state='RJ'),dict(raw_plan('share'),periods=[['2017-09','2017-12']]),dict(raw_plan('share'),metric='total_orders'),dict(raw_plan('share'),dimension='state'),dict(raw_plan('share'),operation='values'),dict(raw_plan('share'),operation='execute_sql'),dict(raw_plan('share'),sql='SELECT 1')]
        for a in cases:
            with self.subTest(a=a):
                budget=Budget();events=[];client=Reviewer(json.dumps({'status':'ok','additions':[a]}));new,review=review_plan(client,'mock','question',[],plan,b,set(reg),budget,events,lambda _:None)
                self.assertEqual(new,plan);self.assertEqual(review['status'],'failed');self.assertEqual(budget.model,1);self.assertEqual(budget.sql,0)
    def test_review_budget_and_unresolved(self):
        b=FactBank({'n01':n01()},K);p=validate([raw_plan()]);client=Reviewer('{"status":"unresolved","additions":[]}')
        for budget,expected in [(Budget(max_model=0),'failed'),(Budget(),'unresolved')]:
            new,review=review_plan(client,'mock','q',[],p,b,{'n01'},budget,[],lambda _:None);self.assertEqual(new,p);self.assertEqual(review['status'],expected);self.assertEqual(budget.sql,0)
        self.assertEqual(len(client.calls),1)
    def test_review_failure_visible(self):
        m=N01Mock({'status':'unresolved','additions':[]});r=MainAgent(m,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True,enable_fact_report=True,enable_plan_review=True).run(G['N01']['question'])
        self.assertEqual(r['status'],'partial');self.assertIn('分析需求补充检查未完成',r['answer']);self.assertEqual(r['sql_executions'],1)
    def test_review_cannot_create_data(self):
        m=N01Mock({'status':'ok','additions':[dict(raw_plan('share'),grain='quarter')]});r=MainAgent(m,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True,enable_fact_report=True,enable_plan_review=True).run(G['N01']['question'])
        self.assertEqual(r['status'],'partial');self.assertEqual(r['conclusion_verification']['completeness']['status'],'incomplete_declared_contract');self.assertEqual(r['sql_executions'],1)
    def test_date_and_history(self):
        b,allowed,f,rf,zf,rank,share,desc,con,df=fixtures()
        for fact in (f,rf,con,df):
            old=copy.deepcopy(fact);txt=render_fact(b,fact)['text'];self.assertNotIn('2018-05~2018-05',txt);self.assertNotIn('2018-06~2018-06',txt);self.assertEqual(old,fact)
        self.assertEqual(display_period('2018-05~2018-06'),'2018-05 至 2018-06')
        self.assertEqual(display_period('2018-05~2018-05'),'2018-05')
        self.assertIn('old',history_context([{'revision':'main-agent-fact-report-1','evidence':[dict(ev(eid='old'),rows=[['2018-05',100],['2018-06',80]])]}])[0])
    def test_n02_candidate_failure_still_recovers(self):
        b,allowed,*_=fixtures();f=b.analyze('compare','r','negative_review_rate',base_group='2018-05',current_group='2018-06')
        r=finalize('{"reports":[999',b,{'r'},None,[],[b.registry['r']],model_final=False,enable_contract=True)
        self.assertEqual(r['candidate_status'],'incomplete');self.assertEqual(r['status'],'recovered_fact_report');self.assertIn(f['fact_id'],r['rendered_fact_ids']);self.assertNotIn('999',r['answer'])
        self.assertEqual(verify(report(dict(ref(f),value=999)),b,{'r'})['status'],'evidence_only_fallback')
    def test_ui_reused_table_rank_and_warning(self):
        r={'status':'partial','answer':'仅展示证据。','conclusion_verification':{'status':'evidence_only'},'views':[dict(ev(eid='old'),chart=True,sql_verification='business_semantics_unconfirmed')],'ranks':[{'target':'2018Q2','comparable_quarters':['2018Q1','2018Q2'],'ascending':1,'descending':2,'coverage_note':'仅可比季度','partial_or_unconfirmed_quarters':['2018Q4']}]}
        s=FakeStreamlit();render_result(s,r);self.assertEqual(sum(x[0]=='expander' for x in s.calls),1);self.assertTrue(any(x[0]=='dataframe' for x in s.calls));self.assertTrue(any(x[0]=='vega_lite_chart' for x in s.calls));self.assertTrue(any(x[0]=='warning' for x in s.calls));self.assertTrue(any(x[0]=='write' and '2018Q2' in x[1][0] for x in s.calls))
if __name__=='__main__':unittest.main(verbosity=2)
