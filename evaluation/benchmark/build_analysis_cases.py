"""Author-designed specialist acceptance suite. Independent raw CSV reference, no agent imports.
Do not regenerate after formal evaluation starts. Derived endpoints require human review.
"""
import json, statistics
from pathlib import Path
try: from .build_cases import Oracle, turn, task, p
except ImportError: from build_cases import Oracle, turn, task, p
HERE=Path(__file__).resolve().parent

def reference(o,metric,a,b=None,grain='period',state=None,dim=None,delivery=False):
 t=turn('',[metric],p(a,b),grain,state,dim,**({'custom':'delivery'} if delivery else {}))
 t['expected']=o.gold(t)
 return t

def build():
 o=Oracle();cases=[]
 def add(q,op,refs,gold,criteria):
  # Specialist raw tables are not necessarily the final answer's shape. Keep them separate
  # from automatic evidence-match score; all specialist cases are manually scored.
  t=turn(q,criteria=criteria,analysis_type=op,reference_tables=refs,analysis_expected=gold,expected={})
  cases.append(task(f'A{len(cases)+1:02}','analysis_'+op,[t]))
 def values(t):return next(iter(t['expected'].values()))
 for metric,a,b,state,desc,unit in [('sales_amount','2017-09','2017-10',None,'商品销售额','BRL'),('negative_review_rate','2018-02','2018-03','RJ','差评率','百分点')]:
  ref=reference(o,metric,a,b,'month',state);v=values(ref);old,new=v[a],v[b];delta=new-old
  add(f'{a}至{b}，'+('RJ州客户的' if state else '全站')+f'{desc}两个月各是多少？后一个月比前一个月变化多少{unit}，相对变化百分比和方向是什么？','compare',[ref],dict(base=old,current=new,delta=delta,delta_unit=unit,relative_pct=delta/old*100,direction='increase' if delta>0 else 'decrease' if delta<0 else 'unchanged'),'两期值、绝对变化、相对变化和方向都需正确；差评率绝对变化使用百分点。')
 for metric,a,k,desc,order in [('sales_amount','2017-08',4,'商品销售额','desc'),('total_orders','2018-06',4,'总订单量','asc')]:
  ref=reference(o,metric,a,dim='state');v=values(ref);rows=[]
  for g,n in sorted(v.items(),key=lambda z:((-z[1] if order=='desc' else z[1]),z[0])):
   rank=1+sum((x>n if order=='desc' else x<n) for x in v.values())
   if rank<=k:rows.append(dict(group=g,value=n,rank=rank))
  add(f'{a}按客户所在州统计{desc}，列出'+('最高' if order=='desc' else '最低')+f'的{k}名、名次及数值，仅限有数据的州，并列保留。','rank',[ref],rows,'名次、方向、州及数值正确；需要完整分组证据或等价可靠排名。')
 for metric,a,b,desc in [('sales_amount','2017-04','2017-06','商品销售额'),('total_orders','2018-04','2018-06','总订单量')]:
  ref=reference(o,metric,a,b,'month');v=values(ref);den=sum(v.values())
  add(f'{a}至{b}每个月的{desc}及其占这三个月合计的百分比是多少？同时列出分母。','share',[ref],dict(total=den,rows=[dict(group=g,value=n,share_pct=n/den*100) for g,n in v.items()]),'每月数值、占比和明确的三个月合计分母；不能用全年度作为分母。')
 ref=reference(o,'average_review_score','2017-07','2017-12','month');v=list(values(ref).values())
 add('2017年7至12月各月平均评分的最小值、最大值、极差、中位数和六个月等权平均值是多少？','describe',[ref],dict(group_count=len(v),min=min(v),max=max(v),range=max(v)-min(v),median=statistics.median(v),unweighted_group_mean=statistics.mean(v)),'明确等权月度均值不是评价记录加权总体均值。')
 for metric,desc in [('sales_amount','商品销售额'),('total_orders','总订单量')]:
  # Pick an adjacent period with identical observed state sets, so unsupported missing-group policy is not conflated with arithmetic.
  for a,b in [('2018-04','2018-05'),('2018-03','2018-04'),('2018-05','2018-06'),('2018-01','2018-02')]:
   r0,r1=reference(o,metric,a,dim='state'),reference(o,metric,b,dim='state');v0,v1=values(r0),values(r1)
   if v0.keys()==v1.keys() and sum(v1.values())!=sum(v0.values()):break
  else:raise ValueError('no common state set')
  d={g:v1[g]-v0[g] for g in v0};net=sum(d.values())
  add(f'比较{a}与{b}的全站{desc}，按客户州列出每州净变化量和占所有州净变化的贡献率，列出总净变化，允许负贡献。','contribution',[r0,r1],dict(total_delta=net,rows=[dict(group=g,delta=x,contribution_pct=x/net*100) for g,x in sorted(d.items())]),'全组完整，贡献分母为净变化而非绝对变化之和；负贡献合法；不是因果贡献。')
 for state,a,b in [(None,'2018-03','2018-04'),('SP','2017-11','2017-12')]:
  refs=[reference(o,m,month,state=state,dim='group_name',delivery=True) for month in (a,b) for m in ('review_count','negative_count')];n0,k0,n1,k1=map(values,refs);assert n0.keys()==k0.keys()==n1.keys()==k1.keys() and len(n0)==4 and min(*n0.values(),*n1.values())>0
  total0,total1=sum(n0.values()),sum(n1.values());w0={g:n/total0 for g,n in n0.items()};w1={g:n/total1 for g,n in n1.items()};p0={g:100*k0[g]/n for g,n in n0.items()};p1={g:100*k1[g]/n for g,n in n1.items()};within=sum((w0[g]+w1[g])/2*(p1[g]-p0[g]) for g in n0);structure=sum((p0[g]+p1[g])/2*(w1[g]-w0[g]) for g in n0);old=100*sum(k0.values())/total0;new=100*sum(k1.values())/total1;assert abs(new-old-within-structure)<1e-9
  add(f'{a}与{b}，'+('SP州客户' if state else '全站')+'有效已送达且配送时间非负订单的有效评价差评率变化，按[0,3]、(3,7]、(7,14]、大于14天分组，以评价记录数加权，做对称中点分解。请给两期条件差评率、净变化、组内效应和结构效应（百分点），不要作因果解释。','delivery_decomposition',refs,dict(base_rate_pct=old,current_rate_pct=new,delta_pp=new-old,within_pp=within,structure_pp=structure),'仅限指定已送达子总体；评价记录数权重；对称中点；总效应=组内+结构；非因果。')
 ref=reference(o,'sales_amount','2018-01','2018-04','month');v=values(ref);total=sum(v.values());best=max(v,key=v.get)
 add('2018年1至4月逐月商品销售额是多少？哪月最高、其金额及占四个月销售额合计的比例是多少？','combined',[ref],dict(values=v,highest_month=best,highest_value=v[best],share_pct=v[best]/total*100,total=total),'逐月金额、最高月份及金额、四月合计分母和最高月占比均需回答。')
 assert len(cases)==12
 return cases
if __name__=='__main__':
 path=HERE/'analysis_cases.json';path.write_text(json.dumps(build(),ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8');print(path)
