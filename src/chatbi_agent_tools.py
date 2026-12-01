"""Fixed, parameterized analytics tools for the V5 agent (MySQL 8)."""
from decimal import Decimal
from . import chatbi_analytics as a

METRICS = {'sales_amount':'商品销售额','total_orders':'总订单量','average_order_value':'客单价','purchasing_users':'购买用户数','repeat_rate':'复购率','late_delivery_rate':'配送超时率','average_review_score':'平均评分'}
DIMS={'state':'客户所在州','category':'商品品类','user_segment':'期初用户分层'}
RATES={'repeat_rate','late_delivery_rate'}
COUNTS={'total_orders','purchasing_users'}
NOTES={'state':'州按订单客户地址归属；跨州消费者可能重复，州用户数不可相加。','category':'品类销售额仅为该品类商品金额；订单、用户、复购、配送和评价按包含该品类的订单归属，跨品类订单可能重复；品类客单价是该品类金额/含该品类的已送达订单数。非商品级评价。无明细订单单列。','user_segment':'按该期间开始前是否已有已送达订单分组：老客/期初无历史购买记录；含未成交订单；历史仅限数据快照。两期动态分层，不是固定用户队列。','platform':'复购率为期间内至少两笔已送达订单的独立消费者比例；总订单量含全部状态；配送超时率按有效实际/预计自然日；评分按有效评价关联记录、全部订单状态。时间均为下单时间。'}

def sql_for(dim):
    if dim not in ('platform',*DIMS): raise ValueError('未知维度')
    scope='''SELECT o.order_id,o.order_status,o.order_purchase_timestamp,o.order_delivered_customer_date,o.order_estimated_delivery_date,c.customer_unique_id,c.customer_state FROM orders o LEFT JOIN customers c ON c.customer_id=o.customer_id WHERE o.order_purchase_timestamp >= %s AND o.order_purchase_timestamp < %s'''
    # one row per order x dimension; aggregate items before combining reviews or users.
    if dim=='category':
        member="""SELECT s.order_id, CASE WHEN i.order_id IS NULL THEN 'no_item' ELSE COALESCE(t.product_category_name_english,p.product_category_name,'unknown') END AS dim, SUM(COALESCE(i.price,0)) AS amount, COUNT(i.order_id) AS item_n FROM scoped_orders s LEFT JOIN order_items i ON i.order_id=s.order_id LEFT JOIN products p ON p.product_id=i.product_id LEFT JOIN category_translation t ON t.product_category_name=p.product_category_name GROUP BY s.order_id, CASE WHEN i.order_id IS NULL THEN 'no_item' ELSE COALESCE(t.product_category_name_english,p.product_category_name,'unknown') END"""
    else:
        expr={'platform':"'all'",'state':"COALESCE(s.customer_state,'unknown')",'user_segment':"CASE WHEN f.first_purchase < %s THEN 'returning_at_start' ELSE 'no_prior_purchase_at_start' END"}[dim]
        hist=" LEFT JOIN (SELECT c.customer_unique_id,MIN(o.order_purchase_timestamp) AS first_purchase FROM orders o JOIN customers c ON o.customer_id=c.customer_id WHERE o.order_status='delivered' GROUP BY c.customer_unique_id) f ON s.customer_unique_id=f.customer_unique_id" if dim=='user_segment' else ''
        member=f"SELECT s.order_id,{expr} AS dim,COALESCE(i.amount,0) AS amount,COALESCE(i.item_n,0) AS item_n FROM scoped_orders s LEFT JOIN (SELECT i.order_id,SUM(i.price) AS amount,COUNT(*) AS item_n FROM order_items i JOIN scoped_orders ss ON ss.order_id=i.order_id GROUP BY i.order_id) i ON i.order_id=s.order_id{hist}"
    valid="s.order_status='delivered' AND s.order_delivered_customer_date IS NOT NULL AND s.order_delivered_customer_date>=s.order_purchase_timestamp AND s.order_estimated_delivery_date IS NOT NULL"
    return f'''WITH scoped_orders AS ({scope}), order_dim AS ({member}),
    oa AS (SELECT m.dim,COUNT(*) AS total_orders,
    SUM(CASE WHEN s.order_status='delivered' THEN m.amount ELSE 0 END) AS sales_amount,
    SUM(CASE WHEN s.order_status='delivered' AND m.item_n>0 THEN 1 ELSE 0 END) AS sales_orders,
    SUM(CASE WHEN {valid} THEN 1 ELSE 0 END) AS valid_delivery_n,
    SUM(CASE WHEN {valid} AND DATE(s.order_delivered_customer_date)>DATE(s.order_estimated_delivery_date) THEN 1 ELSE 0 END) AS late_n
    FROM order_dim m JOIN scoped_orders s ON m.order_id=s.order_id GROUP BY m.dim),
    u AS (SELECT m.dim,s.customer_unique_id,COUNT(*) AS n FROM order_dim m JOIN scoped_orders s ON m.order_id=s.order_id WHERE s.order_status='delivered' AND s.customer_unique_id IS NOT NULL GROUP BY m.dim,s.customer_unique_id),
    ua AS (SELECT dim,COUNT(*) AS purchasing_users,SUM(CASE WHEN n>=2 THEN 1 ELSE 0 END) AS repeat_users FROM u GROUP BY dim),
    ra AS (SELECT m.dim,COUNT(*) AS review_n,SUM(r.review_score) AS score_sum FROM order_dim m JOIN order_reviews r ON m.order_id=r.order_id WHERE r.review_score BETWEEN 1 AND 5 GROUP BY m.dim)
    SELECT oa.*,COALESCE(ua.purchasing_users,0) AS purchasing_users,COALESCE(ua.repeat_users,0) AS repeat_users,COALESCE(ra.review_n,0) AS review_n,COALESCE(ra.score_sum,0) AS score_sum FROM oa LEFT JOIN ua ON oa.dim=ua.dim LEFT JOIN ra ON oa.dim=ra.dim ORDER BY oa.dim'''

def ratio(n,d,mult=1): return a.dec(n)*mult/a.dec(d) if d else None

def normalize(r):
    r=dict(r)
    r['sales_amount']=a.money(r['sales_amount'])
    for k in ('total_orders','sales_orders','valid_delivery_n','late_n','purchasing_users','repeat_users','review_n','score_sum'): r[k]=int(r[k] or 0)
    r.update(average_order_value=ratio(r['sales_amount'],r['sales_orders']),repeat_rate=ratio(r['repeat_users'],r['purchasing_users'],100),late_delivery_rate=ratio(r['late_n'],r['valid_delivery_n'],100),average_review_score=ratio(r['score_sum'],r['review_n']))
    return r

def get_rows(read,dim,start,end):
    b=a.bounds(start,end); params=b+(b[0],) if dim=='user_segment' else b
    return [normalize(r) for r in read(sql_for(dim),params)]

def denominator(r,m):
    if not r: return 0
    return r[{'average_order_value':'sales_orders','repeat_rate':'purchasing_users','late_delivery_rate':'valid_delivery_n','average_review_score':'review_n'}.get(m,'total_orders')]

def compare_value(m,b,c):
    # absent groups have zero additive amounts/counts; ratios undefined.
    old=b.get(m) if b else (Decimal(0) if m=='sales_amount' or m in COUNTS else None)
    new=c.get(m) if c else (Decimal(0) if m=='sales_amount' or m in COUNTS else None)
    diff=a.dec(new)-a.dec(old) if old is not None and new is not None else None
    rel=diff/a.dec(old)*100 if diff is not None and old!=0 else None
    return dict(metric=m,base=old,current=new,delta=diff,relative_pct=rel,base_n=denominator(b,m),current_n=denominator(c,m))

def priority(rows):
    # Relative unfavorable change is an explicit heuristic, not economic impact or significance.
    ranked=[]
    for r in rows:
        if r['relative_pct'] is None: continue
        score=r['relative_pct'] if r['metric']=='late_delivery_rate' else -r['relative_pct']
        if score>0: ranked.append({**r,'priority_score':score})
    return sorted(ranked,key=lambda r:(-r['priority_score'],r['metric']))[:3]

class Analytics:
    def __init__(self,read,base_start,base_end,current_start,current_end):
        a.bounds(base_start,base_end); a.bounds(current_start,current_end)
        if base_end>=current_start: raise ValueError('两个时期必须不重叠且基准期在前')
        def months(s,e): return a.MONTHS.index(e)-a.MONTHS.index(s)+1
        if months(base_start,base_end)!=months(current_start,current_end): raise ValueError('两个时期必须包含相同数量的完整月')
        self.read=read; self.periods=((base_start,base_end),(current_start,current_end)); self.cache={}
    def rows(self,dim):
        if dim not in self.cache:
            self.cache[dim]=tuple(get_rows(self.read,dim,*p) for p in self.periods)
        return self.cache[dim]
    def compare(self):
        b,c=self.rows('platform')
        if not b or not c: raise ValueError('所选期间无订单记录')
        rows=[compare_value(m,b[0],c[0]) for m in METRICS]
        return {'periods':self.periods,'metrics':rows,'priority_issues':priority(rows),'priority_rule':'按不利相对变化幅度排序（下降为不利，超时率上升为不利）；仅筛选候选关注项，非因果/显著性判断。少于3项不强行补足。','note':NOTES['platform']}
    def drill(self,metric,dimension):
        if metric not in METRICS or dimension not in DIMS: raise ValueError('未知指标或维度')
        b,c=self.rows(dimension); old={r['dim']:r for r in b}; new={r['dim']:r for r in c}
        rows=[{'dimension_value':k,**compare_value(metric,old.get(k),new.get(k))} for k in sorted(old.keys()|new.keys())]
        ratio_metric=metric not in COUNTS and metric!='sales_amount'
        eligible=[r for r in rows if r['delta'] is not None and (not ratio_metric or min(r['base_n'],r['current_n'])>=30)]
        sign=1 if metric=='late_delivery_rate' else -1
        adverse=sorted([r for r in eligible if sign*r['delta']>0],key=lambda r:(-sign*r['delta'],r['dimension_value']))
        # Sales contributions must reconcile; other overlapping dimensions/rates not summed.
        residual=None
        if metric=='sales_amount':
            x=self.compare()['metrics'][0]['delta']; residual=x-sum((r['delta'] for r in rows),Decimal(0))
            if residual!=0: raise ValueError('销售额维度变化未对账')
        return {'metric':metric,'dimension':dimension,'top_adverse':adverse[:5],'eligible_groups':len(eligible),'excluded_groups':len(rows)-len(eligible),'all_rows':rows,'sales_residual':residual,'note':NOTES[dimension]+' 比率/均值两期分母均至少30才参与不利变化排名；按变化金额/数量/百分点或评分差排序，不是因果贡献。'}
    def decomposition(self):
        b,c=self.rows('platform'); d=a.decompose(b[0],c[0]); return {**d,'note':'N为有商品明细的已送达订单数；P为未舍入客单价；对称拆解非因果。'}
