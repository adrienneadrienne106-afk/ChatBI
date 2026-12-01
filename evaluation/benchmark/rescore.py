"""Replay saved evidence with revised scorer; never reruns agent or changes input run."""
import argparse, json, hashlib, sys, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'evaluation')]
from benchmark.metrics import score_turn
from benchmark.report import report

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rescore(source,out):
    source=Path(source).resolve();out=Path(out).resolve()
    if out.exists():raise FileExistsError('输出目录必须不存在，禁止覆盖原实验')
    manifest=json.loads((source/'manifest.json').read_text(encoding='utf8'))
    cases=json.loads((source/'frozen_cases.json').read_text(encoding='utf8'));lookup={c['id']:c for c in cases}
    raw=source/'raw_results.jsonl';records=[json.loads(x) for x in raw.read_text(encoding='utf8').splitlines() if x.strip()]
    changes=[];turn_changes=[]
    for r in records:
        expected=lookup[r['task_id']]['turns']
        if len(expected)!=len(r['turns']):raise ValueError('任务轮数与冻结题库不同')
        old=r['numeric_success'];old_risk=r['risk_signal_success']
        for t,spec in zip(r['turns'],expected):
            if t['spec']!=spec:raise ValueError('运行记录题目与冻结题库不一致')
            prior=t['checks'];t['checks']=score_turn(spec,t['result'])
            if prior['numeric_match']!=t['checks']['numeric_match']:turn_changes.append({'task_id':r['task_id'],'method':r['method'],'repeat':r['repeat'],'turn':t['turn'],'old':prior['numeric_match'],'new':t['checks']['numeric_match']})
        v=[t['checks']['numeric_match'] for t in r['turns'] if t['checks']['numeric_match'] is not None];r['numeric_success']=all(v) if v else None
        v=[t['checks']['risk_tool_signal'] for t in r['turns'] if t['checks']['risk_tool_signal'] is not None];r['risk_signal_success']=all(v) if v else None
        if old!=r['numeric_success'] or old_risk!=r['risk_signal_success']:changes.append({'task_id':r['task_id'],'method':r['method'],'repeat':r['repeat'],'old_numeric':old,'new_numeric':r['numeric_success'],'old_risk':old_risk,'new_risk':r['risk_signal_success']})
    out.mkdir(parents=True)
    shutil.copyfile(source/'manifest.json',out/'manifest.json');shutil.copyfile(source/'frozen_cases.json',out/'frozen_cases.json')
    (out/'raw_results.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n' for r in records),encoding='utf8')
    (out/'rescore_manifest.json').write_text(json.dumps({'source_run':str(source),'source_raw_sha256':sha(raw),'source_manifest_sha256':sha(source/'manifest.json'),'source_cases_sha256':sha(source/'frozen_cases.json'),'scorer_sha256':sha(ROOT/'evaluation/benchmark/metrics.py'),'equivalence_sha256':sha(ROOT/'src/chatbi_period_equivalence.py'),'record_count':len(records),'task_changes':changes,'turn_changes':turn_changes,'note':'Historical model outputs, resource logs and premise verdicts unchanged. Only automatic scoring replay. No API or SQL. Human reviews are not copied.'},ensure_ascii=False,indent=2),encoding='utf8')
    report(out);return changes
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path);a=p.parse_args();print(json.dumps(rescore(a.source,a.output),ensure_ascii=False,indent=2))
