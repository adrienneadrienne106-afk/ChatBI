"""Fact-ID rendering and safe recovery tests, optional replay of real historical JSONL.
No API or DB calls. Historical replay is not a fresh model accuracy evaluation.
"""
import argparse,copy,json,sys,time
from pathlib import Path
from types import SimpleNamespace as N
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'evaluation')]
from test_conclusion import fixtures,ev,compiler,K,Mock
from test_answer_contract import req
from src.chatbi_fact_bank import FactBank
from src.chatbi_fact_report import verify,finalize,render_fact
from src.chatbi_answer_contract import validate
from src.chatbi_main_agent import MainAgent
from run_benchmark import method_config,schedule

results=[]
def check(name,condition):
    assert condition,name
    results.append(name);print('PASS',name)
def ref(f):return {'type':'fact','fact_id':f['fact_id']}
def values(e='e1',mid='sales_amount'):return {'type':'values','evidence_id':e,'metric':mid}
def tab(e):return {'type':'table','evidence_id':e}
def payload(*rs):return json.dumps({'reports':list(rs)},ensure_ascii=False)

def fixed():
    b,allowed,f,rf,zf,rank,share,desc,con,df=fixtures()
    def ver(name,p,expect='verified_fact_report',a=allowed):
        r=verify(p,b,a);check(name,r['status']==expect);return r
    for x in (f,rf,zf,rank,share,desc,con,df):ver('valid '+x['kind']+' '+x['metric'],payload(ref(x)))
    check('percentage point not percent', '2.22 百分点' in render_fact(b,rf)['text'])
    check('zero base undefined', '未定义' in render_fact(b,zf)['text'])
    r=ver('rank preserves ties',payload(ref(rank)));check('tie rows both included', '| 1 | SP |' in r['sections'][0]['text'] and '| 1 | MG |' in r['sections'][0]['text'])
    r=ver('share denominator and all cells',payload(ref(share)));check('explicit share denominator', '合计（分母）：**320 BRL**' in r['sections'][0]['text'] and all('| '+x+' |' in r['sections'][0]['text'] for x in ('SP','MG','RJ')))
    check('contribution total and delta', '总净变化（分母）：**20 BRL**' in render_fact(b,con)['text'] and '净变化贡献率' in render_fact(b,con)['text'])
    check('delivery summary and weights', all(x in render_fact(b,df)['text'] for x in ('组内效应','结构效应','基期评价权重','净变化')))
    ver('two whole facts in one report',payload(ref(rank),ref(share)))
    ver('standard values entire table',payload(values()))
    ver('provisional display only',payload(tab('u')),'evidence_only')
    for name,p in [('invented fact',payload({'type':'fact','fact_id':'D-fake'})),('numeric override',payload({**ref(f),'value':999})),('free prose',payload(ref(f))+'营销失败'),('extra field',json.dumps({'reports':[ref(f)],'text':'999'})),('duplicate fact',payload(ref(f),ref(f))),('bad metric',payload(values(mid='total_orders'))),('unseen history',payload(values('old'))),('provisional values',payload(values('u'))),('truncated values',payload(values('trunc'))),('bad contract',payload(values('badcontract'))),('unseen table',payload(tab('old'))),('mixed invalid atomic',payload(ref(f),ref({'fact_id':'fake'}))),('duplicate key','{"reports":[],"reports":'+json.dumps([ref(f)])+'}'),('empty','{"reports":[]}'),('too many',payload(*([ref(f)]*21))),('malformed JSON','{"reports":['),('wrong type',payload({'type':'causal'})),('nonfinite','{"reports":[{"type":"fact","fact_id":NaN}]}')]:
        r=ver(name,p,'evidence_only_fallback');check(name+' no leaked sections',not r['sections'] and not r['claims'])
    ver('derived references require all sources',payload(ref(con)),'evidence_only_fallback',{'s1'})
    # Incomplete/malformed candidates cannot become a verified candidate, but complete program facts survive.
    r=finalize('999营销失败',b,{'e1'},None,[],[],model_final=False,enable_contract=True)
    check('truncated recovery partial with only allowed facts',r['status']=='recovered_fact_report' and r['candidate_status']=='incomplete' and '999' not in r['answer'] and f['fact_id'] in r['rendered_fact_ids'] and con['fact_id'] not in r['rendered_fact_ids'])
    r=finalize(payload(ref(con)),b,{'s1'},None,[],[],model_final=True,enable_contract=True)
    check('invalid reference never recovered outside source scope',con['fact_id'] not in r['rendered_fact_ids'] and r['candidate_status']=='evidence_only_fallback')
    r=finalize(payload(values()),b,{'e1'},None,[],[],model_final=True,enable_contract=True)
    check('values-only selection cannot silently omit computed analysis',r['status']=='supplemented_fact_report' and f['fact_id'] in r['rendered_fact_ids'] and r['candidate_status']=='verified_fact_report')
    r=finalize(payload(tab('u')),b,{'u'},None,[],[],model_final=True,enable_contract=True)
    check('undisplayed table cannot count as output',r['status']=='evidence_only_fallback')
    r=finalize(payload(tab('u')),b,{'u'},None,[],[{'id':'u'}],model_final=True,enable_contract=True)
    check('provisional table remains evidence only',r['status']=='evidence_only' and not r['rendered_fact_ids'])
    plan=validate([req('share',periods=[['2018-06','2018-06']],dimension='state')]);r=finalize(payload(ref(share)),b,{'s1'},plan,[],[],model_final=True,enable_contract=True)
    check('declared share complete and denominator preserved once',r['completeness']['status']=='satisfied_declared_contract' and r['answer'].count('合计（分母）')==1)
    r=finalize(payload(ref(share)),b,{'s1'},validate([req('compare',customer_state='SP')]),[],[],model_final=True,enable_contract=True)
    check('wrong region requirement not certified',r['completeness']['status']=='incomplete_declared_contract' and '未完成的声明任务' in r['answer'])
    delivery=req('delivery_decomposition',metric='conditional_negative_review_rate',grain='month',dimension=None)
    check('implicit fixed delivery dimension normalized',validate([delivery],implicit_delivery_dimension=True)[0]['dimension']=='group_name')
    for a in (delivery,dict(delivery,dimension='state')):
        try:validate([a],implicit_delivery_dimension=a['dimension']=='state')
        except ValueError:check('legacy or wrong dimension still rejected '+str(a['dimension']),True)
        else:raise AssertionError(a)
    cfg=method_config('report',None,None,None);check('new report ablation C1 C3 C4',list(cfg)==['C1','C3','C4'] and cfg['C3']['fact_report_mode']=='off' and cfg['C4']['fact_report_mode']=='enforce')
    check('old C1 C2 C3 retained',list(method_config('conclusion',None,None,None))==['C1','C2','C3'])
    check('architecture shares new report mode',all(x['fact_report_mode']=='enforce' for x in method_config('architecture',None,None,None).values()))

class ReportMock(Mock):
    def create(self,**kw):
        self.i+=1;self.calls.append(copy.deepcopy(kw));calls=[];content=None;finish='stop'
        if self.i==1:
            if self.mode=='chat':content='你好'
            else:
                if self.mode in ('plan','missing','lengthplan'):calls.append(('declare_analysis',{'requirements':[req(customer_state='SP' if self.mode=='missing' else None)]}))
                calls.append(('query_metric',{'metric':'sales_amount','periods':[['2018-05','2018-06']],'grain':'month'}))
        else:
            data=[json.loads(m['content'])['data'] for m in kw['messages'] if m['role']=='tool'];eid=next(d['id'] for d in data if 'id' in d)
            if self.i==2 and self.mode in ('fact','bad','length','lengthplan'):
                calls=[('analyze_evidence',{'operation':'compare','metric':'sales_amount','evidence_id':eid,'base_group':'2018-05','current_group':'2018-06'})]
            elif self.mode in ('fact','bad','length','lengthplan'):
                d=data[-1];assert d['fields'] and isinstance(d['rows'][0],list)
                content=payload(ref(d)) if self.mode=='fact' else '{"reports":[999'
                if self.mode in ('length','lengthplan'):finish='length'
            elif self.mode=='table':content=payload(tab(eid))
            else:content=payload(values(eid))
        tc=[N(id=f'{self.i}-{j}',function=N(name=t,arguments=json.dumps(a))) for j,(t,a) in enumerate(calls)]
        return N(choices=[N(finish_reason='tool_calls' if tc else finish,message=N(content=content,tool_calls=tc))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))

def integration():
    for mode,expect in [('fact','verified_fact_report'),('value','verified_fact_report'),('table','evidence_only'),('bad','recovered_fact_report'),('length','recovered_fact_report'),('lengthplan','recovered_fact_report'),('plan','verified_fact_report'),('missing','verified_fact_report'),('chat','unverified_no_evidence')]:
        c=ReportMock(mode);r=MainAgent(c,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True,enable_fact_report=True).run('你好' if mode=='chat' else '比较销售额')
        v=r['conclusion_verification'];check('integration '+mode,v['status']==expect)
        if mode!='chat':check('integration no extra SQL '+mode,r['sql_executions']==1 and r['model_calls']==(3 if mode in ('fact','bad','length','lengthplan') else 2))
        if mode in ('bad','length','lengthplan'):check('no candidate leakage '+mode,r['status']=='partial' and '999' not in r['answer'] and '净变化 -20 BRL' in r['answer'] and '999' in v['candidate_raw'])
        if mode in ('plan','lengthplan'):check('plan recovered '+mode,v['completeness']['status']=='satisfied_declared_contract' and '净变化 -20 BRL' in r['answer'])
        if mode=='missing':check('missing remains partial',r['status']=='partial' and v['completeness']['status']=='incomplete_declared_contract')

def near(a,b):
    if b is None:return a is None
    if isinstance(b,str):return a==b
    return abs(float(a)-float(b))<=.00500001

def match(facts,g,op):
    by={f['kind']:f['rows'] for f in facts};rows=by.get(op,[])
    if op=='combined':
        rank=by.get('rank',[]);share=by.get('share',[]);sr={r['group']:r for r in share};return bool(rank and rank[0]['group']==g['highest_month'] and near(rank[0]['value'],g['highest_value']) and set(sr)==set(g['values']) and all(near(sr[k]['value'],v) for k,v in g['values'].items()) and near(sr[g['highest_month']]['share_pct'],g['share_pct']) and near(share[0]['observed_total'],g['total']))
    if not rows:return False
    if op in ('compare','describe','delivery_decomposition'):
        r=rows[-1];return all(k in r and near(r[k],v) for k,v in g.items())
    exp=g if op=='rank' else g['rows'];actual={r['group']:r for r in rows};ok=set(actual)=={r['group'] for r in exp} and all(all(k in actual[r['group']] and near(actual[r['group']][k],v) for k,v in r.items()) for r in exp)
    if op=='share':ok=ok and near(rows[0]['observed_total'],g['total'])
    if op=='contribution':ok=ok and near(rows[0]['total_delta'],g['total_delta'])
    return ok

def replay(path):
    logs=[json.loads(l) for l in Path(path).read_text(encoding='utf-8-sig').splitlines() if l.strip()];out=[]
    for r in logs:
        if r['method'] not in ('C2','C3'):continue
        t=r['turns'][0];x=t['result'];old=x['conclusion_verification'];reg={e['id']:e for e in x['evidence']};bank=FactBank(reg,K);allowed=set(reg);plan=None
        for z in x['trace']:
            if z['tool']=='declare_analysis' and z['status']=='success':plan=validate(z['args']['requirements'])
            if z['tool']=='analyze_evidence' and z['status']=='success':
                f=bank.analyze(**z['args']);assert f['fact_id']==z['result']['fact_id'],(r['task_id'],r['method'])
        # Old claims are deliberately invalid under new reports schema, so exercise safe recovery.
        model_final=old['status']!='incomplete';v=finalize(old.get('candidate_raw',''),bank,allowed,plan,x.get('premise_checks',[]),x['views'],model_final=model_final,enable_contract=r['method']=='C3')
        fs=[bank.derived[i] for i in v['rendered_fact_ids']];g=t['spec']['analysis_expected'];op=t['spec']['analysis_type'];ok=match(fs,g,op)
        # Exact canonical rendering from the reconstructed fact; test all required group rows present, not just metadata.
        assert v['status']=='recovered_fact_report' and ok,(r['task_id'],r['method'],v['status'],op)
        for f in fs:
            text=render_fact(bank,f)['text'];assert text in v['answer'];
            if f['kind'] in ('rank','share','contribution'):assert all('| '+z['group']+' |' in text for z in f['rows'])
        check('historical '+r['method']+' '+r['task_id']+' recovery',True)
        out.append({'method':r['method'],'task_id':r['task_id'],'old_status':old['status'],'replay_status':v['status'],'derived_matches_gold':ok,'rendered_fact_n':len(fs),'rendered_rows':sum(len(f['rows']) for f in fs),'answer':v['answer']})
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--replay');p.add_argument('--output');a=p.parse_args();fixed();integration();n=len(results);rows=replay(a.replay) if a.replay else []
    summary={'fixed_and_mock_checks':n,'historical_replay_n':len(rows),'checks':results,'replay':rows,'note':'Existing C2/C3 traces are replayed from original source evidence and successful operator arguments; old candidate is not a new C4 response. No live API, MySQL, Streamlit or new model accuracy measured.'}
    if a.output:Path(a.output).write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    print('PASS_COUNT',len(results),'fixed/mock',n,'replay',len(rows))
