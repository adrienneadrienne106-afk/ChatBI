"""Paired 2x3 primary-SQL/context experiment; pilot first. Sequential, resumable.
Gold never passed to the agent. Manual assessment is separate from auto evidence match.
"""
import argparse,json,os,sys,time,hashlib,random,uuid
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'evaluation'))
from benchmark.metrics import score_turn,resources
from src.chatbi_cli import load_knowledge
from src.chatbi_main_agent import MainAgent,REVISION
from src.chatbi_sessions_v6 import dump
from src.chatbi_hybrid import ranks
from src.chatbi_retrieval import ALIASES
METHODS={f'M{i+1}':{'sql_primary':'llm' if i<3 else 'compiler','context_mode':('full','top5','adaptive')[i%3]} for i in range(6)}

CONCLUSION_METHODS={m:{**METHODS['M5'],'conclusion_mode':c,'answer_contract_mode':a,'fact_report_mode':'off'} for m,c,a in [('C1','off','off'),('C2','enforce','off'),('C3','enforce','enforce')]}

REPORT_METHODS={**CONCLUSION_METHODS,'C4':{**CONCLUSION_METHODS['C3'],'fact_report_mode':'enforce'}}

def method_config(experiment,methods,conclusion,contract,fact_report=None):
 pool=METHODS if experiment=='architecture' else REPORT_METHODS if experiment=='report' else CONCLUSION_METHODS
 methods=(['C1','C3','C4'] if experiment=='report' else list(pool)) if methods is None else methods
 if not methods or len(set(methods))!=len(methods) or any(m not in pool for m in methods):raise ValueError('实验组不匹配或重复：'+str(methods))
 if experiment in ('conclusion','report'):
  if conclusion is not None or contract is not None or fact_report is not None:raise ValueError('C1/C2/C3/C4已固定核验开关，不可另指定mode')
  return {m:dict(pool[m]) for m in methods}
 conclusion=conclusion or 'enforce';contract=(contract or 'enforce') if conclusion=='enforce' else 'off'
 fact_report=(fact_report or 'enforce') if conclusion=='enforce' else 'off'
 return {m:{**pool[m],'conclusion_mode':conclusion,'answer_contract_mode':contract,'fact_report_mode':fact_report} for m in methods}

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def schedule(tasks,methods,repeats,seed):
 rng=random.Random(seed);blocks=[]
 for r in range(1,repeats+1):
  # Each task/repeat is a paired block. Counterbalance starting arm across blocks.
  order=list(tasks);rng.shuffle(order);base=list(methods);rng.shuffle(base)
  for i,t in enumerate(order):
   arm_order=base[i%len(base):]+base[:i%len(base)]
   blocks.extend((t,r,m) for m in arm_order)
 return blocks

def execute_task(agent,t,repeat,method):
 history=[];turns=[]
 for idx,turn in enumerate(t['turns'],1):
  start=time.perf_counter()
  try:r=agent.run(turn['question'],history)
  except Exception as exc:r={'question':turn['question'],'status':'error','error_type':type(exc).__name__,'answer':'任务执行异常；日志可能不完整。'}
  seconds=time.perf_counter()-start;history.append(r)
  turns.append({'turn':idx,'spec':turn,'result':r,'seconds':round(seconds,6),'checks':score_turn(turn,r)})
 vals=[v['checks']['numeric_match'] for v in turns if v['checks']['numeric_match'] is not None]
 signals=[v['checks']['risk_tool_signal'] for v in turns if v['checks']['risk_tool_signal'] is not None]
 return {'review_id':uuid.uuid4().hex[:16],'task_id':t['id'],'kind':t['kind'],'repeat':repeat,'method':method,'turns':turns,'numeric_success':all(vals) if vals else None,'risk_signal_success':all(signals) if signals else None,'resources':resources(turns)}

class FixedClient:
 def __init__(self,client,temperature):
  self.chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw:client.chat.completions.create(**{**kw,'temperature':temperature})))

def main():
 p=argparse.ArgumentParser();p.add_argument('--live',action='store_true');p.add_argument('--split',choices=['pilot','candidate','analysis'],default='pilot');p.add_argument('--methods',nargs='+',choices=list(METHODS)+list(REPORT_METHODS),default=None);p.add_argument('--repeats',type=int,default=1);p.add_argument('--limit',type=int);p.add_argument('--seed',type=int,default=20261128);p.add_argument('--temperature',type=float,default=0.2);p.add_argument('--require-dense',action='store_true',help='default; retained for clarity');p.add_argument('--allow-bm25',action='store_true',help='pilot only; record downgrade');p.add_argument('--confirm-reviewed',action='store_true');p.add_argument('--resume',type=Path);p.add_argument('--conclusion-mode',choices=['off','enforce']);p.add_argument('--answer-contract-mode',choices=['off','enforce']);p.add_argument('--fact-report-mode',choices=['off','enforce']);p.add_argument('--experiment',choices=['architecture','conclusion','report'],default='architecture');p.add_argument('--dry-run',action='store_true',help='仅查看实验计划，不读取API或数据库凭据');a=p.parse_args()
 try:configs=method_config(a.experiment,a.methods,a.conclusion_mode,a.answer_contract_mode,a.fact_report_mode)
 except ValueError as exc:p.error(str(exc))
 a.methods=list(configs)
 if not a.live and not a.dry_run:p.error('真实实验必须显式传 --live；本脚本会消耗API Token。')
 if not 1<=a.repeats<=10 or not 0<=a.temperature<=2 or len(set(a.methods))!=len(a.methods):p.error('参数无效')
 if a.allow_bm25 and a.split!='pilot':p.error('仅pilot允许BM25降级')
 if a.split=='candidate' and not a.dry_run and (not a.confirm_reviewed or a.allow_bm25):p.error('正式候选题集必须先独立审核并冻结；--confirm-reviewed。不能使用BM25降级。')
 casepath=ROOT/'evaluation/benchmark'/f'{a.split}_cases.json';tasks=json.loads(casepath.read_text(encoding='utf8'))
 if a.limit is not None:
  if not 1<=a.limit<=len(tasks):p.error('limit 超出范围')
  tasks=tasks[:a.limit]
 if a.dry_run:
  blocks=schedule(tasks,a.methods,a.repeats,a.seed);print(json.dumps({'experiment':a.experiment,'split':a.split,'methods':configs,'task_count':len(tasks),'planned_task_runs':len(blocks),'planned_turns':sum(len(t['turns']) for t,_,_ in blocks),'repeats':a.repeats,'first_block':[(t['id'],r,m) for t,r,m in blocks[:len(configs)]]},ensure_ascii=False,indent=2));return
 from dotenv import load_dotenv
 from openai import OpenAI
 import sqlglot,pymysql
 load_dotenv(ROOT/'.env',override=False);api=os.getenv('DEEPSEEK_API_KEY');pw=os.getenv('CHATBI_DB_PASSWORD');model=os.getenv('DEEPSEEK_MODEL','deepseek-flash')
 if not api or not pw:p.error('缺少本机API Key或只读数据库密码')
 k=load_knowledge();raw_manifest=json.loads((ROOT/'evaluation/benchmark/oracle_manifest.json').read_text(encoding='utf8'))
 audit=json.loads((ROOT/'evaluation/benchmark/oracle_audit.json').read_text(encoding='utf8'))
 if not audit.get('all_match') or audit.get('case_hashes',{}).get(a.split)!=sha(casepath):p.error('题库已变化或独立参考SQL未通过；先执行 evaluation/benchmark/audit_oracle.py')
 for filename,h in raw_manifest['source_sha256'].items():
  f=ROOT/'data/raw'/filename
  if not f.exists() or sha(f)!=h:p.error('CSV参考快照不一致：'+filename+'；不要使用旧gold')
 # Record preflight snapshot hashes and actual local software. MySQL contents need independent verification.
 hashes={str(f.relative_to(ROOT)):sha(f) for f in sorted((ROOT/'src').glob('*.py'))+sorted((ROOT/'knowledge').glob('*.json'))+sorted((ROOT/'evaluation/benchmark').glob('*.py'))+[Path(__file__)]}
 needs_dense=any(c['context_mode']!='full' for c in configs.values());dense='not_run'
 if needs_dense:
  dense=ranks(k['metrics']['metrics'],ALIASES,'业务指标检索预热')['dense_status'];print('dense warmup:',dense,flush=True)
  if dense!='ready' and not a.allow_bm25:p.error('向量索引未就绪；不允许把BM25降级记为混合RAG')
 manifest={'split':a.split,'cases_sha256':sha(casepath),'oracle_manifest':raw_manifest,'oracle_audit':audit,'source_hashes':hashes,'task_ids':[t['id'] for t in tasks],'experiment':a.experiment,'methods':configs,'repeats':a.repeats,'seed':a.seed,'temperature':a.temperature,'model':model,'revision':REVISION,'dense_preflight':dense,'require_dense':not a.allow_bm25,'sqlglot':sqlglot.__version__,'pymysql':pymysql.__version__,'python':sys.version,'semantic_mode':'enforce','adaptive_validation':True,'backend_mode':'unified','request_risk':True,'fact_bank':True,'conclusion_mode':'per_method','answer_contract_mode':'per_method','fact_report_mode':'per_method','note':'LLM-primary uses same tool contracts and validation, including compiler-based reference checks and shared delivery operator; not pure no-code LLM. Candidate author-designed, not externally blind. Cache not controllable; paired counterbalanced order; DB snapshot equality not established by CSV hashes.'}
 out=a.resume.resolve() if a.resume else ROOT/'evaluation/runs'/('benchmark_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
 if a.resume:
  prior=json.loads((out/'manifest.json').read_text(encoding='utf8'))
  if prior!=manifest:p.error('恢复参数/源码/题库/环境不一致；请使用原参数或新建实验')
 else:
  out.mkdir(parents=True,exist_ok=False);(out/'manifest.json').write_text(dump(manifest),encoding='utf8')
  (out/'frozen_cases.json').write_text(dump(tasks),encoding='utf8')
 raw=out/'raw_results.jsonl';done={}
 if raw.exists():
  for line in raw.read_text(encoding='utf8').splitlines():
   r=json.loads(line);key=(r['task_id'],r['repeat'],r['method']);
   if key in done:p.error('重复运行记录，需先审计')
   done[key]=r
 blocks=schedule(tasks,a.methods,a.repeats,a.seed)
 if set(done)-{(t['id'],rep,m) for t,rep,m in blocks}:p.error('日志包含计划外记录')
 if not a.allow_bm25 and any(r.get('dense_downgraded') for r in done.values()):p.error('已有运行时检索降级记录，不能恢复为正式混合RAG实验')
 print(f'planned {len(blocks)} tasks / {sum(len(t["turns"]) for t,_,_ in blocks)} turns; already {len(done)}; {out}',flush=True)
 with OpenAI(api_key=api,base_url='https://api.deepseek.com',timeout=60,max_retries=0) as client:
  wrapped=FixedClient(client,a.temperature)
  for idx,(t,rep,m) in enumerate(blocks,1):
   key=(t['id'],rep,m)
   if key in done:continue
   config=configs[m];agent=MainAgent(wrapped,model,k,pw,enable_compiler=True,benchmark_llm_primary=config['sql_primary']=='llm',semantic_mode='enforce',adaptive=True,request_risk=True,retrieval_mode='unified',context_mode=config['context_mode'],exact_focus=True,enable_fact_bank=True,enable_conclusion=config['conclusion_mode']=='enforce',enable_answer_contract=config['answer_contract_mode']=='enforce',enable_fact_report=config['fact_report_mode']=='enforce')
   rec=execute_task(agent,t,rep,m);rec['order_index']=idx;rec['timestamp']=datetime.now(timezone.utc).isoformat()
   rec['dense_downgraded']=any(z['result'].get('context_retrieval',{}).get('dense_status') not in ('ready','not_run','not_run_full_catalog',None) or any(s.get('dense_status') not in ('ready','not_run','not_run_full_catalog') for s in z['result'].get('context_retrieval',{}).get('searches',[])) for z in rec['turns'])
   with raw.open('a',encoding='utf8') as f:f.write(dump(rec)+'\n');f.flush();os.fsync(f.fileno())
   print(f'{idx}/{len(blocks)} {t["id"]} r{rep} {m} numeric={rec["numeric_success"]} tokens={rec["resources"]["total_tokens"]} seconds={rec["resources"]["seconds"]:.2f}',flush=True)
   if rec['dense_downgraded'] and not a.allow_bm25:raise RuntimeError('运行时向量检索降级，已保留记录；此运行不能作为完整RAG正式结果。')
 from benchmark.report import report
 report(out);print(out,flush=True)
if __name__=='__main__':main()
