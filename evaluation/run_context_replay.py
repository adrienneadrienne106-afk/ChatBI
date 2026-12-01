"""Offline candidate coverage; optionally reuse actual recorded rankings from V6.3."""
import argparse,json,statistics,sys
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_agent_context import candidates,MODES,directory
from src.chatbi_cli import load_knowledge
from src.chatbi_sql_compiler import RULES

def main():
 p=argparse.ArgumentParser();p.add_argument('--replay',type=Path);a=p.parse_args()
 cases=json.loads((ROOT/'evaluation/retrieval_challenge_v63.json').read_text(encoding='utf8'));metrics=load_knowledge()['metrics']['metrics'];records=[]
 cached=None
 if a.replay:
  cached={x['id']:x for x in json.loads(a.replay.read_text(encoding='utf8'))}
  if any(c['id'] not in cached or c['question']!=cached[c['id']]['question'] or c['gold']!=cached[c['id']]['gold'] for c in cases):p.error('replay does not match frozen questions and labels')
 for c in cases:
  for mode in MODES:
   kwargs={}
   if cached:
    x=cached[c['id']];kwargs['rank_fn']=lambda m,a,q:{**x['rankings'],'dense_status':x['dense_status']}
   ids,t=candidates(metrics,c['question'],mode=mode,**kwargs);g=set(c['gold']);records.append({**c,**t,'recall':len(g&set(ids))/len(g),'all_covered':g<=set(ids),'directory_bytes':len(json.dumps(directory(metrics,ids,RULES),ensure_ascii=False).encode('utf8'))})
 summary={}
 for mode in MODES:
  rs=[x for x in records if x['mode']==mode];summary[mode]={'n':len(rs),'mean_recall':statistics.mean(x['recall'] for x in rs),'all_covered_n':sum(x['all_covered'] for x in rs),'mean_candidates':statistics.mean(x['candidate_count'] for x in rs),'mean_directory_bytes':statistics.mean(x['directory_bytes'] for x in rs),'dense_statuses':sorted({x['dense_status'] for x in rs}),'misses':[x['id'] for x in rs if not x['all_covered']]}
 out=ROOT/'evaluation'/'runs'/('context_replay_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True)
 result={'note':'候选目录覆盖而非Agent准确率；目录字节非Token；历史排名回放不计检索延迟，不测LLM/SQL；同一人工题集。','source':'recorded_rankings' if cached else 'local_rankings','results':summary}
 for name,obj in [('summary',result),('cases',records)]:(out/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(result,ensure_ascii=False,indent=2));print(out)
if __name__=='__main__':main()
