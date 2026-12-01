"""Static paired semantic challenge: no API, no database, no writes except report.
Truth labels and implementation targets are intentionally separate.
"""
import argparse, json, sys, time
from collections import Counter
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge,validate_sql
from src.chatbi_query_v6 import guard,check_population,metric_contracts,check_focus
from src.chatbi_context_v6 import check_sql_scope
from src.chatbi_main_agent import make_spec
from src.chatbi_sql_compiler import scope_for
from src.chatbi_sql_semantics import validate_semantics


def tally(records, field):
    pos=[r for r in records if r['truth']=='incorrect']; neg=[r for r in records if r['truth']=='correct']
    def count(rs,st):return sum(r[field]==st for r in rs)
    return {'n':len(records),'incorrect_n':len(pos),'correct_n':len(neg),
            'incorrect_rejected':count(pos,'fail'),'incorrect_passed':count(pos,'pass'),'incorrect_unknown':count(pos,'unknown'),
            'correct_rejected':count(neg,'fail'),'correct_passed':count(neg,'pass'),'correct_unknown':count(neg,'unknown'),
            'conclusive_coverage':round(sum(r[field]!='unknown' for r in records)/len(records),6) if records else None,
            'error_detection_rate':round(count(pos,'fail')/len(pos),6) if pos else None,
            'false_rejection_rate':round(count(neg,'fail')/len(neg),6) if neg else None,
            'incorrect_not_blocked':count(pos,'pass')+count(pos,'unknown')}


def evaluate(c,k):
    scope=scope_for(c['periods']); mid=c['metric']; spec=make_spec(mid,scope,c['grain'],'标准指标 '+mid)
    raw=c['sql']; r={**c}; start=time.perf_counter()
    try:
        validate_sql(raw,k['schema']['tables']);r['safety']='pass'
    except Exception as exc:
        r.update(safety='fail',safety_error=str(exc)[:300])
    try:
        cleaned=guard(raw,k['schema']['tables']);check_population(cleaned,metric_contracts(k['metrics']['metrics'],mid),mid)
        check_sql_scope(cleaned,scope,require_full=True);check_focus(cleaned,(mid,),k['metrics']['metrics'],mid)
        r['existing']='pass'
    except Exception as exc:
        r.update(existing='fail',existing_error=str(exc)[:300])
    r['existing_seconds']=time.perf_counter()-start
    start=time.perf_counter();v=validate_semantics(raw,k,focus=(mid,),spec=spec);r['semantic_seconds']=time.perf_counter()-start
    r.update(semantic=v.status,semantic_detail=v.wire(),target_match=v.status==c['expected'])
    r['combined']='fail' if r['existing']=='fail' or v.status=='fail' else v.status
    return r


def main():
    p=argparse.ArgumentParser();p.add_argument('--split',choices=['all','dev','holdout'],default='all');p.add_argument('--check-targets',action='store_true');a=p.parse_args()
    try:import sqlglot
    except ImportError:p.error('缺少 SQLGlot，请在原项目运行环境安装依赖；不能以模拟解析代替 AST 评测。')
    k=load_knowledge();data=json.loads((ROOT/'evaluation'/'semantic_challenge_v613.json').read_text(encoding='utf8'))
    cases=[c for c in data['cases'] if a.split=='all' or c['split']==a.split];records=[]
    for c in cases:
        r=evaluate(c,k);records.append(r);print(c['id'],c['kind'],r['existing'],r['semantic'],r['combined'],'target',r['target_match'],flush=True)
    # Supplementary archived complex case: separate from 60-item standard dataset.
    extras=json.loads((ROOT/'evaluation'/'semantic_null_bin_cases_v613.json').read_text(encoding='utf8'))['cases']; supplemental=[]
    for c in extras:
        v=validate_semantics(c['sql'],k);supplemental.append({**c,'semantic':v.status,'detail':v.wire(),'target_match':v.status==c['expected']})
        print(c['id'],v.status,'target',v.status==c['expected'],flush=True)
    summary={'split':a.split,'sqlglot_version':sqlglot.__version__,'note':'静态手工挑战集；未查库、未调用LLM；语义unknown不等于通过，当前执行策略允许未确认查询但必须展示状态。保留组非外部盲测。',
             'results':{f:tally(records,f) for f in ('safety','existing','semantic','combined')},
             'semantic_target_matches':sum(r['target_match'] for r in records), 'semantic_n':len(records),
             'semantic_total_seconds':sum(r['semantic_seconds'] for r in records),
             'supplemental_target_matches':sum(r['target_match'] for r in supplemental),'supplemental_n':len(supplemental),
             'finding_counts':dict(Counter(f['code'] for r in records for f in r['semantic_detail']['findings']))}
    out=ROOT/'evaluation'/'runs'/('semantic_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True)
    for name,obj in [('summary.json',summary),('cases.json',records),('supplemental.json',supplemental)]: (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(summary,ensure_ascii=False,indent=2));print(out)
    if a.check_targets and (not all(r['target_match'] for r in records+supplemental)):return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
