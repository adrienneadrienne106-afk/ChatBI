"""Frozen manual relevance set. Ranking and injection coverage are distinct endpoints."""
import argparse, json, sys, time, statistics
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.chatbi_cli import load_knowledge
from src.chatbi_retrieval import ALIASES,select_knowledge
from src.chatbi_hybrid import ranks,choose,documents
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser();p.add_argument('--split',choices=['all','dev','holdout'],default='all');p.add_argument('--require-dense',action='store_true');a=p.parse_args()
    k=load_knowledge();metrics=k['metrics']['metrics']; cases=json.loads((ROOT/'evaluation/retrieval_challenge_v63.json').read_text(encoding='utf8')); cases=[c for c in cases if a.split=='all' or c['split']==a.split]
    records=[]
    for c in cases:
        q=c['question'];t=time.perf_counter();r=ranks(metrics,ALIASES,q);rank_seconds=time.perf_counter()-t
        if a.require_dense and r['dense_status']!='ready': raise SystemExit('Dense unavailable: '+r['dense_status']+'; build index first')
        row={**c,'rankings':{m:r[m] for m in ('alias','bm25','dense','rrf')},'dense_status':r['dense_status'],'rank_seconds':rank_seconds,'selection':{}}
        for mode in ('full','retrieval','hybrid'):
            t=time.perf_counter();selected,trace=select_knowledge(k,q,(),mode);elapsed=time.perf_counter()-t
            row['selection'][mode]={'ids':trace['injected_metrics'],'fallback':trace['fallback'],'bytes':len(json.dumps(selected,ensure_ascii=False,separators=(',',':')).encode('utf8')),'seconds':elapsed,'trace':trace}
        records.append(row)
    def aggregate(rs):
        out={'n':len(rs),'ranking':{},'selection':{}}
        for method in ('alias','bm25','dense','rrf'):
            # Do not misreport BM25 fallback as actual RRF or dense measurement.
            if method in ('dense','rrf') and any(r['dense_status']!='ready' for r in rs):
                out['ranking'][method]={'status':'not_measured','reason':'real dense unavailable for one or more cases'};continue
            values=[]
            for r in rs:
                g=set(r['gold']); rank=r['rankings'][method]; top=rank[:5]; hits=set(top)&g
                values.append({'recall_at_5':len(hits)/len(g),'precision_at_5':len(hits)/5,'all_hit_at_5':float(g<=set(top)),'hit_at_1':float(bool(g&set(rank[:1]))),'mrr':next((1/i for i,m in enumerate(rank,1) if m in g),0)})
            out['ranking'][method]={'status':'measured',**{key:round(statistics.mean(v[key] for v in values),6) for key in values[0]}}
        for method in ('full','retrieval','hybrid'):
            entries=[r['selection'][method] for r in rs]; gold=[set(r['gold']) for r in rs]; ids=[set(e['ids']) for e in entries]
            out['selection'][method]={'effective_modes':sorted(set(e['trace'].get('effective_mode',method) for e in entries)),'all_gold_covered':round(statistics.mean(g<=s for g,s in zip(gold,ids)),6),'mean_recall':round(statistics.mean(len(g&s)/len(g) for g,s in zip(gold,ids)),6),'mean_injected_metrics':round(statistics.mean(map(len,ids)),4),'mean_knowledge_bytes':round(statistics.mean(e['bytes'] for e in entries),2),'mean_seconds':round(statistics.mean(e['seconds'] for e in entries),6),'fallback_n':sum(e['fallback'] for e in entries)}
        # Ablation uses exactly the same seeds and excludes full-catalog fallback.
        # Gold labels are requested metrics, not a complete annotation of all useful support docs.
        for name,with_deps in [('seeds_only',False),('seeds_plus_dependencies',True)]:
            sets=[]
            for r in rs:
                tr=r['selection']['hybrid']['trace']
                ids=set(tr['seed_metrics']) | (set(tr['dependency_metrics']) if with_deps else set())
                sets.append(ids)
            out.setdefault('expansion_ablation',{})[name]={'all_gold_covered':round(statistics.mean(set(r['gold'])<=ids for r,ids in zip(rs,sets)),6),'mean_recall':round(statistics.mean(len(set(r['gold'])&ids)/len(r['gold']) for r,ids in zip(rs,sets)),6),'mean_metrics':round(statistics.mean(map(len,sets)),4)}
        return out
    summary={'note':'人工设计相关性标签；无数据库、无LLM；指标检索排名不等于SQL或问答正确；保留集非外部盲测。注入覆盖包含全量回退，知识UTF-8字节数不是Token。','dense_statuses':sorted(set(r['dense_status'] for r in records)),'all':aggregate(records),'by_kind':{g:aggregate([r for r in records if r['kind']==g]) for g in sorted({r['kind'] for r in records})},'by_split':{g:aggregate([r for r in records if r['split']==g]) for g in sorted({r['split'] for r in records})}}
    dest=ROOT/'evaluation/runs'/('retrieval_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));dest.mkdir(parents=True)
    for name,obj in [('summary',summary),('cases',records)]: (dest/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(summary['all'],ensure_ascii=False,indent=2));print(dest)
if __name__=='__main__': main()
