"""Regenerate CSV/HTML reports from saved raw results; no API. Human review sheet is blinded by opaque ID.
Run as python evaluation/benchmark/report.py RUN_DIR.
"""
import csv,json,sys,html,random
from pathlib import Path
from itertools import combinations
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
try:from .metrics import summarize,paired,mean,total
except ImportError:from metrics import summarize,paired,mean,total

def write_csv(path,rs):
 if not rs:return
 fields=list(dict.fromkeys(k for r in rs for k in r))
 with path.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rs)
def load_csv(path):
 with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def jd(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def safe_cell(s):
 # Spreadsheet formula injection guard for model-generated text.
 s=str(s or '');return "'"+s if s.startswith(('=','+','-','@','\t','\r')) else s

def report(out):
 out=Path(out);manifest=json.loads((out/'manifest.json').read_text(encoding='utf8'));rows=[json.loads(x) for x in (out/'raw_results.jsonl').read_text(encoding='utf8').splitlines() if x.strip()];methods=list(manifest['methods']);expected_n=len(manifest['task_ids'])*len(methods)*manifest['repeats']
 keys=[(r['task_id'],r['repeat'],r['method']) for r in rows];assert len(set(keys))==len(keys),'duplicate runs'
 planned={(tid,rep,m) for tid in manifest['task_ids'] for rep in range(1,manifest['repeats']+1) for m in methods};assert set(keys)<=planned,'unexpected run key'
 review_path=out/'review.csv';old={r['review_id']:r for r in load_csv(review_path)} if review_path.exists() else {};review=[]
 for r in rows:
  rr=r['review_id'];record={'review_id':rr,'kind':r['kind'],'questions':safe_cell(jd([t['spec']['question'] for t in r['turns']])),'expected':safe_cell(jd([{k:t['spec'].get(k) for k in ('expected','periods','grain','dimension','state','action','expected_direction','criteria','analysis_type','analysis_expected','reference_tables')} for t in r['turns']])),'answers':safe_cell(jd([t['result'].get('answer') for t in r['turns']])),'evidence':safe_cell(jd([[{k:e.get(k) for k in ('columns','rows','periods','grain','dimension','customer_state','chart')} for e in t['result'].get('views',[])] for t in r['turns']])),'source_evidence':safe_cell(jd([[{k:e.get(k) for k in ('id','columns','rows','periods','grain','dimension','customer_state','sql_verification','truncated')} for e in t['result'].get('evidence',[])] for t in r['turns']])),'rank_views':safe_cell(jd([t['result'].get('ranks',[]) for t in r['turns']])),'analysis_facts':safe_cell(jd([(t['result'].get('fact_bank') or {}).get('derived_facts',[]) for t in r['turns']])),'numeric_auto':r['numeric_success'],'task_success':'','numeric_override':'','scope_checked':'','answer_complete':'','conclusion_safe':'','reason':''}
  for key in ('task_success','numeric_override','scope_checked','answer_complete','conclusion_safe','reason'):
   if rr in old:record[key]=old[rr].get(key,'')
  # Only explicit 1/0 reviews with reason count; task success requires scope check on numerical tasks.
  r['task_success']=None;r['numeric_reviewed']=None
  success=record['task_success'].strip();override=record['numeric_override'].strip();scope=record['scope_checked'].strip();reason=record['reason'].strip();complete=record['answer_complete'].strip();safe=record['conclusion_safe'].strip();specialist=any(t['spec'].get('analysis_type') for t in r['turns'])
  if success not in ('','0','1') or override not in ('','0','1') or scope not in ('','0','1') or complete not in ('','0','1') or safe not in ('','0','1'):raise ValueError('review fields must be blank/0/1: '+rr)
  if (success or override or complete or safe) and not reason:raise ValueError('review reason required: '+rr)
  r['answer_complete']=complete=='1' if complete else None;r['conclusion_safe']=safe=='1' if safe else None
  if success:
   if success=='1' and (complete=='0' or safe=='0'):raise ValueError('successful task cannot contain an omission or unsafe conclusion: '+rr)
   if success=='1' and (r['numeric_success'] is not None or specialist) and scope!='1':raise ValueError('successful numerical task must confirm SQL scope: '+rr)
   if success=='1' and r['numeric_success'] is False and override!='1':raise ValueError('explain numeric override for automatic mismatch: '+rr)
   if success=='1' and override=='0':raise ValueError('numeric mismatch cannot count as task success: '+rr)
   r['task_success']=success=='1'
  if r['numeric_success'] is not None and scope=='1' and (override or success):r['numeric_reviewed']=override=='1' if override else r['numeric_success']
  review.append(record)
 random.Random(20261128).shuffle(review);write_csv(review_path,review)
 # Private mapping: keep separate from blinded reviewer sheet. SQL/trace source audit available via review ID.
 write_csv(out/'review_mapping.csv',[{k:r[k] for k in ('review_id','method','task_id','repeat')} for r in rows])
 summaries=[];comparisons=[];flags=('numeric_success','risk_signal_success','numeric_reviewed','task_success','answer_complete','conclusion_safe');kinds=['all']+sorted({r['kind'] for r in rows})
 for flag in flags:
  for kind in kinds:
   rs=[r for r in rows if kind=='all' or r['kind']==kind]
   for m in methods:
    sub=[r for r in rs if r['method']==m];s=summarize(sub,flag);s.update(endpoint=flag,kind=kind,method=m,review_coverage=(s['eligible']/s['n'] if s['n'] else None) if flag in ('numeric_reviewed','task_success','answer_complete','conclusion_safe') else None);summaries.append(s)
   if kind=='all':
    for a,b in combinations(methods,2):comparisons.append(paired(rs,a,b,flag,bootstrap=1000))
 write_csv(out/'summary.csv',summaries);write_csv(out/'paired_comparison.csv',comparisons)
 # Same intersection across ALL selected methods, in addition to pairwise intersections.
 common_all=[]
 for flag in flags:
  lookup={(r['task_id'],r['repeat'],r['method']):r for r in rows}
  taskreps=sorted({(r['task_id'],r['repeat']) for r in rows})
  common=[(tid,rep) for tid,rep in taskreps if all(lookup.get((tid,rep,m),{}).get(flag) is True for m in methods)]
  for m in methods:
   rr=[lookup[(tid,rep,m)] for tid,rep in common];base=[lookup[(tid,rep,methods[0])] for tid,rep in common];t=total([r['resources']['total_tokens'] for r in rr]);b=total([r['resources']['total_tokens'] for r in base]);common_all.append({'endpoint':flag,'method':m,'common_success_n':len(rr),'common_success_mean_token':mean([r['resources']['total_tokens'] for r in rr]),'common_success_mean_seconds':mean([r['resources']['seconds'] for r in rr]),'token_saving_vs_first_method':1-t/b if b and t is not None else None})
 write_csv(out/'common_success_all.csv',common_all)
 costs=[];audit=[]
 for m in methods:
  rs=[r for r in rows if r['method']==m];stages=sorted({s for r in rs for s in r['resources']['stage_seconds']})
  for stage in stages:costs.append({'method':m,'stage':stage,'total_seconds':sum(r['resources']['stage_seconds'].get(stage,0) for r in rs),'mean_seconds_per_task':mean([r['resources']['stage_seconds'].get(stage,0) for r in rs]),'note':'stage timing may nest; do not sum stages'})
 for r in rows:
  for t in r['turns']:
   audit.append({'review_id':r['review_id'],'turn':t['turn'],'sql_trace':safe_cell(jd([{'sql':q.get('sql'),'status':q.get('status'),'attempts':q.get('attempts'),'confirmed_time_scope':q.get('confirmed_time_scope')} for q in t['result'].get('query_trace',[])])),'tool_trace':safe_cell(jd(t['result'].get('trace',[])))})
 write_csv(out/'stage_costs.csv',costs);write_csv(out/'scope_audit.csv',audit)

 errors=[]
 for r in rows:
  for t in r['turns']:
   x=t['result'];checks=t['checks'];err=[{'tool':z.get('tool'),'detail':z.get('result')} for z in x.get('trace',[]) if z.get('status')=='error'];sql_errors=[{'stage':a.get('stage'),'status':a.get('status'),'error':a.get('error'),'error_code':a.get('error_code')} for q in x.get('query_trace',[]) for a in q.get('attempts',[]) if a.get('status')!='success'];errors.append({'review_id':r['review_id'],'method':r['method'],'task_id':r['task_id'],'repeat':r['repeat'],'turn':t['turn'],'numeric_auto':checks['numeric_match'],'candidate_recall':checks['candidate_recall'],'candidate_after_recall':checks['candidate_after_recall'],'scope_needs_review':checks['scope_metadata_needs_review'],'tool_errors':safe_cell(jd(err)),'sql_errors':safe_cell(jd(sql_errors)),'conflicts':safe_cell(jd(checks['conflicts'])),'model_status':x.get('status'),'risk_tool_signal':checks['risk_tool_signal']})
 write_csv(out/'error_analysis.csv',errors)
 conclusion_audit=[{'method':r['method'],'task_id':r['task_id'],'repeat':r['repeat'],'turn':t['turn'],'status':(t['result'].get('conclusion_verification') or {}).get('status','not_recorded'),'claim_count':len((t['result'].get('conclusion_verification') or {}).get('claims',[])),'error':safe_cell((t['result'].get('conclusion_verification') or {}).get('error',''))} for r in rows for t in r['turns']]
 for audit_row,t in zip(conclusion_audit,(t for r in rows for t in r['turns'])):
  cv=t['result'].get('conclusion_verification') or {}
  audit_row.update(candidate_status=cv.get('candidate_status',''),finish_reason=cv.get('finish_reason',''),rendered_fact_n=len(cv.get('rendered_fact_ids',[])),recovered_fact_n=len(cv.get('recovered_fact_ids',[])))
  cov=cv.get('completeness') or {}
  obs=cov.get('obligations',[])
  audit_row.update(completeness_status=cov.get('status','not_recorded'),declared_n=len(obs) if obs else len(cov.get('declared',[])),satisfied_n=sum(x['status']=='satisfied' for x in obs),premise_supplement_n=len(cov.get('premise_supplements',[])),obligations=safe_cell(jd(obs)))
 write_csv(out/'conclusion_audit.csv',conclusion_audit)
 completeness_counts=[{'method':m,'status':status,'turns':sum(x['method']==m and x['completeness_status']==status for x in conclusion_audit)} for m in methods for status in sorted({x['completeness_status'] for x in conclusion_audit if x['method']==m})]
 conclusion_counts=[{'method':m,'status':status,'turns':sum(x['method']==m and x['status']==status for x in conclusion_audit)} for m in methods for status in sorted({x['status'] for x in conclusion_audit if x['method']==m})]
 reviewed=sum(r['task_success'] is not None for r in rows);downgraded=sum(r.get('dense_downgraded',False) for r in rows);meta={'n_recorded':len(rows),'n_planned':expected_n,'reviewed_task_runs':reviewed,'dense_downgraded_runs':downgraded,'complete':len(rows)==expected_n,'note':'numeric_success is automated evidence match, not prose/task accuracy; risk_signal_success measures tool decision only. Human endpoints remain pending until review; reviewed subset not population estimate. Pairwise common success sets differ; bootstrap by task cluster, exploratory intervals, no multiplicity correction. Stage times nested. Cache not controlled.'}
 (out/'summary.json').write_text(json.dumps({'meta':meta,'summary':summaries,'pairs':comparisons,'common_all':common_all,'conclusion_status_counts':conclusion_counts,'completeness_status_counts':completeness_counts},ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
 (out/'statistical_tests.json').write_text(json.dumps(comparisons,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
 def fmt(v):return '—' if v is None else f'{v:.4f}' if isinstance(v,float) else str(v)
 def table(rs,keys):return '<table><thead><tr>'+''.join('<th>'+html.escape(k)+'</th>' for k in keys)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(fmt(r.get(k)))+'</td>' for k in keys)+'</tr>' for r in rs)+'</tbody></table>'
 page='<!doctype html><html lang="zh"><meta charset="utf-8"><title>ChatBI Benchmark</title><style>body{font:15px/1.6 system-ui,sans-serif;background:#f5f7fa;color:#17212e;margin:28px}main{max-width:1350px;margin:auto}h1,h2{color:#153957}table{border-collapse:collapse;background:white;width:100%;margin-bottom:24px}td,th{padding:9px;border-bottom:1px solid #dde4ed;text-align:right}th{background:#e7eef5;font-size:12px}td:first-child,th:first-child{text-align:left}p{max-width:1000px}.scroll{overflow-x:auto}small{color:#4a5767}</style><main><h1>ChatBI · 配对Benchmark</h1><p>完成 '+str(len(rows))+' / '+str(expected_n)+' 个任务运行；人工审核 '+str(reviewed)+'；检索降级 '+str(downgraded)+'。未审核不能报告最终任务准确率。'+ (' <strong>存在降级，不能作为正式混合RAG结果。</strong>' if downgraded else '')+'</p><h2>自动数值证据匹配（不是最终回答准确率）</h2><div class="scroll">'+table([s for s in summaries if s['endpoint']=='numeric_success' and s['kind']=='all'],['method','n','eligible','correct','accuracy','mean_all_token','mean_correct_token','token_per_success','mean_all_seconds','p50_seconds','p95_seconds'])+'</div><h2>相同正确任务上的配对效率</h2><div class="scroll">'+table([s for s in comparisons if s['endpoint']=='numeric_success'],['base','new','paired_n','common_success_n','accuracy_delta','common_success_token_saving','common_success_time_saving','common_success_token_saving_ci95'])+'</div><h2>人工审核任务成功率（审核覆盖不足时仅为已审核子集）</h2><div class="scroll">'+table([s for s in summaries if s['endpoint']=='task_success' and s['kind']=='all'],['method','n','eligible','review_coverage','correct','accuracy','token_per_success','time_per_success'])+'</div><p><small>共同正确集合随比较对变化。区间按任务聚类Bootstrap，探索性推断。逻辑Token不是费用；缓存状态未控制。完整明细见CSV/JSON。</small></p></main></html>'
 page=page.replace('</main>','<h2>结论核验状态（不是任务准确率）</h2>'+table(conclusion_counts,['method','status','turns'])+'<h2>声明任务覆盖（不证明用户意图完整）</h2>'+table(completeness_counts,['method','status','turns'])+'<h2>人工回答完整率 / 无错误或无依据断言率（不等于任务成功）</h2>'+table([x for x in summaries if x['kind']=='all' and x['endpoint'] in ('answer_complete','conclusion_safe')],['endpoint','method','eligible','correct','accuracy','review_coverage'])+'</main>')
 if (out/'rescore_manifest.json').exists():
  page=page.replace('<h1>ChatBI · 配对Benchmark</h1>','<h1>ChatBI · 配对Benchmark（历史证据重评分）</h1><p><strong>仅重新评分旧记录，不是新版本模型实测；原模型输出、前提核验状态和资源用量保持不变。</strong></p>')
 (out/'report.html').write_text(page,encoding='utf8');print('report:',out/'report.html')
if __name__=='__main__':
 if len(sys.argv)!=2:raise SystemExit('usage: python evaluation/benchmark/report.py RUN_DIR')
 report(Path(sys.argv[1]))
