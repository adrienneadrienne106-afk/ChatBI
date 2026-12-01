"""Advisory metric context, not an intent classifier or authorization boundary."""
import re,time
from .chatbi_hybrid import ranks
from .chatbi_retrieval import ALIASES,named_metrics,FOLLOW,has_business_reference

MODES=('full','top5','adaptive')
BROAD=re.compile(r'全部指标|所有指标|经营概览|经营概况|全面分析|综合分析|整体经营|全方位')
DIAGNOSTIC=re.compile(r'原因|为什么|归因|诊断|关系|影响|关联|表现|变化|对比|比较|趋势')
SOCIAL=re.compile(r'(你好|您好|嗨|哈喽|hello|hi|谢谢|感谢|再见|拜拜)[！!。.?？ ]*',re.I)
CONTINUE=re.compile(r'^(同期|全年|去年|今年|上月|下月|[12][0-9]{3}年|按月|按州|按季度|画图|绘图|把刚才|只看|仅看|那|再|继续|换成|改成|分别|同比|环比)')

def directory(metrics,ids,compiled=()):
    lookup={m['metric_id']:m for m in metrics}
    return [{**{f:lookup[mid].get(f) for f in ('metric_id','label_zh','unit')},'compiled':mid in compiled} for mid in ids if mid in lookup]

def history_pins(history,allowed):
    """Most recent business turn, not all prior turns. Reused views count."""
    for h in reversed(history):
        ids=[]
        for e in h.get('views',[])+h.get('evidence',[]):
            if e.get('metric') in allowed: ids.append(e['metric'])
            ids.extend(c for c in e.get('columns',[]) if c in allowed)
            if e.get('execution_path')=='deterministic_delivery_analysis':
                ids.extend(m for m in ('average_fulfillment_days','negative_review_rate') if m in allowed)
        for t in h.get('trace',[]):
            if t.get('status')=='success' and t.get('tool')=='metric_definition':
                mid=(t.get('args') or {}).get('metric')
                if mid in allowed: ids.append(mid)
        if ids:return list(dict.fromkeys(ids)),str(h.get('question',''))[:500]
    return [],''

def candidates(metrics,question,history=(),mode='adaptive',*,rank_fn=ranks):
    if mode not in MODES:raise ValueError('invalid context mode')
    start=time.perf_counter(); all_ids=[m['metric_id'] for m in metrics];allowed=set(all_ids)
    pins=named_metrics(question,metrics); inherited=[]; search_q=question
    reason=None;status='not_run';rank=[];k=len(all_ids)
    if mode=='full':ids=all_ids;reason='baseline_full'
    elif mode=='adaptive' and SOCIAL.fullmatch(question.strip()):ids=[];k=0;reason='social_exact'
    else:
        # Do not inherit unrelated metrics for a new explicitly named topic.
        old,old_q=history_pins(history,allowed)
        follow=bool(FOLLOW.search(question.strip('。？? ')) or CONTINUE.search(question.strip()) or has_business_reference(question))
        if follow and (not pins or not CONTINUE.search(question.strip()) or re.search('比较|对比|同时|以及|加上|也看',question)):
            inherited=old
            if old_q and not pins:search_q=question+'\n上一业务问题：'+old_q
        r=rank_fn(metrics,ALIASES,search_q);status=r['dense_status'];rank=list(dict.fromkeys(m for m in r['rrf'] if m in allowed))
        if mode=='top5':k=5;ids=rank[:5]
        elif BROAD.search(question):ids=all_ids;reason='broad_request'
        else:
            # Heuristic budget, not calibrated confidence. Pins and previous scope survive.
            k=8 if len(pins)>1 or DIAGNOSTIC.search(question) else 3 if len(pins)==1 else 5
            seeds=list(dict.fromkeys(pins+inherited));ids=list(dict.fromkeys(seeds+rank))[:max(k,len(seeds))]
            if not ids:ids=all_ids;reason='empty_candidates'
            elif len(ids)>12:ids=all_ids;reason='too_many_pins'
    return ids,{'mode':mode,'candidate_ids':ids,'candidate_count':len(ids),'catalog_size':len(all_ids),'target_k':k,'explicit_pins':pins if mode!='full' else [],'inherited_pins':inherited,'ranked_ids':rank[:10],'dense_status':status,'fallback_reason':reason,'seconds':round(time.perf_counter()-start,6)}

def search(metrics,question,top_k,*,rank_fn=ranks):
    if not isinstance(question,str) or not question.strip() or len(question)>1000:raise ValueError('检索问题须为1至1000字符')
    if isinstance(top_k,bool) or not isinstance(top_k,int) or not 1<=top_k<=25:raise ValueError('top_k须为1至25的整数')
    all_ids=[m['metric_id'] for m in metrics];start=time.perf_counter()
    if top_k>=len(all_ids):ids=all_ids;status='not_run_full_catalog'
    else:
        r=rank_fn(metrics,ALIASES,question);status=r['dense_status'];ids=list(dict.fromkeys(named_metrics(question,metrics)+[m for m in r['rrf'] if m in all_ids]))[:top_k]
        # Explicit full-catalog escape hatch via top_k=25. Empty is not proof of absence.
    return ids,{'dense_status':status,'candidate_count':len(ids),'seconds':round(time.perf_counter()-start,6)}
