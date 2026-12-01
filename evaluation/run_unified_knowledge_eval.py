"""Paired live backend replay: same flexible subquestion, selected metric IDs fixed.
Does NOT test whether a model can select these IDs, or full-turn token savings.
Gold numeric values from existing independent CSV/SQLite/pandas compiler checks.
"""
import argparse,json,math,os,sys,time
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_query_v6 import query
from src.chatbi_sql_compiler import scope_for
from src.chatbi_risk_execution import Budget
from src.chatbi_hybrid import ranks
from src.chatbi_retrieval import ALIASES
from src.chatbi_sessions_v6 import dump
from run_agent_context_eval import token_counts

Q2=[['2018-04','2018-06']];MJ=[['2018-05','2018-06']]
TASKS=[
 ('U01','2018年第二季度，仅客户州SP，整个期间整体聚合商品销售额和客单价。',['sales_amount','average_order_value'],Q2,'period','SP'),
 ('U02','2018年第二季度，仅客户州SP，整个期间分别计算总订单量和已送达订单量，不能把总订单量限制为已送达。',['total_orders','delivered_orders'],Q2,'period','SP'),
 ('U03','2018年5月和6月，按月统计商品销售额和客单价，分别返回月度原值。',['sales_amount','average_order_value'],MJ,'month',None),
 ('U04','2018年5月和6月，按月分别统计平均履约时长和差评率，差评率按全部订单状态的有效评价统计，两个指标独立聚合后对齐月份。',['average_fulfillment_days','negative_review_rate'],MJ,'month',None),
 ('U05','2018年第二季度，仅客户州SP，整个期间分别计算平均履约时长和差评率；差评率涵盖全部订单状态的有效评价。',['average_fulfillment_days','negative_review_rate'],Q2,'period','SP'),
 ('U06','2018年5月和6月，按月分别统计总订单量和已送达订单量，保留全部状态总订单量。',['total_orders','delivered_orders'],MJ,'month',None),
]

def oracle(task,refs):
 _,_,mids,periods,grain,state=task
 return {m:next(x['values'] for x in refs if x['metric']==m and x['periods']==periods and x['grain']==grain and x['dimension'] is None and x['state']==state) for m in mids}

def compare(r,task,gold):
 _,_,mids,periods,grain,state=task;actual={m:{} for m in mids}
 try:
  cols=r['columns'];rows=r['rows'];numeric=r['numeric']
  if r['status']!='success' or r.get('truncated') or set(numeric)!=set(mids) or not set(mids)<=set(cols) or len(cols)!=len(set(cols)):return False,actual
  allowed=set(mids)|({'month'} if grain=='month' else {'period'}|({'state','customer_state'} if state else set()))
  if set(cols)-allowed:return False,actual
  if grain=='month' and 'month' not in cols:return False,actual
  if grain=='period' and len(rows)!=1:return False,actual
  for row in rows:
   if len(row)!=len(cols):return False,actual
   key=str(row[cols.index('month')]) if grain=='month' else 'ALL'
   if any(row[cols.index(c)]!=state for c in ('state','customer_state') if c in cols):return False,actual
   if 'period' in cols and str(row[cols.index('period')])!='~'.join(periods[0]):return False,actual
   for m in mids:
    val=float(row[cols.index(m)])
    if not math.isfinite(val) or key in actual[m]:return False,actual
    actual[m][key]=val
  ok=all(actual[m].keys()==gold[m].keys() and all(abs(actual[m][x]-gold[m][x])<=(0 if m in ('total_orders','delivered_orders') else .00500001) for x in gold[m]) for m in mids)
  return ok,actual
 except (ValueError,TypeError,KeyError,IndexError):return False,actual

def main():
 p=argparse.ArgumentParser();p.add_argument('--live',action='store_true');p.add_argument('--limit',type=int,default=4);p.add_argument('--variant',choices=['both','hybrid','unified'],default='both');p.add_argument('--require-dense',action='store_true');a=p.parse_args()
 if not a.live or not 1<=a.limit<=len(TASKS):p.error('需要 --live 和 1至6 的 --limit；执行真实API与只读MySQL')
 from dotenv import load_dotenv
 from openai import OpenAI
 import sqlglot,pymysql
 load_dotenv(ROOT/'.env',override=False);api=os.getenv('DEEPSEEK_API_KEY');pw=os.getenv('CHATBI_DB_PASSWORD');model=os.getenv('DEEPSEEK_MODEL','deepseek-flash');k=load_knowledge()
 if not api or not pw:p.error('本机.env缺少API Key或只读数据库密码')
 variants=['hybrid','unified'] if a.variant=='both' else [a.variant]
 if 'hybrid' in variants:
  dense_status=ranks(k['metrics']['metrics'],ALIASES,'业务知识预热')['dense_status'];print('dense warmup:',dense_status,flush=True)
  if a.require_dense and dense_status!='ready':p.error('向量索引未就绪')
 refs=json.loads((ROOT/'release/compiler_olist_results.json').read_text(encoding='utf8'))['results']
 out=ROOT/'evaluation'/'runs'/('unified_knowledge_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True);records=[]
 with OpenAI(api_key=api,base_url='https://api.deepseek.com',timeout=60,max_retries=0) as client:
  for i,task in enumerate(TASKS[:a.limit]):
   cid,q,mids,periods,grain,state=task;gold=oracle(task,refs)
   for v in variants[i%len(variants):]+variants[:i%len(variants)]:
    t=time.perf_counter();r=query(client,model,k,pw,q,(),'exact' if v=='unified' else 'hybrid',user_goal=q,fast=True,focus=(),confirmed_scope=scope_for(periods),semantic_mode='enforce',adaptive_budget=Budget(),**({'knowledge_ids':tuple(mids)} if v=='unified' else {}))
    ok,actual=compare(r,task,gold);trace=r.get('retrieval',{});events=r.get('events',[])
    rec={'id':cid,'variant':v,'question':q,'selected_knowledge_ids':mids if v=='unified' else None,'status':r['status'],'numeric_match_csv':ok,'expected':gold,'actual':actual,'tokens':token_counts(events)['all'],'injected_metric_count':len(trace['injected_metrics']) if 'injected_metrics' in trace else None,'retrieval_mode':trace.get('effective_mode',trace.get('mode')),'dense_status':trace.get('dense_status'),'sql_attempts':sum(e.get('stage')=='database' for e in events),'seconds':round(time.perf_counter()-t,4),'result':r}
    records.append(rec)
    with (out/'turns.jsonl').open('a',encoding='utf8') as f:f.write(dump(rec)+'\n')
    print(cid,v,r['status'],ok,rec['tokens']['prompt_tokens'],flush=True)
 results={}
 for v in variants:
  rs=[r for r in records if r['variant']==v];nums=[r['injected_metric_count'] for r in rs if r['injected_metric_count'] is not None];ts={key:sum(x['tokens'][key] for x in rs) if all(x['tokens'][key] is not None for x in rs) else None for key in ('calls','prompt_tokens','completion_tokens','total_tokens','prompt_cache_hit_tokens','prompt_cache_miss_tokens')}
  results[v]={'n':len(rs),'numeric_matches':sum(r['numeric_match_csv'] for r in rs),'mean_injected_metrics':sum(nums)/len(nums) if nums else None,'tokens':ts,'sql_attempts':sum(r['sql_attempts'] for r in rs),'seconds':round(sum(r['seconds'] for r in rs),3),'retrieval_modes':sorted({str(r['retrieval_mode']) for r in rs}),'dense_statuses':sorted({str(r['dense_status']) for r in rs})}
 (out/'summary.json').write_text(dump({'model':model,'note':'固定已选指标ID的后端比较，未运行主Agent决策，非端到端对照。CSV参考与本机MySQL可能不一致。数值匹配不代表自然语言结论已核验。缓存字段缺失不估算价格。','results':results}),encoding='utf8');print(out)
if __name__=='__main__':main()
