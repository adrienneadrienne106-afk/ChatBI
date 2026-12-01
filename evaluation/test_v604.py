"""V6.0.4 offline tests: real exported evidence and mocked API, no live DB."""
import sys,json,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_agent_v6 import Agent
from src.chatbi_analysis_v6 import analyze,risk_flags,comparison_table,category_label
from src.chatbi_insights_v6 import make_bank
from test_v602 import Mock,calls
D=json.loads((ROOT/'evaluation/v603_evidence.json').read_text(encoding='utf8'))
def check(x,label):
    assert x,label
    print('PASS:',label)
def run():
    q=D['quarter']['evidence']; cat=q[2]; s=analyze(q,cat['id'],'delta','top_bottom')
    check('watches_gifts 63,107.89' in s and 'computers_accessories -115,535.15' in s and '74 个有效值' in s,'full real category evidence summary, not first 20')
    s=analyze(q,cat['id'],'delta','distribution');check('分组等权均值' in s and '不是订单级总体均值' in s,'distribution states unit and grain limitations')
    for mutation in ('truncated','mixed_metrics'):
        bad=copy.deepcopy(q);bad[2][mutation]=True
        try:analyze(bad,cat['id'],'delta','range');raise AssertionError('unsafe analysis accepted')
        except ValueError:pass
    check(True,'reject truncated and mixed indicator evidence')
    check(risk_flags('增长主要来自价格，而非需求扩张') and risk_flags('高价礼品天然低复购') and risk_flags('需求收缩') and not risk_flags('客单价上升，实际交易规模下降，机制待验证'),'business terminology risk lint')
    rows=comparison_table(q[1],{'sales_amount':'商品销售额','repeat_rate':'复购率'});check(len(rows)==7 and rows[0]['本期']=='2,807,156.64' and any('百分点' in x['变化'] for x in rows) and category_label('watches_gifts')=='手表与礼品','deterministic display table and category translation')
    m=D['month'];e=m['evidence'];lookup={x['title']:x for x in e};k={'metrics':{'metrics':[{'metric_id':x['columns'][0],'unit':x['units'][x['columns'][0]],'label_zh':x['labels'][x['columns'][0]]} for x in (e[0],e[2])]}}
    def queryfn(client,model,k,password,q,ctx,mode):return dict(lookup[q],status='success')
    first=calls([{'tool':'query_data','args':{'question':x['title']}} for x in e[:2]])
    more=calls([{'tool':'query_data','args':{'question':x['title']}} for x in e[2:]])
    bank=make_bank(e); plan={'blocks':[{'kind':'finding','heading':'物流与评价同步改善','facts':[f['id'] for f in bank if f['kind']=='comparison'],'text':'两项指标同步改善，机制需进一步验证。'},{'kind':'action','heading':'进一步核查','facts':[bank[-1]['id']],'text':'核查评价样本与配送时长分组。'}]}
    question=m['question']+' 为什么？'
    model=Mock([first,'READY',more,'READY',plan]);out=Agent(model,'mock',k,'unused',lambda *x:None,query_fn=queryfn,insight_mode=True,depth='balanced').run(question)
    check(out['status']=='success' and out['tool_calls']==4 and [x['event'] for x in out['exploration']]==['review_requested','review_completed'] and len(out['evidence'])==4,'gap review actually calls additional queries before reporting')
    check(len(model.requests)==5 and 'tools' not in model.requests[-1] and 'analyze_results' in [t['function']['name'] for t in model.requests[0]['tools']],'bounded review and dedicated report; new tool exposed')
    model=Mock([first,'READY',{'blocks':[{'kind':'finding','heading':'履约变化','facts':['F001'],'text':'履约时长下降。'}]}]);out=Agent(model,'mock',k,'unused',lambda *x:None,query_fn=queryfn,insight_mode=True,depth='brief').run('为什么变化了？')
    check(not out['exploration'] and len(model.requests)==3,'brief mode does not force extra review')
    model=Mock([first,'READY','READY',{'blocks':[{'kind':'finding','heading':'需求收缩','facts':['F001'],'text':'需求收缩。'}]}]);out=Agent(model,'mock',k,'unused',lambda *x:None,query_fn=queryfn,insight_mode=True,depth='balanced').run('为什么变化了？')
    check(out['status']=='partial' and out['report']['insights']['reasoning_warnings'] and out['report']['insights']['blocks'][0]['review_flags'],'overclaim warning visible and task not marked success')
    # Generic tool through actual dispatch, using a single returned scalar evidence.
    model=Mock([first,calls([{'tool':'analyze_results','args':{'evidence':'E01','column':'average_fulfillment_days','operation':'range'}}]),'READY',{'blocks':[{'kind':'finding','heading':'履约结果','facts':['F003'],'text':'返回集数值已计算。'}]}]);out=Agent(model,'mock',k,'unused',lambda *x:None,query_fn=queryfn,insight_mode=True,depth='brief').run('分析履约')
    check(out['trace'][-1]['status']=='success' and any(f['kind']=='derived' for f in out['report']['insights']['facts']),'generic deterministic analysis dispatched and enters fact bank')
if __name__=='__main__':run()
