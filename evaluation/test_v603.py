"""Offline regression for V6.0.3. Real logged evidence, mock model, no API/DB."""
import sys,json,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_insights_v6 import make_bank,compile_insights
from src.chatbi_report_v6 import comparison_pairs
from src.chatbi_agent_v6 import Agent
from src.chatbi_query_v6 import query
from test_v602 import Mock,calls
D=json.loads((ROOT/'evaluation/v603_evidence.json').read_text(encoding='utf8'))
def check(ok,txt):
    assert ok,txt
    print('PASS:',txt)
def run():
    q=D['quarter']; b=make_bank(q['evidence']); texts=' '.join(f['text'] for f in b)
    check(len(q['evidence'][2]['rows'])==74 and all(x in texts for x in ('63,107.89','55,724.14','51,867.83','-115,535.15','-72,451.29','-36,838.75')),'all 74 category rows: actual top positive and negative changes')
    check('460,817.87' in texts and '-358,099.61' in texts and '102,718.26' in texts,'category contribution reconciled with sales decomposition')
    bad=copy.deepcopy(q['evidence']);bad[2]['truncated']=True
    check(not any(f['kind']=='contribution' for f in make_bank(bad)),'truncated result never presented as complete contribution')
    bad=copy.deepcopy(q['evidence']);bad[2]['metric']='total_orders'
    check(not any(f['kind']=='contribution' for f in make_bank(bad)),'non-additive/other metric not summed as sales contribution')
    m=D['month']; pairs=comparison_pairs(m['evidence']); b2=make_bank(m['evidence']); t=' '.join(f['text'] for f in b2)
    check(len(pairs)==2 and all(x in t for x in ('2.18天','-19.09%','1.16个百分点','-9.72%')),'latest real monthly export: equivalent review denominator and both changes')
    bad=copy.deepcopy(m['evidence']);bad[3]['sql']=bad[3]['sql'].replace('AND r.review_score BETWEEN 1 AND 5','AND r.review_score BETWEEN 1 AND 4');check(len(comparison_pairs(bad))==1,'non-equivalent WHERE not normalized')
    plan={'blocks':[{'kind':'finding','heading':'物流和评价同步改善','facts':[f['id'] for f in b2 if f['kind']=='comparison'],'text':'配送体验与评价表现同步改善，但两项指标覆盖的订单范围不同，不能直接证明物流改善导致差评减少。'},{'kind':'action','heading':'核查配送时长与差评的联系','facts':[b2[-1]['id']],'text':'按实际配送时长分组比较差评率，并核查评价覆盖率与订单状态构成。'}]}
    r=compile_insights(plan,b2,m['question']);check(r['status']=='reference_checked' and not r['coverage_missing'] and r['prose_verification']=='not_independently_verified','free model prose with valid references; prose explicitly not certified')
    bad=copy.deepcopy(plan);bad['blocks'][0]['text']='差评率降低99%';bad['blocks'][1]['facts']=['F999'];r=compile_insights(bad,b2,m['question']);check(r['status']=='partial' and len(r['errors'])==2 and r['recovered_n']==2,'unbound numeric claim and nonexistent reference rejected; real comparisons recovered')
    r=compile_insights('',b2,m['question']);check(r['status']=='partial' and r['recovered_n']==2 and '核查建议尚未生成' in r['coverage_missing'],'invalid JSON still returns comparisons, marks missing advice')
    r=compile_insights(plan,make_bank(m['evidence'][:2]),m['question']);check('negative_review_rate' in r['coverage_missing'],'missing metric coverage cannot pass')
    # Test new end-to-end mode, preserving legacy test compatibility.
    e=m['evidence']; lookup={x['title']:x for x in e}; k={'metrics':{'metrics':[{'metric_id':x['columns'][0],'unit':x['units'][x['columns'][0]],'label_zh':x['labels'][x['columns'][0]]} for x in (e[0],e[2])]}}
    def queryfn(client,model,k,password,q,ctx,mode):return dict(lookup[q],status='success')
    model=Mock([calls([{'tool':'query_data','args':{'question':x['title']}} for x in e]),'READY',plan]);out=Agent(model,'mock',k,'unused',lambda *x:None,query_fn=queryfn,insight_mode=True).run(m['question']);check(out['status']=='success' and out['report']['insights']['status']=='reference_checked' and 'facts' in json.loads(model.requests[-1]['messages'][1]['content']) and 'tools' not in model.requests[-1],'new reporter end-to-end mocked with latest real evidence')
    k={'schema':{'tables':{}},'metrics':{'metrics':[]},'tables':{},'fields':{},'relationships':{},'data_quality':{},'sql_examples':{'examples':[]}}; attempts=[]
    def gen(c,model,k,q,repair,ctx):attempts.append(repair);return {'status':'query','sql':'SELECT COUNT(*) AS n','interpretation':'test'}
    def guardfn(s,t):
        if len(attempts)==1:raise ValueError('非聚合列必须是许可维度')
        return s
    out=query(None,'mock',k,'unused','订单量',generate_fn=gen,guard_fn=guardfn,execute_fn=lambda *x:(['n'],[(1,)],False));check(out['status']=='success' and len(attempts)==2 and attempts[1]['error']['code']=='aggregate_guard' and out['attempts'][0]['status']=='rejected','guard rejection logged and repaired once, no bypass')
if __name__=='__main__':run()
