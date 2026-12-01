"""Agent regression benchmark. Gold from independent pandas aggregation of original Olist CSV."""
import argparse, getpass, json, os, sys, time
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
from src.chatbi_agent import Agent as V5
from src.chatbi_agent_v51 import Agent as V51,dumps
from src.chatbi_agent_tools import Analytics,DIMS
from src.chatbi_analytics import mysql_reader

FIELDS=('base','current','delta','relative_pct','base_n','current_n')
def near(a,b):
    if a is None or b is None: return a is None and b is None
    return abs(float(a)-float(b))<=0.00015

def same_row(a,b): return a.get('metric')==b['metric'] and all(near(a.get(k),b[k]) for k in FIELDS)
def evaluate(case,out):
    es=out.get('evidence',[]); comp=next((e['data'] for e in es if e['tool']=='compare_metrics'),{})
    observed={r['metric']:r for r in comp.get('metrics',[])}
    metrics_correct=sum(same_row(observed.get(r['metric'],{}),r) for r in case['gold_metrics'])
    issues=[r['metric'] for r in comp.get('priority_issues',[])]
    dr={(e['data']['metric'],e['data']['dimension']):e['data'] for e in es if e['tool']=='drilldown'}
    required={(x['metric'],x['dimension']) for x in case['gold_drill']}; matches=0; group_matches=0; group_n=0; bad=[]
    for g in case['gold_drill']:
        key=(g['metric'],g['dimension']); act=dr.get(key,{}); a=act.get('top_adverse',[]); b=g['top_adverse']
        arows={r['dimension_value']:r for r in act.get('all_rows',[])}; group_n+=len(g['all_rows']); group_matches+=sum(same_row(arows.get(r['dimension_value'],{}),r) for r in g['all_rows'])
        if key in dr and len(a)==len(b) and all(x['dimension_value']==y['dimension_value'] and same_row(x,y) for x,y in zip(a,b)) and act['eligible_groups']==g['eligible_groups'] and act['excluded_groups']==g['excluded_groups'] and len(arows)==len(g['all_rows']) and all(same_row(arows.get(r['dimension_value'],{}),r) for r in g['all_rows']): matches+=1
        else: bad.append('/'.join(key))
    complete=metrics_correct==7 and issues==case['priority'] and required<=set(dr) and matches==len(required) and out['status'] in ('success','fallback') and bool(out.get('report'))
    va=out.get('verification_attempts',[]); final=va[-1] if va else None
    return {'case_id':case['id'],'split':case['split'],'status':out['status'],'task_pass':complete,'metric_correct':metrics_correct,'metric_n':7,'priority_correct':issues==case['priority'],'covered':len(required&set(dr)),'required':len(required),'drill_correct':matches,'group_correct':group_matches,'group_n':group_n,'drill_bad':bad,'tool_ok':sum(r['status'] in ('success','cached') for r in out['trace']),'tool_n':len(out['trace']),'verification_status':out.get('verification_status','not_applicable'),'first_claim_n':va[0]['n'] if va else None,'first_claim_pass':va[0]['passed_n'] if va else None,'final_claim_n':final['n'] if final else None,'final_claim_pass':final['passed_n'] if final else None,'model_claims_verified':out.get('verification_status') in ('verified','verified_after_repair') if 'verification_status' in out else None,'report_manual_review':'pending','api_calls':out['api_calls'],'prompt_tokens':out['prompt_tokens'],'completion_tokens':out['completion_tokens'],'usage_responses':out['usage_responses'],'seconds':out['seconds']}

def summary(rows):
    def rate(k,n): return round(100*sum(r[k] for r in rows)/sum(r[n] for r in rows),2) if sum(r[n] for r in rows) else None
    n=len(rows); v=[r for r in rows if r['model_claims_verified'] is not None]; a=[r for r in v if r['first_claim_n'] is not None]
    return {'n':n,'task_pass_pct':round(100*sum(r['task_pass'] for r in rows)/n,2),'metric_match_pct':rate('metric_correct','metric_n'),'priority_match_pct':round(100*sum(r['priority_correct'] for r in rows)/n,2),'coverage_pct':rate('covered','required'),'drill_match_pct':rate('drill_correct','required'),'group_match_pct':rate('group_correct','group_n'),'tool_success_pct':rate('tool_ok','tool_n'),'model_claim_verification_pct':round(100*sum(r['model_claims_verified'] for r in v)/len(v),2) if v else None,'first_claim_match_pct':rate_for_claims(a),'fallback_n':sum(r['status']=='fallback' for r in rows),'partial_verified_n':sum(r['verification_status']=='partially_verified' for r in rows),'deterministic_only_n':sum(r['verification_status']=='deterministic_fallback' for r in rows),'mean_seconds':round(sum(r['seconds'] for r in rows)/n,3),'mean_tokens':round(sum(r['prompt_tokens']+r['completion_tokens'] for r in rows)/n,2),'api_calls':sum(r['api_calls'] for r in rows),'usage_responses':sum(r['usage_responses'] for r in rows),'note':'task_pass含回退；严格整组通过率不含部分通过，fallback_n含部分恢复。V5自由文本及V5.1建议需人工复核。'}
def rate_for_claims(rows):
    n=sum(r['first_claim_n'] for r in rows); return round(100*sum(r['first_claim_pass'] for r in rows)/n,2) if n else None

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--split',choices=['dev','holdout','all'],default='dev'); ap.add_argument('--variants',nargs='+',choices=['v5','v51'],default=['v51']); ap.add_argument('--limit',type=int); ap.add_argument('--gold-only',action='store_true'); args=ap.parse_args()
    load_dotenv(ROOT/'.env',override=False); cases=json.loads((ROOT/'evaluation/agent_cases_v51.json').read_text(encoding='utf8')); cases=[c for c in cases if args.split=='all' or c['split']==args.split]; cases=cases[:args.limit] if args.limit else cases
    password=os.getenv('CHATBI_DB_PASSWORD') or getpass.getpass('chatbi_reader 密码: '); model=os.getenv('DEEPSEEK_MODEL','deepseek-flash'); key=None if args.gold_only else os.getenv('DEEPSEEK_API_KEY') or getpass.getpass('DeepSeek API Key: ')
    path=ROOT/'evaluation'/'agent_runs'/datetime.now().strftime('%Y%m%d_%H%M%S_%f'); path.mkdir(parents=True); (path/'config.json').write_text(json.dumps({'split':args.split,'cases':[c['id'] for c in cases],'variants':args.variants,'model':model,'gold_only':args.gold_only},ensure_ascii=False,indent=2),encoding='utf8')
    from openai import OpenAI
    def fake_local(engine):
        e=[{'id':'E01','tool':'compare_metrics','data':engine.compare()}]; i=1
        for m in e[0]['data']['priority_issues']:
            for d in DIMS:
                i+=1;e.append({'id':f'E{i:02d}','tool':'drilldown','data':engine.drill(m['metric'],d)})
        return {'status':'success','report':'local gold check only','evidence':e,'trace':[],'api_calls':0,'prompt_tokens':0,'completion_tokens':0,'usage_responses':0,'seconds':0}
    summaries=[]
    for variant in (['gold'] if args.gold_only else args.variants):
        rows=[]
        for c in cases:
            start=time.monotonic()
            try:
                with mysql_reader(password) as read:
                    engine=Analytics(read,*[x for p in c['periods'] for x in p])
                    if args.gold_only: out=fake_local(engine); out['seconds']=time.monotonic()-start
                    else:
                        with OpenAI(api_key=key,base_url='https://api.deepseek.com',timeout=75,max_retries=0) as client: out=(V5 if variant=='v5' else V51)(engine,client,model).run(c['question'])
            except Exception as e: out={'status':'error','error':type(e).__name__,'report':'','evidence':[],'trace':[],'api_calls':0,'prompt_tokens':0,'completion_tokens':0,'usage_responses':0,'seconds':time.monotonic()-start}
            row=evaluate(c,out); row['variant']=variant; rows.append(row)
            with (path/'results.jsonl').open('a',encoding='utf8') as f: f.write(dumps({'score':row,'result':out})+'\n')
            print(variant,c['id'],'PASS' if row['task_pass'] else 'FAIL',row['verification_status'],flush=True)
        summaries.append({'variant':variant,**summary(rows)})
    (path/'summary.json').write_text(json.dumps(summaries,ensure_ascii=False,indent=2),encoding='utf8'); print(path); print(json.dumps(summaries,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
