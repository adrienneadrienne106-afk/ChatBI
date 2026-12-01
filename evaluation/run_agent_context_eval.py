"""Three real API + MySQL arms; same backend, same questions, separate history.
Gold values never enter model messages. Data evidence checks do not certify prose.
"""
import argparse,json,os,sys,time,math,statistics
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_main_agent import MainAgent
from src.chatbi_agent_context import MODES
from src.chatbi_hybrid import ranks
from src.chatbi_retrieval import ALIASES
from src.chatbi_sessions_v6 import dump
P=['2018-04','2018-06']
# Frozen task wording, not an external blind sample. Explicit period avoids confounding ambiguity.
TASKS=[
 ('C01','2018年第二季度客单价是多少？',['average_order_value']),
 ('C02','2018年第二季度，真正买到货的不同消费者有多少人？',['purchasing_users']),
 ('C03','2018年第二季度，全部状态的单子一共下了几笔？',['total_orders']),
 ('C04','2018年第二季度复购率是多少？',['repeat_rate']),
 ('C05','2018年第二季度的差评率和配送超时率分别是多少？',['negative_review_rate','late_delivery_rate']),
 ('C06','2018年第二季度顾客给出的有效星级平均是多少分？',['average_review_score']),
 ('C07','2018年第二季度有多少单最终到了买家手中？',['delivered_orders']),
 ('C08','2018年第二季度，不计运费的货物收入总额是多少？',['sales_amount']),
 ('C09','2018年第二季度平均从下单到实际收货经过几天？',['average_fulfillment_days']),
 ('C10','2018年第二季度的商品销售额和客单价分别是多少？',['sales_amount','average_order_value']),
 ('C11','2018年第二季度，至少两次成功购买的消费者占购买消费者多少比例？',['repeat_rate']),
 ('C12','2018年第二季度，有效评价中一星与二星合计占比多少？',['negative_review_rate']),
]
DIALOGUE=[('D01','2018年第二季度平均履约时长是多少？',['average_fulfillment_days'],P),('D02','2017年同期呢？',['average_fulfillment_days'],['2017-04','2017-06']),('D03','把刚才的结果画个图',['average_fulfillment_days'],['2017-04','2017-06'])]

def oracle_values():
 x=json.loads((ROOT/'release/compiler_olist_results.json').read_text(encoding='utf8'))['results'];gold={}
 for r in x:
  if r['grain']=='period' and r['dimension'] is None and r['state'] is None and r['values'] and len(r['periods'])==1:
   gold[(r['metric'],tuple(r['periods'][0]))]=r['values']['ALL']
 a=json.loads((ROOT/'evaluation/agent_cases_v51.json').read_text(encoding='utf8'))
 r=next(r for r in a if r['id']=='A01')
 for m in r['gold_metrics']:
  if m['metric'] in ('purchasing_users','repeat_rate','average_review_score') and m['dimension_value']=='all':gold[(m['metric'],tuple(P))]=m['current']
 return gold

def token_counts(events):
 model=[e for e in events if e.get('kind')=='model'];out={}
 for label,es in [('all',model),('main',[e for e in model if e.get('stage')=='main_agent']),('backend',[e for e in model if e.get('stage')!='main_agent'])]:
  out[label]={k:sum(e['tokens'][k] for e in es) if all(isinstance(e.get('tokens',{}).get(k),int) for e in es) else None for k in ('prompt_tokens','completion_tokens','total_tokens','prompt_cache_hit_tokens','prompt_cache_miss_tokens')}
  out[label]['calls']=len(es)
 return out

def evaluate(r,metrics,period,expected,reuse=False):
    gold=set(metrics);selected=set();actual={};unexpected=[]
    for t in r.get('trace',[]):
        if t.get('tool')=='query_metric' and isinstance(t.get('args'),dict) and isinstance(t['args'].get('metric'),str):selected.add(t['args']['metric'])
        elif t.get('tool')=='query_metrics' and isinstance(t.get('args'),dict) and isinstance(t['args'].get('metrics'),list):selected.update(m for m in t['args']['metrics'] if isinstance(m,str))
    for e in (r.get('views',[]) if reuse else r.get('evidence',[])):
        cols=e.get('columns',[]);rows=e.get('rows',[]);numeric=e.get('numeric',[])
        # Require exact overall period, no unexpected group/filter or extra numeric measure.
        if e.get('periods')!=[period] or e.get('customer_state') or e.get('dimension') or e.get('truncated') or len(rows)!=1 or set(cols)-set(numeric)-{'period'} or e.get('grain') not in ('period',None):
            unexpected.append(e.get('id'));continue
        for mid in numeric:
            if mid not in gold:unexpected.append(mid);continue
            try:
                v=float(rows[0][cols.index(mid)])
                if mid in actual and actual[mid]!=v:unexpected.append(mid)
                actual[mid]=v
            except (ValueError,TypeError,IndexError):unexpected.append(mid)
    numeric_match=not unexpected and set(actual)==gold and all(math.isfinite(actual[m]) and abs(actual[m]-expected[m])<=0.00500001 for m in gold)
    reuse_ok=not reuse or (r.get('sql_executions')==0 and any(v.get('chart') for v in r.get('views',[])))
    return {'standard_tool_metric_exact':selected==gold if not reuse else None,'selected_standard_metrics':sorted(selected),'numeric_evidence_match':numeric_match,'reuse_ok':reuse_ok,'actual':actual,'unexpected_evidence':unexpected,'manual_review_required':True,'candidate_all_gold':gold<=set(r.get('context_retrieval',{}).get('candidate_ids',[])),'candidate_after_search_all_gold':gold<=(set(r.get('context_retrieval',{}).get('candidate_ids',[]))|{m for s in r.get('context_retrieval',{}).get('searches',[]) for m in s.get('ids',[])})}

def main():
 p=argparse.ArgumentParser();p.add_argument('--live',action='store_true');p.add_argument('--variant',choices=[*MODES,'all'],default='all');p.add_argument('--limit',type=int,default=6);p.add_argument('--require-dense',action='store_true');p.add_argument('--include-dialogue',action='store_true');p.add_argument('--backend-mode',choices=['unified','hybrid'],default='unified');a=p.parse_args()
 if not a.live or not 1<=a.limit<=len(TASKS):p.error('需要 --live 和 1至12 的 --limit；真实API与只读SQL')
 from dotenv import load_dotenv
 from openai import OpenAI
 import sqlglot,pymysql
 load_dotenv(ROOT/'.env',override=False);api=os.getenv('DEEPSEEK_API_KEY');pw=os.getenv('CHATBI_DB_PASSWORD');model=os.getenv('DEEPSEEK_MODEL','deepseek-flash');k=load_knowledge()
 if not api or not pw:p.error('本机.env缺少 API Key 或只读数据库密码')
 variants=list(MODES) if a.variant=='all' else [a.variant]
 if any(v!='full' for v in variants):
  status=ranks(k['metrics']['metrics'],ALIASES,'业务指标检索预热')['dense_status'];print('dense warmup:',status,flush=True)
  if a.require_dense and status!='ready':p.error('向量索引未就绪，先构建索引')
 gold=oracle_values();out=ROOT/'evaluation'/'runs'/('agent_context_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True);records=[]
 groups=[[(i,q,m,P)] for i,q,m in TASKS[:a.limit]]+([DIALOGUE] if a.include_dialogue else [])
 with OpenAI(api_key=api,base_url='https://api.deepseek.com',timeout=60,max_retries=0) as client:
  # Rotate order between groups to avoid always granting the same arm cache advantage.
  for gi,group in enumerate(groups):
   order=variants[gi%len(variants):]+variants[:gi%len(variants)]
   for v in order:
    history=[]
    for cid,q,metrics,period in group:
     expected={m:gold[(m,tuple(period))] for m in metrics};start=time.perf_counter()
     try:r=MainAgent(client,model,k,pw,context_mode=v,retrieval_mode=a.backend_mode,exact_focus=True).run(q,history)
     except Exception as exc:r={'status':'error','question':q,'error_type':type(exc).__name__}
     history.append(r);checks=evaluate(r,metrics,period,expected,cid=='D03');ctx=r.get('context_retrieval',{});ts=token_counts(r.get('events',[])) if 'events' in r else None
     rec={'id':cid,'variant':v,'question':q,'expected_metrics':metrics,'expected_period':period,'expected':expected,'status':r.get('status'),'checks':checks,'tokens':ts,'candidate_count':ctx.get('candidate_count'),'dense_status':ctx.get('dense_status'),'search_calls':len(ctx.get('searches',[])),'sql_attempts':r.get('sql_executions'),'seconds':round(time.perf_counter()-start,4),'result':r};records.append(rec)
     with (out/'turns.jsonl').open('a',encoding='utf8') as f:f.write(dump(rec)+'\n')
     print(cid,v,r.get('status'),checks['numeric_evidence_match'],ts['all']['prompt_tokens'] if ts else None,flush=True)
 summary={}
 for v in variants:
  rs=[r for r in records if r['variant']==v];metric_rs=[r for r in rs if r['checks']['standard_tool_metric_exact'] is not None]
  sums={label:{key:sum(x['tokens'][label][key] for x in rs) if all(x['tokens'] is not None and x['tokens'][label][key] is not None for x in rs) else None for key in ('calls','prompt_tokens','completion_tokens','total_tokens','prompt_cache_hit_tokens','prompt_cache_miss_tokens')} for label in ('all','main','backend')}
  summary[v]={'n':len(rs),'numeric_evidence_matches':sum(x['checks']['numeric_evidence_match'] and x['checks']['reuse_ok'] for x in rs),'standard_tool_metric_exact_n':sum(x['checks']['standard_tool_metric_exact'] for x in metric_rs),'standard_tool_metric_n':len(metric_rs),'success_status_n':sum(x['status']=='success' for x in rs),'candidate_initial_all_gold_n':sum(x['checks']['candidate_all_gold'] for x in rs),'candidate_after_search_all_gold_n':sum(x['checks']['candidate_after_search_all_gold'] for x in rs),'mean_candidate_count':statistics.mean(x['candidate_count'] for x in rs if x['candidate_count'] is not None) if any(x['candidate_count'] is not None for x in rs) else None,'search_calls':sum(x['search_calls'] for x in rs),'sql_attempts_known':sum(x['sql_attempts'] or 0 for x in rs),'sql_attempts_unknown_n':sum(x['sql_attempts'] is None for x in rs),'tokens':sums,'seconds':round(sum(x['seconds'] for x in rs),3),'dense_statuses':sorted({str(x['dense_status']) for x in rs})}
 result={'model':model,'backend_mode':a.backend_mode,'note':'相同后端、同一人工题集、不同初始目录与补充工具；full不是旧版本逐字复现。数值证据与CSV参考（非外部盲测）匹配不代表最终文字正确；需要人工检查。Token为API逻辑用量，缓存字段缺失记null，不直接推算费用。','results':summary};(out/'summary.json').write_text(dump(result),encoding='utf8');print(out)
if __name__=='__main__':main()
