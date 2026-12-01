import pandas as pd, zipfile,json
from pathlib import Path
from functools import lru_cache
from decimal import Decimal
import argparse
ap=argparse.ArgumentParser(); ap.add_argument("archive",type=Path,help="original Olist CSV zip"); ap.add_argument("--output",type=Path,required=True,help="write a NEW reference file, do not overwrite frozen gold"); args=ap.parse_args()
if args.output.exists(): raise SystemExit("Output already exists; refusing overwrite")
with zipfile.ZipFile(args.archive) as z:
    def read(n,cols):return pd.read_csv(z.open(n),usecols=cols)
    o=read('olist_orders_dataset.csv',['order_id','customer_id','order_status','order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date']); c=read('olist_customers_dataset.csv',['customer_id','customer_unique_id','customer_state']); i=read('olist_order_items_dataset.csv',['order_id','product_id','price']); p=read('olist_products_dataset.csv',['product_id','product_category_name']); t=read('product_category_name_translation.csv',['product_category_name','product_category_name_english']); r=read('olist_order_reviews_dataset.csv',['order_id','review_score'])
o=o.merge(c,on='customer_id',validate='one_to_one'); o['delivered']=o.order_status=='delivered'; first=o[o.delivered].groupby('customer_unique_id').order_purchase_timestamp.min(); o['first']=o.customer_unique_id.map(first); o['valid']=o.delivered&o.order_delivered_customer_date.notna()&o.order_estimated_delivery_date.notna()&(o.order_delivered_customer_date>=o.order_purchase_timestamp); o['late']=o.valid&(o.order_delivered_customer_date.str[:10]>o.order_estimated_delivery_date.str[:10]); i=i.merge(p,on='product_id',validate='many_to_one').merge(t,on='product_category_name',how='left',validate='many_to_one'); i['category']=i.product_category_name_english.fillna(i.product_category_name).fillna('unknown'); i['cents']=(i.price*100).round().astype('int64'); r=r[r.review_score.between(1,5)]; metrics=['sales_amount','total_orders','average_order_value','purchasing_users','repeat_rate','late_delivery_rate','average_review_score']; dims=['state','category','user_segment']
@lru_cache(None)
def agg(start,end,dim):
    begin=start+'-01'; finish=(pd.Timestamp(end+'-01')+pd.offsets.MonthBegin(1)).strftime('%Y-%m-%d'); s=o[(o.order_purchase_timestamp>=begin)&(o.order_purchase_timestamp<finish)].copy()
    si=i[i.order_id.isin(s.order_id)]; rev=r[r.order_id.isin(s.order_id)]
    if dim=='category':
        groups=si.groupby(['order_id','category']).cents.sum().reset_index().rename(columns={'category':'dim'}); missing=s.loc[~s.order_id.isin(groups.order_id),['order_id']].assign(dim='no_item',cents=0); groups=pd.concat([groups,missing],ignore_index=True); groups['has_item']=groups.dim!='no_item'
    else:
        if dim=='platform': s['dim']='all'
        elif dim=='state': s['dim']=s.customer_state.fillna('unknown')
        else: s['dim']=s['first'].lt(begin).map({True:'returning_at_start',False:'no_prior_purchase_at_start'})
        groups=s[['order_id','dim']].merge(si.groupby('order_id').cents.sum().reset_index(),on='order_id',how='left'); groups['has_item']=groups.cents.notna(); groups['cents']=groups.cents.fillna(0)
    rows=groups.merge(s[['order_id','customer_unique_id','delivered','valid','late']],on='order_id'); results={}
    for g,x in rows.groupby('dim'):
        d=x[x.delivered]; users=d.groupby('customer_unique_id').size(); n_sales=int(d.has_item.sum()); cents=int(d.cents.sum()); rn=rev[rev.order_id.isin(x.order_id)].review_score; n_valid=int(x.valid.sum()); un=len(users)
        val={'sales_amount':cents/100,'total_orders':len(x),'average_order_value':cents/100/n_sales if n_sales else None,'purchasing_users':un,'repeat_rate':100*int((users>=2).sum())/un if un else None,'late_delivery_rate':100*int(x.late.sum())/n_valid if n_valid else None,'average_review_score':float(rn.mean()) if len(rn) else None}
        den={'sales_amount':len(x),'total_orders':len(x),'average_order_value':n_sales,'purchasing_users':len(x),'repeat_rate':un,'late_delivery_rate':n_valid,'average_review_score':len(rn)}
        results[g]=(val,den)
    return results
pairs=[('2018-01','2018-03','2018-04','2018-06'),('2018-05','2018-05','2018-06','2018-06'),('2018-06','2018-06','2018-07','2018-07'),('2018-07','2018-07','2018-08','2018-08'),('2017-01','2017-03','2017-04','2017-06'),('2017-04','2017-06','2017-07','2017-09'),('2017-07','2017-09','2017-10','2017-12'),('2017-10','2017-12','2018-01','2018-03'),('2017-11','2017-11','2017-12','2017-12'),('2018-01','2018-01','2018-02','2018-02'),('2017-01','2017-06','2018-01','2018-06'),('2017-04','2017-04','2018-04','2018-04')]
def change(m,g,old,new):
    add=m in ('sales_amount','total_orders','purchasing_users'); b,bn=(old[g][0][m],old[g][1][m]) if g in old else (0 if add else None,0); c,cn=(new[g][0][m],new[g][1][m]) if g in new else (0 if add else None,0); delta=c-b if b is not None and c is not None else None; rel=delta/b*100 if delta is not None and b else None
    return {'dimension_value':g,'metric':m,'base':b,'current':c,'delta':delta,'relative_pct':rel,'base_n':bn,'current_n':cn}
all_cases=[]
for ix,(a,b,c,d) in enumerate(pairs,1):
    old,new=agg(a,b,'platform'),agg(c,d,'platform'); vals=[change(m,'all',old,new) for m in metrics]; bad=[r for r in vals if r['relative_pct'] is not None and (r['relative_pct']>0 if r['metric']=='late_delivery_rate' else r['relative_pct']<0)]; priority=[r['metric'] for r in sorted(bad,key=lambda r:(-abs(r['relative_pct']),r['metric']))[:3]]
    gold=[]
    for dim in dims:
        old,new=agg(a,b,dim),agg(c,d,dim)
        for m in priority:
            rows=[change(m,g,old,new) for g in sorted(set(old)|set(new))]; sign=1 if m=='late_delivery_rate' else -1; eligible=[r for r in rows if r['delta'] is not None and (m in ('sales_amount','total_orders','purchasing_users') or min(r['base_n'],r['current_n'])>=30)]; top=sorted([r for r in eligible if sign*r['delta']>0],key=lambda r:(-sign*r['delta'],r['dimension_value']))[:5]; gold.append({'metric':m,'dimension':dim,'top_adverse':top,'all_rows':rows,'eligible_groups':len(eligible),'excluded_groups':len(rows)-len(eligible)})
    all_cases.append({'id':f'A{ix:02d}','split':'dev' if ix<=6 else 'holdout','periods':[[a,b],[c,d]],'question':f'全面诊断平台{c}至{d}的经营情况，与{a}至{b}相比，比较七项核心指标，识别最多三个不利变化重点并分析地区、品类、用户群体，提出证据支持的待验证建议。','gold_metrics':vals,'priority':priority,'gold_drill':gold}); print(ix,priority)
args.output.write_text(json.dumps(all_cases,ensure_ascii=False,indent=1,allow_nan=False),encoding='utf8')
