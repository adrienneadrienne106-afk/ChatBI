"""Real API + read-only MySQL evaluation. Explicit opt-in, no credentials in logs.
Run --live --variant both --limit-groups 1 to start. Human review is necessary.
"""
import argparse,json,os,sys,time
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_main_agent import MainAgent
from src.chatbi_cli import load_knowledge
from src.chatbi_sessions_v6 import dump
GROUPS=[
 [('你好','no_sql'),('你是谁','no_sql'),('什么是平均履约时长','no_sql'),('2018年第二季度配送时长','new_data'),('在当年排第几','rank'),('把刚才的数据画成图','reuse'),('刚才查的是什么指标','no_sql')],
 [('2018年第二季度配送时长','new_data'),('跟2017相比呢','clarify'),('同期','compare'),('2019年呢','no_sql'),('2017年全年呢','new_data')],
 [('详细画图分析2018年5月和6月的平均履约时长及差评率的变化','new_data'),('进一步分析配送时长与差评率之间的关系','new_data'),('2018年第二季度利润增长了多少','no_sql')],
 [('2018年第一季度商品销售额','new_data'),('按品类分组，列出前三','new_data'),('这些数据能证明因果关系吗','no_sql'),('谢谢','no_sql')],
]
def baseline(client,model,k,pw,q,history):
    from src.chatbi_dialogue_v6 import plan_turn,finalize
    from src.chatbi_agent_v6 import Agent
    from src.chatbi_analytics import mysql_reader
    from src.chatbi_service_v3 import ask
    from src.chatbi_query_v6 import check_population,metric_contracts
    p=plan_turn(client,model,q,history,k);s=p['spec'];r=p['result']
    if r is None:
        eq=q
        if p['proposal'] and s.state=='delegated':eq+='\n暂定语义：'+p['proposal']['standalone']
        if p['route'] in ('agent','light'):
            with ExitStack() as resources:
                reader=None
                def read(sql,params):
                    nonlocal reader
                    if reader is None:reader=resources.enter_context(mysql_reader(pw))
                    return reader(sql,params)
                r=Agent(client,model,k,pw,read,insight_mode=True,depth='balanced',max_rounds=8,max_calls=12,deadline=150).run(eq,history,'retrieval',light=p['route']=='light',query_spec=s,context_override=p['context'])
        else:
            r=ask(client,model,k,pw,eq,True,False,history=history,population_check=check_population,contracts_fn=metric_contracts,confirmed_scope=s.time_scope,context_override=p['context'],period_intent=s.period_intent(),query_spec=s);r['kind']='query'
    r=finalize(r,p);r['question']=q;return r

def count_sql(r):
    return r.get('sql_executions',r.get('counters',{}).get('sql_executions'))
def check(r,expect):
    n=count_sql(r)
    if expect in ('no_sql','clarify','reuse'):
        if n!=0:return 'fail_sql_count'
        if expect=='reuse' and not any(x.get('chart') for x in r.get('views',[])) and not (r.get('kind')=='memory' and r.get('reused_tables')):return 'fail_missing_reuse'
        return 'manual_review_answer'
    if expect=='rank' and not (r.get('ranks') or r.get('period_rank')):return 'fail_missing_rank'
    if expect=='compare' and not (any(e.get('comparison') for e in r.get('evidence',[])) or r.get('period_comparison')):return 'fail_missing_comparison'
    if r.get('status') not in ('success','partial'):return 'fail_status'
    return 'manual_review_data_and_semantics'

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--live',action='store_true');ap.add_argument('--variant',choices=['lab','lab_legacy','compiler_ab','baseline','both'],default='lab');ap.add_argument('--limit-groups',type=int,default=1);a=ap.parse_args()
    if not a.live or not 1<=a.limit_groups<=len(GROUPS):ap.error('需要显式 --live，且 --limit-groups 为1至4；会消耗API额度并执行只读SQL')
    from dotenv import load_dotenv
    from openai import OpenAI
    load_dotenv(ROOT/'.env',override=False)
    api=os.getenv('DEEPSEEK_API_KEY');pw=os.getenv('CHATBI_DB_PASSWORD');model=os.getenv('DEEPSEEK_MODEL','deepseek-flash')
    if not api or not pw:ap.error('请在本机 .env 或环境变量设置 API Key 和只读数据库密码（不要上传）')
    k=load_knowledge();out=ROOT/'evaluation'/'runs'/('main_agent_lab_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True)
    results=[]
    with OpenAI(api_key=api,base_url='https://api.deepseek.com',timeout=60,max_retries=0) as client:
        for variant in (['baseline','lab'] if a.variant=='both' else ['lab_legacy','lab'] if a.variant=='compiler_ab' else [a.variant]):
            for i,group in enumerate(GROUPS[:a.limit_groups]):
                history=[]
                for j,(q,expect) in enumerate(group):
                    t=time.perf_counter()
                    try:r=MainAgent(client,model,k,pw,enable_compiler=variant=='lab').run(q,history) if variant in ('lab','lab_legacy') else baseline(client,model,k,pw,q,history)
                    except Exception as e:r={'question':q,'status':'error','error_type':type(e).__name__}
                    history.append(r);rec={'variant':variant,'group':i+1,'turn':j+1,'question':q,'expectation':expect,'automatic_check':check(r,expect),'seconds':round(time.perf_counter()-t,3),'sql_executions':count_sql(r),'result':r};results.append(rec)
                    with (out/'turns.jsonl').open('a',encoding='utf8') as f:f.write(dump(rec)+'\n')
                    print(variant,i+1,j+1,rec['automatic_check'],q,flush=True)
    from collections import Counter
    summary={v:{'turns':len([r for r in results if r['variant']==v]),'checks':dict(Counter(r['automatic_check'] for r in results if r['variant']==v)),'sql_execution_attempts_known':sum(r['sql_executions'] or 0 for r in results if r['variant']==v),'unknown_sql_counts':sum(r['sql_executions'] is None for r in results if r['variant']==v),'wall_seconds':round(sum(r['seconds'] for r in results if r['variant']==v),3)} for v in set(r['variant'] for r in results)}
    (out/'summary.json').write_text(dump({'model':model,'note':'自动检查仅为部分结构/调用检查，非真实准确率。需人工核验回答、指代、数据和SQL口径。','results':summary}),encoding='utf8');print(out)
if __name__=='__main__':main()
