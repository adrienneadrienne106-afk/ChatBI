"""Paired backend evaluation: identical metric tool requests, compiler vs NL2SQL.
Requires real MySQL, SQLGlot; NL2SQL also requires DeepSeek key. No main-agent
call in either arm, so this isolates the SQL backend. No destructive writes.
"""
import argparse, json, math, os, sys, time
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_main_agent import make_spec
from src.chatbi_sql_compiler import compile_plans,execute_plan,scope_for,RULES
from src.chatbi_query_v6 import query
from src.chatbi_sessions_v6 import dump

def main():
    p=argparse.ArgumentParser();p.add_argument('--live',action='store_true');p.add_argument('--variant',choices=['compiler','nl2sql','both'],default='compiler');p.add_argument('--limit',type=int,default=10);p.add_argument('--extended',action='store_true',help='编译器专用：22个指标的整体、月度及SP州共66例');a=p.parse_args()
    if not a.live or a.limit<1:p.error('需要显式 --live 和正数 --limit；执行只读MySQL，NL2SQL分支会消耗API。')
    if a.extended and a.variant!='compiler':p.error('--extended 仅支持 compiler；不把带州筛选的查询误作同口径NL2SQL对照')
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False)
    pw=os.getenv('CHATBI_DB_PASSWORD');api=os.getenv('DEEPSEEK_API_KEY');model=os.getenv('DEEPSEEK_MODEL','deepseek-flash');k=load_knowledge()
    if not pw:p.error('请在本机配置 CHATBI_DB_PASSWORD')
    if a.variant!='compiler' and not api:p.error('NL2SQL分支需要 DEEPSEEK_API_KEY')
    import sqlglot, pymysql  # fail early; never bypass safety
    ref=json.loads((ROOT/'release'/'compiler2_olist_results.json').read_text(encoding='utf8'))['results']
    def pick(mid,periods,grain,state=None):return next(x for x in ref if x['metric']==mid and x['periods']==periods and x['grain']==grain and x['dimension'] is None and x['state']==state)
    cases=[pick(mid,[['2018-04','2018-06']],'period') for mid in RULES]+[pick('average_fulfillment_days',[['2018-05','2018-06']],'month'),pick('negative_review_rate',[['2018-05','2018-06']],'month'),pick('average_fulfillment_days',[['2018-01','2018-12']],'quarter'),pick('sales_amount',[['2018-01','2018-03']],'period'),pick('average_fulfillment_days',[['2017-04','2017-06']],'period')]
    if a.extended:cases=[pick(mid,[['2018-04','2018-06']],'period') for mid in RULES]+[pick(mid,[['2018-05','2018-06']],'month') for mid in RULES]+[pick(mid,[['2018-04','2018-06']],'period','SP') for mid in RULES]
    cases=cases[:a.limit];variants=['nl2sql','compiler'] if a.variant=='both' else [a.variant]
    client=None
    if 'nl2sql' in variants:
        from openai import OpenAI
        client=OpenAI(api_key=api,base_url='https://api.deepseek.com',timeout=60,max_retries=0)
    out=ROOT/'evaluation'/'runs'/('compiler_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True);records=[]
    try:
        for j,c in enumerate(cases,1):
            mid=c['metric'];grain=c['grain'];s=scope_for(c['periods']);q=f'查询 {mid}，按下单时间 {dump(c["periods"])} 指定期间，统计粒度 {grain}。';spec=make_spec(mid,s,grain,q)
            for v in variants:
                t=time.perf_counter()
                try:
                    r=execute_plan(compile_plans(mid,c['periods'],grain,k,customer_state=c['state'])[0],k,pw,spec) if v=='compiler' else query(client,model,k,pw,q,(),'retrieval',user_goal=q,fast=True,focus=(mid,),confirmed_scope=s,query_spec=spec)
                except Exception as exc:r={'status':'error','error_type':type(exc).__name__}
                vals={};correct=False;display_match=False
                if r.get('status')=='success':
                    try:
                        cols=r['columns'];rs=r['rows'];keys=['period','month','quarter','year'];key=next((x for x in keys if x in cols),None)
                        vals={('ALL' if grain=='period' else str(row[cols.index(key)]).replace('-Q','Q')):float(row[cols.index(mid)]) for row in rs}
                        expected=c['values'];correct=vals.keys()==expected.keys() and all(math.isclose(vals[x],expected[x],rel_tol=1e-10,abs_tol=1e-7) for x in expected)
                        display_match=vals.keys()==expected.keys() and all(abs(vals[x]-expected[x])<=0.00500001 for x in expected)
                    except (TypeError,ValueError,KeyError):pass
                events=r.get('events',[]);rec={'case':j,'variant':v,'metric':mid,'periods':c['periods'],'grain':grain,'customer_state':c['state'],'status':r.get('status'),'strict_match_csv':correct,'two_decimal_match_csv':display_match,'seconds':round(time.perf_counter()-t,4),'model_calls':sum(e.get('kind')=='model' for e in events),'sql_attempts':sum(e.get('stage')=='database' for e in events),'total_tokens':sum(e.get('tokens',{}).get('total_tokens',0) or 0 for e in events if e.get('kind')=='model'),'expected_csv':c['values'],'actual':vals,'result':r};records.append(rec)
                with (out/'turns.jsonl').open('a',encoding='utf8') as f:f.write(dump(rec)+'\n')
                print(j,v,mid,rec['status'],correct,display_match,flush=True)
    finally:
        if client:client.close()
    summary={v:{'n':len(rs),'strict_matches':sum(x['strict_match_csv'] for x in rs),'two_decimal_matches':sum(x['two_decimal_match_csv'] for x in rs),'model_calls':sum(x['model_calls'] for x in rs),'sql_attempts':sum(x['sql_attempts'] for x in rs),'total_tokens':sum(x['total_tokens'] for x in rs),'total_seconds':round(sum(x['seconds'] for x in rs),3)} for v in variants for rs in [[r for r in records if r['variant']==v]]}
    (out/'summary.json').write_text(dump({'model':model,'note':'同一工具请求的后端比较；CSV快照与MySQL如不一致需核对导入，不直接归咎模型；非独立盲测；不衡量主Agent意图/叙述准确率。','results':summary}),encoding='utf8');print(out)
if __name__=='__main__':main()
