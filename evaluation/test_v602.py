"""Replay real exported evidence and exercise fixed tools with the existing SQLite fixture.
No network, API credentials or local MySQL required. No claim of live SQL verification.
"""
import sys,json,copy
from pathlib import Path
from types import SimpleNamespace as NS
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_agent_v6 import Agent,normalize_month
from src.chatbi_report_v6 import comparison_pairs,compile_report,recover_report
from src.chatbi_query_v6 import query
from test_v5 import fixture,reader
D=json.loads((ROOT/'evaluation/v602_badcase_evidence.json').read_text(encoding='utf-8'))
def check(ok,msg):
    assert ok,msg
    print('PASS:',msg)
def calls(items):
    return [NS(id=str(i),function=NS(name=x['tool'],arguments=json.dumps(x['args'],ensure_ascii=False))) for i,x in enumerate(items)]
class Mock:
    def __init__(self,seq):self.seq=iter(seq);self.chat=NS(completions=NS(create=self.create));self.requests=[]
    def create(self,**kw):
        self.requests.append(kw);v=next(self.seq);cl=v if isinstance(v,list) else [];raw='' if cl else v if isinstance(v,str) else json.dumps(v,ensure_ascii=False)
        return NS(choices=[NS(finish_reason='tool_calls' if cl else 'stop',message=NS(tool_calls=cl,content=raw))],usage=NS(prompt_tokens=10,completion_tokens=2))
def run():
    check(normalize_month('2018-03-31',True)=='2018-03' and normalize_month('2018-04-01')=='2018-04' and normalize_month('2018-02-28',True)=='2018-02','normalize exact calendar boundaries')
    for x,end in [('2018-03-30',True),('2018-04-02',False),('2018-02-30',True),('2018-2',False)]:
        try:normalize_month(x,end);raise AssertionError('invalid day accepted')
        except ValueError:pass
    check(True,'reject partial/invalid dates without silent widening')
    e=D['month']['evidence'];pairs=comparison_pairs(e);check(len(pairs)==2,'real export: both scalar date pairs identified')
    plan={'sections':[{'evidence':p['evidence'],'claims':[{'type':kind,'row':1,'other_row':1,'column':p['column'],'other_evidence':p['other_evidence']} for kind in ('difference','relative_change')]} for p in pairs],'actions':[{'evidence':'E01','action':'delivery_review'}],'clarification':''}
    r=compile_report(plan,e);lines=' '.join(x for s in r['sections'] for x in s['facts']);check(r['status']=='verified' and r['passed_n']==4 and all(x in lines for x in ('-2.18 天','-19.09%','-1.16 个百分点','-9.72%')),'real export: all four cross-evidence calculations correct')
    for mutation in ('unit','filter','overlap','nested'):
        bad=copy.deepcopy(e)
        if mutation=='unit':bad[1]['units']['average_fulfillment_days']='小时'
        if mutation=='filter':bad[1]['sql']=bad[1]['sql'].replace("'delivered'","'canceled'")
        if mutation=='overlap':bad[1]['sql']=bad[1]['sql'].replace('2018-06-01','2018-05-01')
        if mutation=='nested':bad[1]['sql']=bad[1]['sql'].replace("WHERE o.order_status", "WHERE NOT (o.order_status").replace(' LIMIT 101',') LIMIT 101')
        assert len(comparison_pairs(bad))==1,mutation
    check(True,'reject mismatched unit/filter, overlapping ranges and nested date predicates')
    r=recover_report(compile_report('',e),e,D['month']['question']);lines=' '.join(x for s in r['sections'] for x in s['facts']);check(r['status']=='partially_verified' and r['passed_n']==0 and r['recovered_n']==8 and not r['coverage_missing'] and len(r['actions'])==2 and '-19.09%' in lines,'invalid JSON fallback recovers real values and comparisons without inflating model pass count')
    r=recover_report(compile_report('',e[:2]),e[:2],D['month']['question']);check('negative_review_rate' in r['coverage_missing'],'missing requested comparison remains explicit')
    q=D['quarter'];db=fixture();k={'metrics':{'metrics':[{'metric_id':m,'unit':u,'label_zh':l} for m,u,l in [('sales_amount','BRL','商品销售额'),('total_orders','笔','订单量'),('average_order_value','BRL/笔','客单价'),('purchasing_users','人','购买用户数'),('repeat_rate','%','复购率'),('late_delivery_rate','%','配送超时率'),('average_review_score','分','评价平均分')]]}}
    fixedplan={'sections':[{'evidence':'E01','claims':[{'type':'value','row':1,'column':'current'}]},{'evidence':'E02','claims':[{'type':'value','row':1,'column':'order_effect'}]}],'actions':[],'clarification':''}
    m=Mock([calls(q['fixed_calls']),'READY',fixedplan]);out=Agent(m,'mock',k,'unused',reader(db)).run(q['question'],q['history']);db.close()
    check(all(t['status']=='success' for t in out['trace']) and len(out['trace'])==4 and len(out['fixed_sql_trace'])>0,'four real date-argument calls replay successfully against SQLite fixture')
    check(m.requests[-1].get('response_format')=={'type':'json_object'} and 'tools' not in m.requests[-1] and out['status']=='success','planner READY triggers separate JSON-only report call')
    # Simulated NL2SQL returns the exact real logged rows, using no actual database/API.
    em={x['title']:x for x in e}; k={'metrics':{'metrics':[{'metric_id':x['columns'][0],'unit':x['units'][x['columns'][0]],'label_zh':x['labels'][x['columns'][0]]} for x in (e[0],e[2])]}}
    def queryfn(client,model,k,password,q,ctx,mode):return dict(em[q],status='success')
    m=Mock([calls([{'tool':'query_data','args':{'question':x['title']}} for x in e]),'READY',plan]);out=Agent(m,'mock',k,'unused',lambda *x:None,query_fn=queryfn).run(D['month']['question']);check(out['status']=='success' and out['report']['passed_n']==4 and not out['report']['coverage_missing'],'end-to-end mocked four-query agent report on real evidence')
if __name__=='__main__':run()
