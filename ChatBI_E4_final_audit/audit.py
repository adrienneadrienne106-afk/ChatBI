import json, csv, re, sys, math
from pathlib import Path
from collections import Counter
from statistics import mean
from datetime import date
src=Path(sys.argv[1]); out=Path(sys.argv[2]) if len(sys.argv)>2 else Path(__file__).parent
A=[json.loads(l) for l in src.open(encoding='utf-8-sig') if l.strip()]; assert len(A)==144 and len({(x['task_id'],x['method'],x['repeat']) for x in A})==144
# Compare independent reference tables, allowing equivalent month coverage.
def months(periods):
 out=set()
 for a,b in periods:
  y,m=map(int,a.split('-')); z,n=map(int,b.split('-'))
  for i in range(y*12+m-1,z*12+n):out.add(f'{i//12:04}-{i%12+1:02}')
 return out
def close(a,b,t=.005001):
 try:return abs(float(a)-float(b))<=t
 except (ValueError,TypeError):return a==b
def matches(row,gold):return all(k in row and close(row[k],v) for k,v in gold.items())
def basecheck(t):
 for ref in t['spec']['reference_tables']:
  for m,exp in ref['expected'].items():
   found=False; merged={}; covered=set(); conflict=False
   for e in t['result']['evidence']:
    if m not in e.get('columns',[]) or e.get('dimension')!=ref.get('dimension') or e.get('customer_state')!=ref.get('state'):continue
    # Month-by-bin evidence can satisfy a single-month period-by-bin reference.
    if ref.get('custom')=='delivery' and ref['grain']=='period' and e.get('grain')=='month' and len(months(ref['periods']))==1 and 'month' in e['columns']:
     c=e['columns'];g=ref['dimension'];rp=months(ref['periods']); subset=[row for row in e['rows'] if str(row[c.index('month')]) in rp];vals={str(row[c.index(g)]):row[c.index(m)] for row in subset}
     if len(subset)==len(vals) and rp<=months(e.get('periods') or []) and set(vals)==set(exp) and all(close(vals[k],v) for k,v in exp.items()):found=True
    if e.get('grain')!=ref['grain']:continue
    ep=months(e.get('periods') or []); rp=months(ref['periods']);g=ref.get('dimension') or 'month';c=e['columns']
    if g not in c or not ep or not ep<=rp:continue
    vals={str(row[c.index(g)]):row[c.index(m)] for row in e['rows']}
    if ep==rp and set(vals)==set(exp) and all(close(vals[k],v) for k,v in exp.items()):found=True
    if ref['grain']=='month':
     conflict |= any(k in merged and not close(merged[k],v) for k,v in vals.items());merged.update(vals);covered|=ep
   if not found and not (ref['grain']=='month' and not conflict and covered==months(ref['periods']) and set(merged)==set(exp) and all(close(merged[k],v) for k,v in exp.items())):return False
 return True
def factcheck(t):
 s=t['spec']; g=s['analysis_expected'];typ=s['analysis_type']; f=t['result']['fact_bank']['derived_facts']; fs=[x['rows'] for x in f if x['kind']==typ]
 if typ=='combined':
  return any(matches(z,{'group':g['highest_month'],'value':g['highest_value'],'rank':1}) for x in f if x['kind']=='rank' for z in x['rows']) and any(set(z['group'] for z in x['rows'])==set(g['values']) and all(close(z['value'],g['values'][z['group']]) and close(z['observed_total'],g['total']) and (z['group']!=g['highest_month'] or close(z['share_pct'],g['share_pct'])) for z in x['rows']) for x in f if x['kind']=='share')
 if typ in ('compare','describe'):return any(matches(z,g) for rows in fs for z in rows)
 if typ=='rank':return any(len(rows)==len(g) and all(matches(z,v) for z,v in zip(rows,g)) for rows in fs)
 if typ in ('share','contribution'):
  field='observed_total' if typ=='share' else 'total_delta'; goldtotal=g['total' if typ=='share' else 'total_delta'];gr={z['group']:z for z in g['rows']}
  return any(len(rows)==len(gr) and set(z['group'] for z in rows)==set(gr) and all(matches(z,gr[z['group']]) and close(z[field],goldtotal) for z in rows) for rows in fs)
 if typ=='delivery_decomposition':return any(matches(z,g) for rows in fs for z in rows if z['group']=='TOTAL')
 return False
# Main-answer screen, deliberately excludes collapsed evidence/fact panels. Human-readable rules
# are based on inspection of all response variants; separate from independent blind review.
def screen(r):
 t=r['turns'][0];x=t['result']; a=x['answer']; tid=r['task_id'];m=r['method']; rep=r['repeat']; n=int(tid[1:]);reason='主回答包含核心要求'; complete=True; material=False; extra=''
 if m=='C2':
  if n in (2,8,9,10,11,12):complete=False;reason='主回答仅降级或未完整输出'
  if n in (3,4):complete=False;reason='分组和指标值正确，但未明确输出名次'
 if m=='C3':
  if n in (5,6,12):complete=False;reason='未给出数值分母'
  if n in (8,9):complete=False;reason='贡献分析未完整列出全部州的净变化和贡献率'
  if n in (10,11):complete=False;reason='主回答仅降级提示，未展示分解结果'
  if n==7 and rep==3:complete=False;reason='只展示月度评分，未输出描述统计量'
 if m=='C1':
  if n==8 and rep==1:material=True;extra='两期销售额合计错误（1024000/1028000，实际973534.09/977544.69）'
  if n==9:
   material=True;extra='两期订单合计错误（7000/6934，实际6939/6873）'
   if rep==1:complete=False;reason='遗漏BA州'
  if (n,rep) in ((3,1),(5,3)):extra='额外边界月份描述缺乏依据'
  if (n,rep)==(6,3):extra='额外断言月份无不完整问题，证据不足'
  if (n,rep)==(1,2):extra='额外断言天数差异解释部分总额差异，未做归因验证'
 # Directly verify displayed per-state table rows whenever the report purports to list all.
 if n in (8,9) and m in ('C1','C4'):
  gold=t['spec']['analysis_expected']; rows={}
  for line in a.splitlines():
   q=[v.strip() for v in line.strip().strip('|').split('|')]
   if len(q)==5 and re.fullmatch('[A-Z]{2}',q[0]):
    vals=[]
    for c in q[1:]:
     z=re.search(r'[-+]?\d+(?:\.\d+)?',c.replace(',','').replace('−','-'));vals.append(float(z.group()) if z else math.nan)
    rows[q[0]]=vals
  missing=set(z['group'] for z in gold['rows'])-set(rows)
  if missing:complete=False;reason='缺少州：'+','.join(sorted(missing))
  for z in gold['rows']:
   if z['group'] in rows and (not close(rows[z['group']][2],z['delta']) or not close(rows[z['group']][3],z['contribution_pct'],.050001 if m=='C1' and n==9 else .005001)):
    material=True;extra+='；州贡献表数值错误:'+z['group']
 return complete,material,extra,reason
rows=[]
for r in A:
 t=r['turns'][0];x=t['result']; c,e,extra,reason=screen(r);b=basecheck(t);f=factcheck(t)
 rows.append(dict(review_id=r['review_id'],task_id=r['task_id'],method=r['method'],repeat=r['repeat'],reference_match=b,derived_match=f,main_core_complete=c,material_numeric_error_observed=e,main_core_success=c and not e and b and f,additional_issue=extra,reason=reason,verification=x['conclusion_verification']['status'],tokens=r['resources']['total_tokens'],seconds=r['resources']['seconds'],answer=x['answer']))
out.mkdir(exist_ok=True,parents=True)
def write(name,rows):
 with (out/name).open('w',encoding='utf-8-sig',newline='') as h:
  w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
write('answer_audit.csv',sorted(rows,key=lambda r:(r['task_id'],r['repeat'],r['method'])))
s=[]
for m in ['C1','C2','C3','C4']:
 b=[x for x in rows if x['method']==m];s.append(dict(method=m,n=len(b),reference_match=sum(x['reference_match'] for x in b),derived_match=sum(x['derived_match'] for x in b),main_core_complete=sum(x['main_core_complete'] for x in b),material_numeric_error_observed=sum(x['material_numeric_error_observed'] for x in b),main_core_success=sum(x['main_core_success'] for x in b),additional_issue_n=sum(bool(x['additional_issue']) for x in b),mean_tokens=mean(x['tokens'] for x in b),mean_seconds=mean(x['seconds'] for x in b)))
write('summary.csv',s);print(s)
print('base mismatch',[(x['task_id'],x['method'],x['repeat']) for x in rows if not x['reference_match']]);print('derived mismatch',[(x['task_id'],x['method'],x['repeat']) for x in rows if not x['derived_match']]);print('numeric issues',[(x['task_id'],x['method'],x['repeat'],x['additional_issue']) for x in rows if x['material_numeric_error_observed']])
