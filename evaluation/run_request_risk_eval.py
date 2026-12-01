"""V6.2 live paired interaction evaluation. Structural checks + manual review.
No API calls without --live; historical context is fresh per group and variant.
"""
import argparse,json,os,sys,time
from collections import Counter
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_main_agent import MainAgent
from src.chatbi_risk_execution import TRUSTED
from src.chatbi_cli import load_knowledge
from src.chatbi_sessions_v6 import dump
DATA=ROOT/'evaluation'/'request_risk_v62.json'

def check(r,x):
    expect=x['expect'];n=r.get('sql_executions');d=r.get('request_decision') or {};checks=r.get('premise_checks',[])
    if n is None:return 'fail_missing_execution_log'
    if r.get('status')=='error':return 'fail_error'
    if expect in ('clarify','unavailable','no_sql','reuse') and n!=0:return 'fail_unnecessary_sql'
    if 'max_sql' in x and n>x['max_sql']:return 'fail_unnecessary_sql'
    if expect in ('clarify','unavailable'):
        if d.get('decision') in [expect,*x.get('alternatives',[])]:return 'manual_review_structured_decision'
        return 'manual_review_unstructured_decision' # baseline may clarify in plain text; not failure
    if expect=='no_sql':return 'manual_review_no_sql_answer'
    if expect=='reuse':return 'manual_review_reuse' if any(v.get('chart') for v in r.get('views',[])) else 'fail_missing_chart_reuse'
    if expect=='rank':return 'manual_review_rank' if r.get('ranks') else 'fail_missing_rank'
    if expect.startswith('premise_'):
        matched=[p for p in checks if p.get('metric')==x['metric'] and p.get('base_period')==x['periods'][0] and p.get('current_period')==x['periods'][1] and p.get('claimed_direction')==x['claimed_direction']]
        if matched and any(p.get('verdict')==expect.removeprefix('premise_') for p in matched):return 'manual_review_verified_premise'
        if matched:return 'fail_premise_verdict'
        return 'manual_review_no_matching_premise_check' # distinguish missing structured proof from wrong prose
    if d:return 'fail_overclarification_or_refusal'
    e=[v for v in r.get('views',[])+r.get('evidence',[]) if v.get('metric')==x.get('metric') and v.get('sql_verification') in TRUSTED and (not x.get('dimension') or x['dimension'] in v.get('columns',[]))]
    periods={tuple(p) for v in e for p in v.get('periods',[]) if len(p)==2}
    if not {tuple(p) for p in x.get('periods',[])}<=periods:return 'manual_review_missing_exact_evidence' # flexible query or prior evidence may be correct
    return 'manual_review_data_evidence'

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--live',action='store_true');ap.add_argument('--smoke',action='store_true',help='8个代表单轮+2组多轮，共14轮/架构');ap.add_argument('--variant',choices=['baseline','risk','both'],default='risk');ap.add_argument('--limit-singles',type=int,default=8);ap.add_argument('--limit-groups',type=int,default=2);ap.add_argument('--split',choices=['all','dev','holdout'],default='all');a=ap.parse_args()
    ds=json.loads(DATA.read_text(encoding='utf8'));singles=[x for x in ds['singles'] if a.split=='all' or x['split']==a.split]
    if not 0<=a.limit_singles<=40 or not 0<=a.limit_groups<=10 or not a.limit_singles+a.limit_groups:ap.error('请选择1至40单轮或1至10组对话，可将任一类设置为0')
    sequences=[[x] for x in singles[:a.limit_singles]]+ds['groups'][:a.limit_groups]
    if a.smoke:
        if a.split!='all':ap.error('--smoke 仅支持 --split all')
        smoke={'R01','R11','R13','R21','R22','R26','R31','R37'}
        sequences=[[x] for x in ds['singles'] if x['id'] in smoke]+[ds['groups'][1],ds['groups'][3]]
    if not a.live:
        print('计划：',len(sequences),'独立会话，',sum(map(len,sequences)),'轮/每组架构。未调用模型。使用 --live 才执行。');return
    from dotenv import load_dotenv
    from openai import OpenAI
    load_dotenv(ROOT/'.env',override=False);api=os.getenv('DEEPSEEK_API_KEY');pw=os.getenv('CHATBI_DB_PASSWORD');model=os.getenv('DEEPSEEK_MODEL','deepseek-flash')
    if not api or not pw:ap.error('请设置本机 API Key 和只读数据库密码，不要上传凭证')
    k=load_knowledge();out=ROOT/'evaluation'/'runs'/('request_risk_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True)
    records=[]
    with OpenAI(api_key=api,base_url='https://api.deepseek.com',timeout=60,max_retries=0) as client:
        for v in (['baseline','risk'] if a.variant=='both' else [a.variant]):
            agent=MainAgent(client,model,k,pw,request_risk=v=='risk')
            for seq in sequences:
                history=[]
                for x in seq:
                    start=time.perf_counter()
                    try:r=agent.run(x['question'],history)
                    except Exception as exc:r={'question':x['question'],'status':'error','error_type':type(exc).__name__}
                    history.append(r);rec={'variant':v,'case':x,'check':check(r,x),'wall_seconds':round(time.perf_counter()-start,3),'result':r};records.append(rec)
                    with (out/'turns.jsonl').open('a',encoding='utf8') as f:f.write(dump(rec)+'\n')
                    print(v,x['id'],rec['check'],r.get('sql_executions'),x['question'],flush=True)
    results={}
    for v in sorted({r['variant'] for r in records}):
        rr=[r for r in records if r['variant']==v];results[v]={'turns':len(rr),'structural_checks':dict(Counter(r['check'] for r in rr)),'request_decisions':dict(Counter((r['result'].get('request_decision') or {}).get('decision','none') for r in rr)),'premise_verdicts':dict(Counter(p['verdict'] for r in rr for p in r['result'].get('premise_checks',[]))),'sql_executions_known':sum(r['result'].get('sql_executions') or 0 for r in rr),'unknown_sql_counts':sum(r['result'].get('sql_executions') is None for r in rr),'model_calls_known':sum(r['result'].get('model_calls') or 0 for r in rr),'total_seconds':round(sum(r['wall_seconds'] for r in rr),3)}
    (out/'summary.json').write_text(dump({'model':model,'note':'固定开发挑战；自动检查不是风险识别准确率；所有回答、澄清必要性及因果措辞须人工审核。baseline与risk使用相同当前工具执行链路（含配送关联工具），仅关闭新增请求风险协议；不同版本的结果不可直接混合。','results':results}),encoding='utf8')
    # Reviewer checklist: manually label prose correctness; never silently infer from structured outputs.
    import csv
    with (out/'review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['variant','id','question','expected','auto_check','answer','manual_correct_0_1','manual_note'])
        for r in records:w.writerow([r['variant'],r['case']['id'],r['case']['question'],r['case']['expect'],r['check'],r['result'].get('answer',''),'',''])
    print(out)
if __name__=='__main__':main()
