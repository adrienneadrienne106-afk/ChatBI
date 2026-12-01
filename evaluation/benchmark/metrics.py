"""Automatic evidence evaluation, separate from blinded human task adjudication.
No model judge. No hidden treatment of missing usage as zero.
"""
import math,statistics,random,hashlib,json,csv,re
from collections import defaultdict
from pathlib import Path
from itertools import combinations
from decimal import Decimal,InvalidOperation
from src.chatbi_period_equivalence import month_rows_equivalent, month_scope
COUNT={'total_orders','delivered_orders','ordering_users','purchasing_users','repeat_users','items_sold','sold_products','active_sellers','review_count','negative_count'}
TOKENS=('prompt_tokens','completion_tokens','total_tokens','prompt_cache_hit_tokens','prompt_cache_miss_tokens')
ALIASES={'state':('state','customer_state'),'category':('category','product_category_name_english','product_category_name'),'day':('day','date'),'group_name':('group_name','price_band'),'order_status':('order_status',),'payment_type':('payment_type',)}
# Column names for measures use the published metric IDs, not fuzzy matches.
def canon(v,dim):
 s=str(v).strip()
 if dim=='quarter':return s.upper().replace('-Q','Q')
 if dim=='state':return s.upper()
 if dim=='group_name':return {'0–3天':'0-3天','3–7天':'3-7天','7–14天':'7-14天','>14天':'14天以上','大于14天':'14天以上'}.get(s,s)
 return s

def number(v):
 if isinstance(v,bool) or v is None:return None
 try:
  d=Decimal(str(v));return float(d) if d.is_finite() and math.isfinite(float(d)) else None
 except (ValueError,TypeError,InvalidOperation,OverflowError):return None

def equal(mid,a,b):
 return a is not None and b is not None and abs(a-b)<=(0 if mid in COUNT else .00500001)

def period_labels(ps):
 a,b=ps;out={a+'~'+b}
 if a==b:out.add(a)
 if a[:4]==b[:4]:
  if a[5:]=='01' and b[5:]=='12':out.add(a[:4])
  if int(a[5:]) in (1,4,7,10) and int(b[5:])==int(a[5:])+2:out.add(f'{a[:4]}Q{(int(a[5:])-1)//3+1}')
 return out

def score_turn(t,r):
 expected=t['expected'];mids=set(expected);periods=t['periods'];grain=t['grain'];dim=t['dimension'];state=t['state'];key=dim or (grain if grain!='period' else 'period' if len(periods)>1 else None)
 observed=defaultdict(dict);conflicts=[];uncertain_scope=False;used=[];seen_scope=False
 # For chart requests only previously displayed evidence is acceptable; otherwise
 # include both computed and displayed evidence, deduped by evidence ID.
 candidates=r.get('views',[]) if t.get('reuse') else r.get('evidence',[])+r.get('views',[])
 seen=set()
 for e in candidates:
  eid=e.get('id');cols=e.get('columns',[]);rows=e.get('rows',[])
  if eid and eid in seen:continue
  seen.add(eid)
  relevant=mids & set(cols) & set(e.get('numeric',[]))
  if not relevant:continue
  equivalent_month=(key in (None,'period') and not dim and grain=='period' and e.get('grain')=='month' and not e.get('dimension') and month_rows_equivalent(periods,e.get('periods')))
  if e.get('periods')!=periods and not equivalent_month:
   # two distinct period calls are also admissible for requested two-period comparison
   if not (key=='period' and len(e.get('periods') or [])==1 and e['periods'][0] in periods):continue
  if e.get('truncated') or not rows or (e.get('customer_state') is not None and e.get('customer_state')!=state):continue
  if e.get('grain') not in (None,grain) and not equivalent_month:continue
  if state and e.get('customer_state')!=state:
   if e.get('execution_path')=='deterministic_compiler':continue
   uncertain_scope=True
  if e.get('execution_path') not in ('deterministic_compiler','deterministic_delivery_analysis','deterministic_evidence_alignment'):uncertain_scope=True
  seen_scope=True
  nonnumeric=set(cols)-set(e.get('numeric',[]));positions=[]
  if key:
   accepted=ALIASES.get(key,(key,))
   if key=='period':accepted=('month',) if equivalent_month else ('period','month','quarter','year')
   positions=[cols.index(c) for c in cols if c in accepted]
   single_subperiod=key=='period' and len(e.get('periods') or [])==1 and len(rows)==1
   if len(positions)!=1 and not (single_subperiod and not positions and not equivalent_month):continue
   if nonnumeric-set(accepted)-({'state','customer_state'} if state and key!='state' else set()):continue
  else:
   if equivalent_month:
    positions=[i for i,c in enumerate(cols) if c=='month']
    if len(positions)!=1:continue
   if len(rows)!=1 or nonnumeric-{'period','month','quarter','year'}-({'state','customer_state'} if state else set()):continue
  local=set();used.append(eid)
  if equivalent_month and (len(rows)!=len(month_scope(e['periods'])) or any(len(row)!=len(cols) or str(row[positions[0]]) not in month_scope(e['periods']) for row in rows)):
   conflicts.append('incomplete_month_scope');continue
  for row in rows:
   if len(row)!=len(cols):conflicts.append('shape');continue
   if key=='period':
    if positions:
     raw=canon(row[positions[0]],'quarter');matches=[p for p in periods if raw in period_labels(p)]
     if len(matches)!=1:conflicts.append('invalid_period_label');continue
     k='~'.join(matches[0])
    else:k='~'.join(e['periods'][0])
   elif key:k=canon(row[positions[0]],key)
   else:
    k='ALL'
    for c in nonnumeric&{'period','month','quarter','year'}:
     if canon(row[cols.index(c)],'quarter') not in period_labels(periods[0]):conflicts.append('invalid_period_label')
   if state:
    for c in nonnumeric&{'state','customer_state'}:
     if canon(row[cols.index(c)],'state')!=state:conflicts.append('wrong_state')
   if k in local:conflicts.append('duplicate_key');continue
   local.add(k)
   for mid in relevant:
    v=number(row[cols.index(mid)])
    if k in observed[mid] and not equal(mid,observed[mid][k],v):conflicts.append('conflicting_measure')
    observed[mid][k]=v
 match=bool(mids) and not conflicts
 for m,values in expected.items():
  actual=observed.get(m,{})
  if t.get('top') and len(actual)>=t['top'] and all(v is not None for v in actual.values()):actual=dict(sorted(actual.items(),key=lambda z:(-z[1],z[0]))[:t['top']])
  if set(actual)!=set(values) or not all(equal(m,actual.get(k),v) for k,v in values.items()):match=False
 if t.get('reuse') and (r.get('sql_executions')!=0 or not any(e.get('chart') for e in candidates)):match=False
 action=t.get('action');decision=r.get('request_decision') or {};risk_signal=None
 if action in ('clarify','unavailable'):risk_signal=decision.get('decision')==action and r.get('sql_executions')==0
 elif action=='premise':risk_signal=any(z.get('verdict')=='contradicted' and z.get('actual_direction')==t['expected_direction'] for z in r.get('premise_checks',[]))
 ctx=r.get('context_retrieval',{});catalog_metrics=mids-{'review_count','negative_count'}
 selected=set()
 for x in r.get('trace',[]):
  a=x.get('args') or {}
  if x.get('tool')=='query_metric' and isinstance(a.get('metric'),str):selected.add(a['metric'])
  if x.get('tool')=='query_metrics' and isinstance(a.get('metrics'),list):selected.update(v for v in a['metrics'] if isinstance(v,str))
  if x.get('tool')=='query_flexible' and isinstance(a.get('knowledge_ids'),list):selected.update(v for v in a['knowledge_ids'] if isinstance(v,str))
  if x.get('tool')=='analyze_delivery_reviews':selected.update(('average_fulfillment_days','negative_review_rate'))
 return dict(numeric_match=match if mids else None,observed=dict(observed),conflicts=conflicts,scope_metadata_needs_review=uncertain_scope,scope_evidence_seen=seen_scope,used_evidence=used,risk_tool_signal=risk_signal,selected_metrics=sorted(selected),candidate_recall=(len(catalog_metrics&set(ctx.get('candidate_ids',[])))/len(catalog_metrics)) if catalog_metrics and not t.get('reuse') else None,candidate_after_recall=(len(catalog_metrics&(set(ctx.get('candidate_ids',[]))|{m for z in ctx.get('searches',[]) for m in z.get('ids',[])}))/len(catalog_metrics)) if catalog_metrics and not t.get('reuse') else None,manual_review_required=True)

def total(values):return sum(values) if all(v is not None for v in values) else None

def resources(turns):
 events=[e for tr in turns for e in tr['result'].get('events',[])];model=[e for e in events if e.get('kind')=='model'];complete=all('events' in tr['result'] for tr in turns)
 ts={k:total([e.get('tokens',{}).get(k) for e in model]) if complete else None for k in TOKENS}
 for label,es in [('main',[e for e in model if e.get('stage')=='main_agent']),('backend',[e for e in model if e.get('stage')!='main_agent'])]:ts[label+'_tokens']=total([e.get('tokens',{}).get('total_tokens') for e in es]) if complete else None
 times=defaultdict(float)
 # Nested risk_reference includes reference DB and validation events; report raw per-stage time, never sum all into an exclusive breakdown.
 for e in events:
  if e.get('seconds') is not None:times[e.get('stage','unknown')]+=e['seconds']
 for tr in turns:
  ctx=tr['result'].get('context_retrieval',{});times['initial_context_retrieval']+=ctx.get('seconds',0) or 0;times['supplemental_retrieval']+=sum(z.get('seconds',0) or 0 for z in ctx.get('searches',[]))
 return {**ts,'seconds':sum(t['seconds'] for t in turns),'model_calls':len(model) if complete else None,'sql_attempts':sum(e.get('stage')=='database' for e in events) if complete else None,'reference_sql_attempts':sum(e.get('stage')=='database' and e.get('purpose')=='reference' for e in events) if complete else None,'search_calls':sum(len(t['result'].get('context_retrieval',{}).get('searches',[])) for t in turns),'stage_seconds':dict(times)}

def mean(v):return statistics.mean(v) if v and all(x is not None for x in v) else None
def quantile(v,p):
 if not v or any(x is None for x in v):return None
 a=sorted(v);i=(len(a)-1)*p;lo=int(i);return a[lo]+(a[min(lo+1,len(a)-1)]-a[lo])*(i-lo)
def ratio(a,b):return a/b if a is not None and b else None

def summarize(rows,flag):
 eligible=[r for r in rows if r.get(flag) is not None];correct=[r for r in eligible if r[flag] is True];n=len(correct);alln=len(eligible)
 # Costs restricted to eligible tasks for that accuracy endpoint; all-run means separately.
 tok=[r['resources']['total_tokens'] for r in eligible];secs=[r['resources']['seconds'] for r in eligible]
 return dict(n=len(rows),eligible=alln,correct=n,accuracy=ratio(n,alln),mean_all_token=mean([r['resources']['total_tokens'] for r in rows]),mean_all_seconds=mean([r['resources']['seconds'] for r in rows]),mean_correct_token=mean([r['resources']['total_tokens'] for r in correct]),token_per_success=ratio(total(tok),n),mean_correct_seconds=mean([r['resources']['seconds'] for r in correct]),time_per_success=ratio(total(secs),n),p50_seconds=quantile([r['resources']['seconds'] for r in rows],.5),p95_seconds=quantile([r['resources']['seconds'] for r in rows],.95),missing_token_n=sum(r['resources']['total_tokens'] is None for r in rows),**{k:total([r['resources'].get(k) for r in rows]) for k in (*TOKENS,'main_tokens','backend_tokens','model_calls','sql_attempts','reference_sql_attempts','search_calls')})

def paired(rows,a,b,flag,bootstrap=1000,seed=42):
 left={(r['task_id'],r['repeat']):r for r in rows if r['method']==a and r.get(flag) is not None};right={(r['task_id'],r['repeat']):r for r in rows if r['method']==b and r.get(flag) is not None};pairs=[(left[k],right[k]) for k in sorted(left.keys()&right.keys())];groups=defaultdict(list)
 for x,y in pairs:groups[x['task_id']].append((x,y))
 def calc(ps):
  both=[(x,y) for x,y in ps if x[flag] and y[flag]]
  def saving(metric):
   u=total([x['resources'][metric] for x,y in both]);v=total([y['resources'][metric] for x,y in both]);return 1-v/u if u and v is not None else None
  return {'accuracy_delta':mean([int(y[flag])-int(x[flag]) for x,y in ps]),'common_success_n':len(both),'common_success_token_saving':saving('total_tokens'),'common_success_time_saving':saving('seconds'),'base_common_mean_token':mean([x['resources']['total_tokens'] for x,y in both]),'new_common_mean_token':mean([y['resources']['total_tokens'] for x,y in both]),'base_common_mean_seconds':mean([x['resources']['seconds'] for x,y in both]),'new_common_mean_seconds':mean([y['resources']['seconds'] for x,y in both])}
 out=calc(pairs);out.update(base=a,new=b,endpoint=flag,paired_n=len(pairs),paired_tasks=len(groups),base_only_correct=sum(x[flag] and not y[flag] for x,y in pairs),new_only_correct=sum(y[flag] and not x[flag] for x,y in pairs))
 # Exact McNemar for one paired observation per task; repeated rows correlated, use task-cluster bootstrap.
 if groups and all(len(v)==1 for v in groups.values()):
  u,v=out['base_only_correct'],out['new_only_correct'];n=u+v;out['mcnemar_exact_p']=min(1.,2*sum(math.comb(n,k) for k in range(min(u,v)+1))/2**n) if n else 1.
 if len(groups)>=2 and bootstrap:
  rng=random.Random(seed);keys=list(groups);samples=[calc([p for k in rng.choices(keys,k=len(keys)) for p in groups[k]]) for _ in range(bootstrap)]
  for field in ('accuracy_delta','common_success_token_saving','common_success_time_saving'):
   vs=[x[field] for x in samples if x[field] is not None];out[field+'_ci95']=[quantile(vs,.025),quantile(vs,.975)] if len(vs)>=bootstrap*.95 else None
 return out
