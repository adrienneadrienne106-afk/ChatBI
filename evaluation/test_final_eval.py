"""Evaluation-only regression checks, no model/API/DB calls."""
import csv,json,sys,tempfile,hashlib,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'evaluation')]
from run_benchmark import method_config,schedule,execute_task
from benchmark.report import report,write_csv,load_csv
from benchmark.metrics import score_turn
n=0
def check(s,ok):
 global n
 assert ok,s;n+=1;print('PASS',s)
def reject(s,fn):
 try:fn()
 except ValueError:check(s,True)
 else:raise AssertionError(s)
A=ROOT/'evaluation/benchmark';cases=json.loads((A/'analysis_cases.json').read_text(encoding='utf8'));audit=json.loads((A/'oracle_audit.json').read_text(encoding='utf8'))
check('12 specialist tasks, seven categories',len(cases)==12 and len({t['kind'] for t in cases})==7)
check('reference gold hashed',audit['all_match'] and audit['case_hashes']['analysis']==hashlib.sha256((A/'analysis_cases.json').read_bytes()).hexdigest())
check('no exact overlaps',not {t['question'] for c in cases for t in c['turns']}&{t['question'] for split in ('pilot','candidate') for c in json.loads((A/f'{split}_cases.json').read_text(encoding='utf8')) for t in c['turns']})
check('manual endpoint only for specialist',all(score_turn(t,{})['numeric_match'] is None and t['reference_tables'] and t['analysis_expected'] for c in cases for t in c['turns']))
for c in cases:
 t=c['turns'][0];g=t['analysis_expected'];op=t['analysis_type']
 if op=='share':check(c['id']+' share identity',abs(sum(x['share_pct'] for x in g['rows'])-100)<1e-8)
 if op=='contribution':check(c['id']+' contribution identity',abs(sum(x['delta'] for x in g['rows'])-g['total_delta'])<1e-8 and abs(sum(x['contribution_pct'] for x in g['rows'])-100)<1e-8)
 if op=='delivery_decomposition':check(c['id']+' decomposition identity',abs(g['within_pp']+g['structure_pp']-g['delta_pp'])<1e-8)
cfg=method_config('conclusion',None,None,None);check('C1/C2/C3 differ only on exact toggles',[(c['conclusion_mode'],c['answer_contract_mode']) for c in cfg.values()]==[('off','off'),('enforce','off'),('enforce','enforce')] and all(c['sql_primary']=='compiler' and c['context_mode']=='top5' for c in cfg.values()))
check('architecture shares final verification',all(c['conclusion_mode']==c['answer_contract_mode']=='enforce' for c in method_config('architecture',None,None,None).values()))
check('legacy off mode disables both',method_config('architecture',['M5'],'off','enforce')['M5']['answer_contract_mode']=='off')
reject('reject C modes outside C arms',lambda:method_config('architecture',['C1'],None,None));reject('reject toggle override',lambda:method_config('conclusion',None,'off',None));reject('reject duplicate methods',lambda:method_config('conclusion',['C1','C1'],None,None))
s=schedule(cases,list(cfg),3,20261128);check('108 unique planned specialist runs',len(s)==len({(t['id'],r,m) for t,r,m in s})==108);check('paired counterbalanced starts',len({sum(s[i][2]==m for i in range(0,len(s),3)) for m in cfg})==1)
class Agent:
 def run(self,q,h):
  assert isinstance(q,str) and q==cases[0]['turns'][0]['question'] and h==[]
  return {'question':q,'answer':'mock','events':[],'status':'success','evidence':[]}
with tempfile.TemporaryDirectory() as tmp:
 d=Path(tmp);rows=[execute_task(Agent(),cases[0],1,m) for m in cfg];check('runner passes question only and leaves analysis numeric endpoint null',all(r['numeric_success'] is None for r in rows));(d/'raw_results.jsonl').write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in rows),encoding='utf8');(d/'manifest.json').write_text(json.dumps({'methods':cfg,'task_ids':['A01'],'repeats':1}),encoding='utf8');report(d)
 rev=load_csv(d/'review.csv');check('review carries independent analysis gold, source evidence and new fields',all('analysis_expected' in r['expected'] and 'source_evidence' in r and 'answer_complete' in r and 'conclusion_safe' in r for r in rev))
 check('no method labels in reviewer columns',all('method' not in r for r in rev));sm=lambda:json.loads((d/'summary.json').read_text(encoding='utf8'))['summary'];check('manual endpoints remain unknown before review',all(x['accuracy'] is None for x in sm() if x['endpoint'] in ('answer_complete','conclusion_safe','task_success')))
 rev[0].update(task_success='1',answer_complete='1',conclusion_safe='1',reason='mock test');write_csv(d/'review.csv',rev);reject('specialist success requires scope check',lambda:report(d));rev[0]['scope_checked']='1';rev[0]['answer_complete']='0';write_csv(d/'review.csv',rev);reject('incomplete response cannot count as success',lambda:report(d));rev[0]['answer_complete']='1';write_csv(d/'review.csv',rev);report(d);check('manual scores persisted, coverage explicit',sum(x['correct'] for x in sm() if x['kind']=='all' and x['endpoint']=='answer_complete')==1 and any(x['answer_complete']=='1' for x in load_csv(d/'review.csv')))
print('PASS_COUNT',n)
