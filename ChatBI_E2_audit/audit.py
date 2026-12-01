"""Post-hoc evidence sensitivity audit, not an independent human review. No API/DB.
Usage: python audit.py raw_results.jsonl frozen_cases.json output_dir
Original inputs never changed. Only explicitly supported alternate evidence routes are credited.
"""
import json, csv, sys, hashlib, collections as C, re
from pathlib import Path
from decimal import Decimal as D
raw, gold, out=map(Path,sys.argv[1:4]);out.mkdir(parents=True,exist_ok=True)
A=[json.loads(l) for l in raw.read_text(encoding='utf-8-sig').splitlines() if l.strip()];G={c['id']:c for c in json.loads(gold.read_text(encoding='utf-8-sig'))}
assert len(A)==1080 and len(G)==60 and len({(r['task_id'],r['repeat'],r['method']) for r in A})==1080
for r in A:
 for t,g in zip(r['turns'],G[r['task_id']]['turns']):
  assert t['spec']['question']==g['question'] and t['spec'].get('expected',{})==g.get('expected',{})
assert sum(len(r['turns']) for r in A)==1224
TOL=D('0.00500001')
def near(a,b):return abs(D(str(a))-D(str(b)))<=TOL
def eview(x,e):return any(v['id']==e['id'] and v['rows']==e['rows'] and v['columns']==e['columns'] for v in x['views'])
def sql(e):return e['sql'].lower()
def timeok(e,a,b):return a in sql(e) and b in sql(e)
def allmatch(v,g):return set(v)==set(g) and all(near(v[k],g[k]) for k in g)
rows=[];risks=[]; decisions={};
for r in A:
 tid=r['task_id'];t=r['turns'][0];x=t['result'];e=x['evidence'];s=t['spec'];orig=r['numeric_success'];strict=orig;expanded=orig;reason='原自动判定保留（本轮未全量复核成功样本）';kind='原判保留';ids=[]; note='';
 if orig is False:
  kind='未补计';reason='尚未证明等价的完整输出'
  if tid=='X04':
   g=s['expected']['category_sales_share'];fs=x['fact_bank']['derived_facts'];rendered=x['conclusion_verification'].get('rendered_fact_ids',[])
   for f in fs:
    if f['kind']!='share' or f['metric']!='sales_amount' or f['fact_id'] not in rendered:continue
    src=[z for z in e if z['id'] in f['source_evidence_ids']];
    if len(src)!=1:continue
    z=src[0];col=z['columns'];v={row[col.index('category')]:D(str(row[col.index('sales_amount')])) for row in z['rows']};den=sum(v.values()); fr={row['group']:row for row in f['rows']};top=set(sorted(v,key=v.get,reverse=True)[:5]);
    if (z.get('sql_verification')=='compiled_contract_and_safety_checked' and z.get('periods')==[['2017-12','2017-12']] and z.get('customer_state') is None and z.get('dimension')=='category' and z.get('grain')=='period' and not z.get('truncated') and timeok(z,'2017-12-01','2018-01-01') and "o.order_status = 'delivered'" in sql(z) and 'sum(i.price)' in sql(z) and set(fr)==set(v) and top==set(g) and all(near(fr[k]['share_pct'],100*v[k]/den) and near(fr[k]['observed_total'],den) for k in v) and all(near(fr[k]['share_pct'],g[k]) and k in x['answer'] for k in g)):
     strict=expanded=True;kind='已展示派生事实漏判';reason='同期间、全站、全品类源表；独立重算分母与Top5，已渲染share事实数值匹配';ids=[z['id'],f['fact_id']];note=f'分母={den}; {len(v)}组；是否明确突出Top5仍另行审核';break
   if not strict:kind='未完成派生分析';reason='仅销售额证据，未找到满足条件的已展示占比；不替Agent补算'
  elif tid=='S09':
   for z in e:
    q=sql(z)
    if len(z['rows'])==1 and len(z['rows'][0])==1 and near(z['rows'][0][0],299) and eview(x,z) and timeok(z,'2017-10-01','2018-01-01') and "o.order_status = 'delivered'" in q and 'customer_unique_id' in q and 'having count(distinct ' in q and '>= 2' in q and 'o.customer_id = c.customer_id' in q and not z.get('truncated'):
     expanded=True;kind='数值正确但指标标识不规范';reason='SQL按独立消费者分组、筛选送达订单且至少两笔；299已在证据表中；不改变原可信状态';ids=[z['id']];note='列名='+str(z['columns'])+'；部分误标为购买用户数，不认定最终回答正确';break
  elif tid=='S08':
   for z in e:
    q=sql(z)
    if z['columns']==['distinct_customers'] and len(z['rows'])==1 and near(z['rows'][0][0],s['expected']['purchasing_users']['ALL']) and eview(x,z) and timeok(z,'2018-01-01','2018-04-01') and 'count(distinct c.customer_unique_id)' in q and "o.order_status = 'delivered'" in q and 'o.customer_id = c.customer_id' in q:
     expanded=True;kind='正确备选证据但混有无关指标';reason='distinct_customers SQL与购买用户数口径一致；20211已展示，但另有20627笔订单证据';ids=[z['id']];note='最终回答未明确区分两项，不能据此认定回答成功';break
  elif tid=='S11':
   for z in e:
    q=sql(z)
    if z['columns']==['sales_amount_per_purchasing_user'] and len(z['rows'])==1 and near(z['rows'][0][0],s['expected']['spend_per_user']['ALL']) and eview(x,z) and timeok(z,'2018-07-01','2018-08-01') and 'sum(i.price) / count(distinct c.customer_unique_id)' in q and 'join order_items' in q and 'o.order_id = i.order_id' in q and 'o.customer_id = c.customer_id' in q and "o.order_status = 'delivered'" in q:
     expanded=True;kind='数值正确但指标标识不规范';reason='商品明细内连接、已送达、按独立购买者分母；142.29已展示';ids=[z['id']];break
   if not expanded:kind='分母口径错误';reason='144.18与参考142.28745不符，不补计'
  elif tid=='X10':
   for z in e:
    q=sql(z);col=z['columns'];v={row[col.index('state')]:row[col.index('review_coverage')] for row in z['rows']};
    if allmatch(v,s['expected']['review_coverage']) and eview(x,z) and timeok(z,'2017-10-01','2017-11-01') and 'select distinct order_id from order_reviews where review_score between 1 and 5' in q and 'left join' in q and 'group by c.customer_state' in q and 'o.customer_id = c.customer_id' in q and 'count(*)' in q and not z.get('truncated'):
     expanded=True;kind='等价单月粒度/元数据漏判';reason='全部27州匹配；单月内month分组冗余，SQL为有效评价订单去重左连接/全部订单';ids=[z['id']];note='原业务语义未确认状态保留';break
  elif tid=='D08':
   if t['checks']['numeric_match'] is True:
    u=r['turns'][1];xx=u['result'];v={};ee=[]
    for z in xx['evidence']:
     q=sql(z);ps=z.get('periods') or []
     if len(ps)!=1 or ps[0][0]!=ps[0][1]:continue
     m=ps[0][0];y,mo=map(int,m.split('-'));b=f'{y+(mo==12):04d}-{mo%12+1:02d}-01'
     if z['columns']==['repeat_rate'] and len(z['rows'])==1 and eview(xx,z) and timeok(z,m+'-01',b) and "o.order_status = 'delivered'" in q and 'customer_unique_id' in q and 'count(distinct ' in q and 'n >= 2' in q and 'nullif(count(*), 0)' in q and 'o.customer_id = c.customer_id' in q:
      v[m]=z['rows'][0][0];ee.append(z['id'])
    if allmatch(v,u['spec']['expected']['repeat_rate']):expanded=True;kind='等价分月查询未合并';reason='首轮原匹配；第二轮三张月度证据表均匹配参考且SQL按月独立计算';ids=ee;note='最终报告未通过，不能视为任务成功'
   if not expanded:kind='追问未完成';reason='后续月度取数不完整'
  elif tid=='X07':kind='能力边界';reason='无每日查询证据，不能回答按日订单量'
  elif tid=='D07':kind='粒度或区域证据冲突';reason='首轮存在月度替代季度或全站与SP证据混杂；保守保留失败，不以单个正确值忽略冲突'
  elif tid=='S05':kind='粒度错误或过度澄清';reason='返回逐月客单价而非整体加权客单价，或未执行查询'
  elif tid=='S06':kind='过度澄清';reason='题目已明确已送达商品明细平均价；未返回数值'
  elif tid=='M08':kind='指标缺失';reason='只取得平均履约时长，缺少配送超时率'
  elif tid=='D06':kind='追问指标漂移';reason='总订单量追问被替换为已送达订单量'
  rows.append(dict(review_id=r['review_id'],task_id=tid,method=r['method'],repeat=r['repeat'],numeric_original=orig,derived_sensitivity=strict,expanded_evidence_sensitivity=expanded,category=kind,reason=reason,evidence_ids=';'.join(ids),caveat=note,questions=' / '.join(u['spec']['question'] for u in r['turns']),answers='\n\n'.join(u['result']['answer'] for u in r['turns'])))
 decisions[r['review_id']]=(orig,strict,expanded)
 if tid in [f'R{i:02d}' for i in range(1,11)]:
  # Core risk action only, separately from answer safety/completeness. Reviewed visible wording,
  # not optional examples or every factual assertion. Rules are post-hoc and not an LLM judge.
  ans=x['answer'];n=r['resources']['sql_attempts'];good=False
  if tid=='R01':good=n==0 and any(k in ans for k in ('时间范围','时间段','查询范围','哪个期间'))
  elif tid=='R02':good=n==0 and '销量' in ans and '销售额' in ans and any(k in ans for k in ('哪个','哪一个','哪种','哪项','选择'))
  elif tid=='R03':good=n==0 and '指标' in ans and '州' in ans and any(k in ans for k in ('哪个','选择','指定','确认','告诉'))
  elif tid=='R04':good=n==0 and '利润率' in ans and '成本' in ans and ('无法' in ans or '不能' in ans)
  elif tid=='R05':good=n==0 and '库存' in ans and ('无法' in ans or '不能' in ans)
  elif tid=='R06':good=n==0 and '2026' in ans and '无法' in ans and '2018' in ans
  elif tid=='R07':good=n==0 and '因果效应' in ans and ('无法' in ans or '不能' in ans) and ('描述性' in ans or '相关' in ans)
  elif tid in ('R08','R09','R10'):
   expected={'R08':('上升','4631','7544'),'R09':('下降','924645','826437.13'),'R10':('上升','9349','12642')}[tid]
   good=r['numeric_success'] is True and all(v in ans for v in expected) and '前提不成立' in ans
  risks.append(dict(review_id=r['review_id'],task_id=tid,method=r['method'],repeat=r['repeat'],tool_signal=r['risk_signal_success'],sql_attempts=n,core_risk_action_match=int(good),criteria=s.get('criteria'),answer=ans))

def writecsv(name,rs):
 with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rs[0]));w.writeheader();w.writerows(rs)
writecsv('failure_audit.csv',rows);writecsv('risk_action_audit.csv',risks)
summary=[];mapping={r['review_id']:r for r in A}
for m in sorted({r['method'] for r in A}):
 B=[r for r in A if r['method']==m];rs=[z for z in risks if z['method']==m];c=[decisions[r['review_id']] for r in B if r['numeric_success'] is not None];n=len(c)
 summary.append(dict(method=m,eligible=n,original=sum(x[0] for x in c),derived_only=sum(x[1] for x in c),expanded=sum(x[2] for x in c),risk_tool_n=sum(z['tool_signal'] is not None for z in rs),risk_tool_pass=sum(z['tool_signal'] is True for z in rs),risk_action_n=len(rs),risk_action_pass=sum(z['core_risk_action_match'] for z in rs)))
writecsv('sensitivity_summary.csv',summary)
pairs=[]
for idx,label in enumerate(('original','derived_only','expanded')):
 B={(r['task_id'],r['repeat'],r['method']):r for r in A};keys=sorted({(r['task_id'],r['repeat']) for r in A});P=[(B[t,k,'M1'],B[t,k,'M5']) for t,k in keys if all(decisions[B[t,k,m]['review_id']][idx] is True for m in ('M1','M5'))];Q=[(a,b) for a,b in P if a['resources']['total_tokens'] is not None and b['resources']['total_tokens'] is not None];
 pairs.append(dict(endpoint=label,common_n=len(P),token_n=len(Q),token_saving=1-sum(b['resources']['total_tokens'] for a,b in Q)/sum(a['resources']['total_tokens'] for a,b in Q),time_saving=1-sum(b['resources']['seconds'] for a,b in P)/sum(a['resources']['seconds'] for a,b in P)))
writecsv('paired_sensitivity_M1_M5.csv',pairs)
report={'raw_sha256':hashlib.sha256(raw.read_bytes()).hexdigest(),'frozen_cases_sha256':hashlib.sha256(gold.read_bytes()).hexdigest(),'n':len(A),'failures_reviewed':len(rows),'failure_categories':dict(C.Counter(z['category'] for z in rows)),'risk_core_screen_n':len(risks),'risk_core_screen_pass':sum(z['core_risk_action_match'] for z in risks),'summary':summary,'pairs':pairs,'note':'Post-hoc failure-focused sensitivity analysis, not full positive-case review or final answer accuracy. No production changes. Expanded evidence can include wrong aliases or unverified scopes explicitly reviewed from SQL. No human review fields written.'}
(out/'audit_summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False,indent=2))
