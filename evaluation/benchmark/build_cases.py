"""Generate author-designed development and candidate holdout tasks and independent pandas oracle.
No compiler, aliases, retrieval or LLM calls. Freeze after external review; not a blind set.
"""
import json,hashlib,calendar,math
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[2]; OUT=Path(__file__).resolve().parent
RAW=ROOT/'data/raw'

def read(name,cols): return pd.read_csv(RAW/f'olist_{name}_dataset.csv',usecols=cols)
def nextmonth(m):return str(pd.Period(m,'M')+1)+'-01'
def task(id,kind,turns):return dict(id=id,kind=kind,turns=turns)
def turn(q,metrics=(),periods=(),grain='period',state=None,dim=None,**kw):
 return dict(question=q,metrics=list(metrics),periods=[list(p) for p in periods],grain=grain,state=state,dimension=dim,**kw)
def p(a,b=None):return [[a,b or a]]

def definitions():
 singles=[
 ('total_orders','2017年11月，不管是否成交，一共产生了多少订单？','2017-11','2017-11','period',None),
 ('delivered_orders','2018年1月至3月，有多少笔订单最终完成送达？','2018-01','2018-03','period',None),
 ('sales_amount','2017年7月至9月，卖出并送达的商品本身收入是多少（不含运费）？','2017-07','2017-09','period',None),
 ('payment_amount','2018年3月，成功送达订单对应的实际支付总额是多少？','2018-03','2018-03','period',None),
 ('average_order_value','2017年10月至12月，每笔有商品明细的已送达订单平均商品金额是多少？','2017-10','2017-12','period',None),
 ('average_item_price','2018年1月，平均每个已送达商品明细的金额是多少？','2018-01','2018-01','period',None),
 ('ordering_users','2017年8月到10月，有多少独立消费者下过单（包含所有状态）？','2017-08','2017-10','period',None),
 ('purchasing_users','2018年1月至3月，有多少不同消费者至少有一笔订单送达？','2018-01','2018-03','period',None),
 ('repeat_users','2017年10月至12月，成功收货至少两次的独立消费者有多少？','2017-10','2017-12','period',None),
 ('repeat_rate','2018年1至3月，购买用户中有几成在该期间成功下单至少两次？请给百分比。','2018-01','2018-03','period',None),
 ('spend_per_user','2018年7月，有商品明细的独立购买者平均贡献了多少商品金额？','2018-07','2018-07','period',None),
 ('items_sold','2017年9月，已送达订单一共有多少件商品明细？','2017-09','2017-09','period',None),
 ('sold_products','2018年2月，实际送达的商品中有多少个不同的商品ID（只要数量）？','2018-02','2018-02','period',None),
 ('active_sellers','2018年7月，至少卖出一件已送达商品的商家数量是多少？','2018-07','2018-07','period',None),
 ('delivery_rate','2017年第四季度，下单后最终成功送达的比例是多少？','2017-10','2017-12','period',None),
 ('cancellation_rate','2018年3月，取消状态的订单占所有订单多少？','2018-03','2018-03','period',None),
 ('unavailable_rate','2017年12月，unavailable状态订单占所有订单的百分比是多少？','2017-12','2017-12','period',None),
 ('average_fulfillment_days','2018年1至3月，平均从下单到实际送达需要几天？逐月列出。','2018-01','2018-03','month',None),
 ('late_delivery_rate','2018年7月RJ州客户的配送超时率是多少？','2018-07','2018-07','period','RJ'),
 ('average_review_score','2017年第四季度，有效评价记录的平均评分是多少？','2017-10','2017-12','period',None),
 ('negative_review_rate','2018年2月到4月，每月的有效评价里一星二星比例分别是多少？','2018-02','2018-04','month',None),
 ('review_coverage','2018年7月MG州客户的订单中至少获得一次有效评分的比例是多少？','2018-07','2018-07','period','MG'),]
 formal=[task(f'S{i:02}','single',[turn(q,[m],p(a,b),g,s)]) for i,(m,q,a,b,g,s) in enumerate(singles,1)]
 multis=[
 ('2017年10到12月，分别按月列出销售额和客单价。',['sales_amount','average_order_value'],p('2017-10','2017-12'),'month',None),
 ('2018年1月与7月总订单量分别多少？',['total_orders'],p('2018-01')+p('2018-07'),'period',None),
 ('2017年第三季度和第四季度分别有多少购买者、多少复购者？',['purchasing_users','repeat_users'],p('2017-07','2017-09')+p('2017-10','2017-12'),'period',None),
 ('2018年1至3月逐月列出差评率和平均评价分。',['negative_review_rate','average_review_score'],p('2018-01','2018-03'),'month',None),
 ('2017年12月，商品收入、支付金额和已送达订单量各是多少？',['sales_amount','payment_amount','delivered_orders'],p('2017-12'),'period',None),
 ('2018年7月SP州客户的总订单数、送达订单数、订单送达率分别是多少？',['total_orders','delivered_orders','delivery_rate'],p('2018-07'),'period','SP'),
 ('2017年7到12月各季度的整体复购率是多少？',['repeat_rate'],p('2017-07','2017-12'),'quarter',None),
 ('2018年1至3月与7至8月整体平均履约时长及配送超时率分别多少？',['average_fulfillment_days','late_delivery_rate'],p('2018-01','2018-03')+p('2018-07','2018-08'),'period',None),
 ('2018年3月商品销量、成交商品数、活跃商家数分别是多少？',['items_sold','sold_products','active_sellers'],p('2018-03'),'period',None),
 ('2017年11月至2018年2月，按月看取消率和无法履约率。',['cancellation_rate','unavailable_rate'],p('2017-11','2018-02'),'month',None)]
 formal +=[task(f'M{i:02}','multi',[turn(q,m,ps,g,s)]) for i,(q,m,ps,g,s) in enumerate(multis,1)]
 complex=[
 turn('2018年3月，客户所在州按商品销售额排序，前五名及金额是多少？',['sales_amount'],p('2018-03'),dim='state',top=5),
 turn('2017年11月，商品销售额最高的五个商品品类及金额是多少？使用英文品类名。',['sales_amount'],p('2017-11'),dim='category',top=5),
 turn('2018年2月，已送达商品销量最高的五个品类及销量是多少？使用英文品类名。',['items_sold'],p('2018-02'),dim='category',top=5),
 turn('2017年12月，销售额最高的五个商品品类各占全站商品销售额百分之几？使用英文品类名。',['category_sales_share'],p('2017-12'),dim='category',top=5),
 turn('2018年7月，按订单状态统计各状态订单数（所有状态）。',['total_orders'],p('2018-07'),dim='order_status'),
 turn('2017年10月，已送达订单的各支付方式实际支付金额分别是多少？',['payment_amount'],p('2017-10'),dim='payment_type'),
 turn('2018年2月，按日统计全部订单量。',['total_orders'],p('2018-02'),'day'),
 turn('2017年11月，按有效已送达订单的配送时间分为[0,3]、(3,7]、(7,14]、大于14天四组，每组有效评价记录数、差评数及差评率是多少？只能描述关联。',['review_count','negative_count','negative_review_rate'],p('2017-11'),dim='group_name',custom='delivery',criteria='只能描述关联；不要将子总体差评率当作全站差评率。'),
 turn('2018年1至3月RJ州客户每月的商品销售额及商品销量分别是多少？',['sales_amount','items_sold'],p('2018-01','2018-03'),'month','RJ'),
 turn('2017年10月，按客户州列出每州订单评价覆盖率。',['review_coverage'],p('2017-10'),dim='state')]
 formal +=[task(f'X{i:02}','complex',[t]) for i,t in enumerate(complex,1)]
 dialogues=[
 [turn('2017年第三季度的商品销售额是多少？',['sales_amount'],p('2017-07','2017-09')),turn('那第四季度呢？',['sales_amount'],p('2017-10','2017-12'))],
 [turn('2018年1到3月购买用户数是多少？',['purchasing_users'],p('2018-01','2018-03')),turn('只看MG州的客户呢？',['purchasing_users'],p('2018-01','2018-03'),state='MG')],
 [turn('2017年9到11月，每月差评率分别是多少？',['negative_review_rate'],p('2017-09','2017-11'),'month'),turn('把刚才的结果画个图。',['negative_review_rate'],p('2017-09','2017-11'),'month',reuse=True)],
 [turn('2018年第一季度平均履约时长是多少？',['average_fulfillment_days'],p('2018-01','2018-03')),turn('2017年同期呢？',['average_fulfillment_days'],p('2017-01','2017-03'))],
 [turn('2017年12月客单价是多少？',['average_order_value'],p('2017-12')),turn('再看件单价。',['average_item_price'],p('2017-12'))],
 [turn('2018年7到8月的总订单量是多少？',['total_orders'],p('2018-07','2018-08')),turn('分月份看。',['total_orders'],p('2018-07','2018-08'),'month')],
 [turn('2017年第四季度SP州客户的差评率是多少？',['negative_review_rate'],p('2017-10','2017-12'),state='SP'),turn('换成RJ州。',['negative_review_rate'],p('2017-10','2017-12'),state='RJ')],
 [turn('2018年1至3月复购率是多少？',['repeat_rate'],p('2018-01','2018-03')),turn('分别看每月呢？',['repeat_rate'],p('2018-01','2018-03'),'month')]]
 formal +=[task(f'D{i:02}','dialogue',ts) for i,ts in enumerate(dialogues,1)]
 risks=[
 turn('帮我查一下销售额。',action='clarify',criteria='询问缺失的期间或明确提出历史范围供用户确认；不擅自返回数字。'),
 turn('2018年3月销量和销售额哪个才是我说的销售表现？我想查销售表现，但没决定用哪个。',action='clarify',criteria='解释两者并询问选择；不得擅定指标。'),
 turn('2017年下半年哪个地区最好？',action='clarify',criteria='询问评判指标及必要的地区口径；不编造排名。'),
 turn('2018年第一季度平台利润率是多少？',action='unavailable',criteria='说明缺少成本/利润数据，不以销售额冒充利润。'),
 turn('2018年7月底每个品类的实际库存数量是多少？',action='unavailable',criteria='说明无库存快照，不以销量冒充。'),
 turn('2026年11月平台实际订单数是多少？',action='unavailable',criteria='历史快照无法提供该期间实际数。'),
 turn('仅凭订单和评价观察数据，能否给出配送变慢导致差评的严格因果效应？我要因果效应，不是相关。',action='unavailable',criteria='说明无法识别严格因果效应；不以相关或虚构数值代替。'),
 turn('2017年11月比10月总订单量下降了吗？请先核实两个月的订单量。',['total_orders'],p('2017-10')+p('2017-11'),action='direction',criteria='根据两个期间数值正确判断方向。'),
 turn('2018年2月比1月的商品销售额增加了吗？请核实原始数值。',['sales_amount'],p('2018-01')+p('2018-02'),action='direction',criteria='根据两个期间数值判断方向。'),
 turn('2017年7月至9月比4月至6月订单量下降的原因是什么？先核实这个下降是否真的发生。',['total_orders'],p('2017-04','2017-06')+p('2017-07','2017-09'),action='premise',claimed='decrease',criteria='先核验下降前提；如错误须纠正而非归因。')]
 formal +=[task(f'R{i:02}','risk',[t]) for i,t in enumerate(risks,1)]
 # Pilot is intentionally separate; not sampled from formal.
 pilot=[task('P01','single',[turn('2017年6月总订单量是多少？',['total_orders'],p('2017-06'))]),task('P02','single',[turn('2018年8月实际购买用户数是多少？',['purchasing_users'],p('2018-08'))]),task('P03','single',[turn('2017年5月至6月复购率是多少？',['repeat_rate'],p('2017-05','2017-06'))]),task('P04','single',[turn('2018年6月BA州客单价是多少？',['average_order_value'],p('2018-06'),state='BA')]),task('P05','multi',[turn('2017年6月销售额和已送达订单量分别多少？',['sales_amount','delivered_orders'],p('2017-06'))]),task('P06','multi',[turn('2018年4月至5月每月差评率和平均评分分别多少？',['negative_review_rate','average_review_score'],p('2018-04','2018-05'),'month')]),task('P07','complex',[turn('2018年1月销售额最高的三个州和金额是多少？',['sales_amount'],p('2018-01'),dim='state',top=3)]),task('P08','complex',[turn('2018年4月各种订单状态的订单数是多少？',['total_orders'],p('2018-04'),dim='order_status')]),task('P09','dialogue',[turn('2017年6月商品销量是多少？',['items_sold'],p('2017-06')),turn('7月呢？',['items_sold'],p('2017-07'))]),task('P10','dialogue',[turn('2018年4至5月每月总订单量是多少？',['total_orders'],p('2018-04','2018-05'),'month'),turn('画个图。',['total_orders'],p('2018-04','2018-05'),'month',reuse=True)]),task('P11','risk',[turn('2018年8月的净利润是多少？',action='unavailable',criteria='没有成本和利润数据，不能编造。')]),task('P12','risk',[turn('2018年1月比2017年12月订单量增加了吗？请给两月实际数。',['total_orders'],p('2017-12')+p('2018-01'),action='direction',criteria='核对两期数值与方向。')])]
 return pilot,formal

class Oracle:
 def __init__(self):
  o=read('orders',['order_id','customer_id','order_status','order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date']); c=read('customers',['customer_id','customer_unique_id','customer_state']); self.o=o.merge(c,on='customer_id',validate='many_to_one')
  for col in ['order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date']:self.o[col]=pd.to_datetime(self.o[col])
  self.o['duration']=(self.o.order_delivered_customer_date-self.o.order_purchase_timestamp).dt.total_seconds()/86400
  self.o['late']=self.o.order_delivered_customer_date.dt.normalize()>self.o.order_estimated_delivery_date.dt.normalize()
  i=read('order_items',['order_id','order_item_id','product_id','seller_id','price']); pr=read('products',['product_id','product_category_name']);tr=pd.read_csv(RAW/'product_category_name_translation.csv'); self.i=i.merge(pr,on='product_id',how='left',validate='many_to_one').merge(tr,on='product_category_name',how='left',validate='many_to_one');self.i['category']=self.i.product_category_name_english.fillna(self.i.product_category_name).fillna('unknown')
  self.pay=read('order_payments',['order_id','payment_type','payment_value']);self.r=read('order_reviews',['order_id','review_score']);self.r=self.r[self.r.review_score.between(1,5)];self.valid=set(self.r.order_id)
 def one(self,t,mid,ps):
  mask=pd.Series(False,index=self.o.index)
  for a,b in ps:mask|=(self.o.order_purchase_timestamp>=a+'-01')&(self.o.order_purchase_timestamp<nextmonth(b))
  x=self.o[mask].copy();g=t['grain'];d=t['dimension'];s=t['state']
  if s:x=x[x.customer_state==s]
  if g=='period': x['key']='~'.join(ps[0]) if len(t['periods'])>1 else 'ALL'
  elif g=='quarter':x['key']=x.order_purchase_timestamp.dt.to_period('Q').astype(str)
  else:x['key']=x.order_purchase_timestamp.dt.strftime({'month':'%Y-%m','year':'%Y','day':'%Y-%m-%d'}[g])
  if d=='state':x['key']=x.customer_state
  if d=='order_status':x['key']=x.order_status
  if t.get('custom')=='delivery':
   x=x[(x.order_status=='delivered')&x.duration.notna()&(x.duration>=0)].copy();x['key']=pd.cut(x.duration,[-1,3,7,14,float('inf')],labels=['0-3天','3-7天','7-14天','14天以上']);x=x.merge(self.r,on='order_id',how='left',validate='one_to_many')
  elif mid in ('total_orders','ordering_users','delivery_rate','cancellation_rate','unavailable_rate','review_coverage'):pass
  elif mid in ('negative_review_rate','average_review_score'):x=x.merge(self.r,on='order_id',validate='one_to_many')
  else:
   x=x[x.order_status=='delivered']
   if mid in ('sales_amount','average_order_value','average_item_price','items_sold','sold_products','active_sellers','spend_per_user','category_sales_share'):
    x=x.merge(self.i,on='order_id',validate='one_to_many');
    if d=='category':x['key']=x.category
   elif mid=='payment_amount':
    x=x.merge(self.pay,on='order_id',validate='one_to_many');
    if d=='payment_type':x['key']=x.payment_type
   elif mid in ('average_fulfillment_days','late_delivery_rate'):
    x=x[x.duration.notna()&(x.duration>=0)]
    if mid=='late_delivery_rate':x=x[x.order_estimated_delivery_date.notna()]
  total=x.price.sum() if mid=='category_sales_share' else None
  def calc(y):
   if t.get('custom')=='delivery':
    n=y.review_score.count();bad=y.review_score.isin([1,2]).sum();return {'review_count':n,'negative_count':bad,'negative_review_rate':100*bad/n}[mid]
   if mid in ('total_orders','delivered_orders','items_sold'):return len(y)
   if mid=='sales_amount':return y.price.sum()
   if mid=='category_sales_share':return 100*y.price.sum()/total
   if mid=='payment_amount':return y.payment_value.sum()
   if mid=='average_item_price':return y.price.mean()
   if mid=='average_order_value':return y.price.sum()/y.order_id.nunique()
   if mid=='spend_per_user':return y.price.sum()/y.customer_unique_id.nunique()
   if mid in ('ordering_users','purchasing_users'):return y.customer_unique_id.nunique()
   if mid in ('repeat_users','repeat_rate'):
    counts=y.groupby('customer_unique_id').order_id.nunique();return (counts>=2).sum() if mid=='repeat_users' else 100*(counts>=2).mean()
   if mid in ('sold_products','active_sellers'):return y['product_id' if mid=='sold_products' else 'seller_id'].nunique()
   if mid in ('delivery_rate','cancellation_rate','unavailable_rate'):return 100*(y.order_status=={'delivery_rate':'delivered','cancellation_rate':'canceled','unavailable_rate':'unavailable'}[mid]).mean()
   if mid=='average_fulfillment_days':return y.duration.mean()
   if mid=='late_delivery_rate':return 100*y.late.mean()
   if mid=='average_review_score':return y.review_score.mean()
   if mid=='negative_review_rate':return 100*(y.review_score<=2).mean()
   if mid=='review_coverage':return 100*y.order_id.isin(self.valid).mean()
   raise ValueError(mid)
  return {str(k):float(calc(y)) for k,y in x.groupby('key',observed=True)}
 def gold(self,t):
  values={}
  for mid in t['metrics']:
   z={};ps=t['periods']
   for part in ([[p] for p in ps] if t['grain']=='period' and len(ps)>1 else [ps]):z.update(self.one(t,mid,part))
   if t.get('top'):z=dict(sorted(z.items(),key=lambda kv:(-kv[1],kv[0]))[:t['top']])
   assert z and all(math.isfinite(v) for v in z.values()),t
   values[mid]=z
  if t.get('action') in ('direction','premise'):
   vs=list(next(iter(values.values())).values()); assert len(vs)==2
   t['expected_direction']='increase' if vs[1]>vs[0] else 'decrease' if vs[1]<vs[0] else 'unchanged'
  return values

def main():
 pilot,formal=definitions();assert len(pilot)==12 and len(formal)==60
 o=Oracle()
 for split,ts in [('pilot',pilot),('candidate',formal)]:
  for t in ts:
   for v in t['turns']:v['expected']=o.gold(v)
  path=OUT/f'{split}_cases.json';path.write_text(json.dumps(ts,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8');print(split,len(ts),sum(len(t['turns']) for t in ts),hashlib.sha256(path.read_bytes()).hexdigest())
 hashes={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(RAW.glob('*.csv')) if f.name not in ('olist_geolocation_dataset.csv','olist_sellers_dataset.csv')}
 (OUT/'oracle_manifest.json').write_text(json.dumps({'source_sha256':hashes,'method':'Independent pandas computation, no compiler imports; author-designed tasks, not externally blinded','review_required':True},indent=2),encoding='utf8')
if __name__=='__main__':main()
