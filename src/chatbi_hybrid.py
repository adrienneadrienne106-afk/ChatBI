"""Small-catalog hybrid metric retrieval. No database or remote inference at runtime.
Retrieval is advisory: no metric definition or schema is rewritten.
"""
import hashlib
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX_DIR = ROOT / 'models' / 'chatbi_embedding'
MODEL_ID = 'BAAI/bge-small-zh-v1.5'
PREFIX = '为这个句子生成表示以用于检索相关文章：'
REVISION = 'hybrid-rag-1'


def tokens(text):
    result = []
    for part in re.findall(r'[\u3400-\u9fff]+|[a-zA-Z][a-zA-Z0-9_]*|\d+', str(text).lower()):
        if '\u3400' <= part[0] <= '\u9fff':
            result.extend(part)
            result.extend(part[i:i+2] for i in range(len(part)-1))
        else:
            result.append(part)
            if '_' in part:
                result.extend(part.split('_'))
    return result


def documents(metrics, aliases):
    return {m['metric_id']: '。'.join(dict.fromkeys(str(x) for x in [m['label_zh'],m['metric_id'],*aliases.get(m['metric_id'],[]),*m.get('aliases',[]),m.get('definition',''),m.get('formula',''),m.get('example_question','')] if x)) for m in metrics}


def fingerprint(docs):
    return hashlib.sha256(json.dumps(docs,ensure_ascii=False,sort_keys=True).encode('utf8')).hexdigest()


def bm25(docs, question, k1=1.5, b=0.75):
    counts={mid:Counter(tokens(t)) for mid,t in docs.items()}
    if not counts: return []
    lengths={mid:sum(c.values()) for mid,c in counts.items()}
    avg=sum(lengths.values())/len(counts) or 1
    qt=sorted(set(tokens(question))); n=len(counts)
    df={t:sum(t in c for c in counts.values()) for t in qt}
    scores={}
    for mid,c in counts.items():
        score=0.0
        for t in qt:
            f=c[t]
            if f:
                idf=math.log(1+(n-df[t]+0.5)/(df[t]+0.5))
                score+=idf*f*(k1+1)/(f+k1*(1-b+b*lengths[mid]/avg))
        if score>0: scores[mid]=score
    return sorted(scores,key=lambda x:(-scores[x],x))


def alias_rank(metrics, aliases, q):
    q=q.lower(); scores={}
    for m in metrics:
        mid=m['metric_id']; terms=[mid,m['label_zh'],*m.get('aliases',[]),*aliases.get(mid,[])]
        hits=[len(t) for t in terms if t and t.lower() in q]
        if hits: scores[mid]=max(hits)
    return sorted(scores,key=lambda x:(-scores[x],x))


def rrf(*ranks, k=60):
    scores={}
    for rank in ranks:
        for i,mid in enumerate(dict.fromkeys(rank),1):
            scores[mid]=scores.get(mid,0)+1/(k+i)
    return sorted(scores,key=lambda x:(-scores[x],x))


def expand(seeds, deps, allowed):
    # Relevance edges, not an algebraic formula graph. Cycle-safe BFS.
    out=list(dict.fromkeys(m for m in seeds if m in allowed)); seen=set(out)
    for m in out:
        for dep in deps.get(m,()):
            if dep in allowed and dep not in seen:
                seen.add(dep); out.append(dep)
    return out


def _unit(v):
    v=[float(x) for x in v]
    n=math.sqrt(sum(x*x for x in v))
    if not v or not math.isfinite(n) or n<=0: raise ValueError('invalid vector')
    return [x/n for x in v]


@lru_cache(maxsize=2)
def _index(path,stamp):
    return json.loads(Path(path).read_text(encoding='utf8'))


@lru_cache(maxsize=1)
def _encoder(path,stamp):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(path,local_files_only=True,trust_remote_code=False,device='cpu')


def dense_rank(docs, question, directory=INDEX_DIR):
    directory=Path(directory); path=directory/'index.json'
    if not path.is_file(): return [],'index_missing'
    try:
        stamp=path.stat().st_mtime_ns; idx=_index(str(path),stamp)
        if idx['fingerprint']!=fingerprint(docs) or idx['revision']!=REVISION or idx['prefix']!=PREFIX:
            return [],'index_stale'
        if set(idx['vectors'])!=set(docs): return [],'index_stale'
        vectors={m:_unit(v) for m,v in idx['vectors'].items()}
        dim=idx['dimension']
        if any(len(v)!=dim for v in vectors.values()): return [],'index_invalid'
        model=_encoder(str(directory/'encoder'),stamp)
        q=_unit(model.encode([PREFIX+question],normalize_embeddings=True,show_progress_bar=False)[0])
        if len(q)!=dim: return [],'index_invalid'
        scores={m:sum(a*b for a,b in zip(q,v)) for m,v in vectors.items()}
        return sorted(scores,key=lambda x:(-scores[x],x)),'ready'
    except Exception as e:
        return [],'unavailable:'+type(e).__name__


def ranks(metrics, aliases, question, dense_fn=dense_rank):
    docs=documents(metrics,aliases)
    a=alias_rank(metrics,aliases,question); b=bm25(docs,question)
    d,status=dense_fn(docs,question)
    d=list(dict.fromkeys(m for m in d if m in docs))
    if not d and status=='ready': status='empty_dense'
    # Use truncated lists so a low-ranked document is not rewarded for merely appearing.
    fused=rrf(b[:10],d[:10]) if d else b
    return {'alias':a,'bm25':b,'dense':d,'rrf':fused,'dense_status':status}


def choose(metrics, aliases, deps, question, pins, broad=False, *, dense_fn=dense_rank, top_k=5, cap=12):
    r=ranks(metrics,aliases,question,dense_fn); allowed={m['metric_id'] for m in metrics}
    pins=list(dict.fromkeys(m for m in pins if m in allowed))
    seeds=list(dict.fromkeys(pins+r['rrf'][:top_k]))
    expanded=expand(seeds,deps,allowed)
    # Without an explicit recognized metric, no confidence threshold is calibrated.
    # Full catalog is safer than arbitrarily hiding definitions on paraphrases/unsupported requests.
    reason='broad_or_ad_hoc' if broad else 'no_explicit_anchor' if not pins else 'dependency_budget' if len(expanded)>cap else None
    chosen=list(m['metric_id'] for m in metrics) if reason else expanded
    return chosen, {'revision':REVISION,'mode':'hybrid','effective_mode':'rrf' if r['dense'] else 'bm25_fallback','dense_status':r['dense_status'],'fallback':bool(reason),'fallback_reason':reason,'matched_metrics':pins,'seed_metrics':seeds,'dependency_metrics':[m for m in expanded if m not in seeds],'injected_metrics':chosen,'rankings':{key:r[key][:10] for key in ('alias','bm25','dense','rrf')}}
