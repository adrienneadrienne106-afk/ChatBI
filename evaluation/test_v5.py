"""Offline fixture and mocked Function Calling loop; optional original Olist CSV check."""
import argparse,sqlite3,sys,zipfile,json
from pathlib import Path
from decimal import Decimal as D
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.chatbi_agent_tools import Analytics, METRICS, DIMS
from src.chatbi_agent import Agent


def reader(conn):
    conn.row_factory=sqlite3.Row
    return lambda sql,p:[dict(r) for r in conn.execute(sql.replace('%s','?'),p)]


def fixture():
    db=sqlite3.connect(':memory:')
    db.executescript('''CREATE TABLE orders(order_id TEXT,customer_id TEXT,order_status TEXT,order_purchase_timestamp TEXT,order_delivered_customer_date TEXT,order_estimated_delivery_date TEXT);
    CREATE TABLE customers(customer_id TEXT,customer_unique_id TEXT,customer_state TEXT);
    CREATE TABLE order_items(order_id TEXT,product_id TEXT,price NUMERIC);
    CREATE TABLE products(product_id TEXT,product_category_name TEXT);
    CREATE TABLE category_translation(product_category_name TEXT,product_category_name_english TEXT);
    CREATE TABLE order_reviews(order_id TEXT,review_score INTEGER);
    INSERT INTO customers VALUES ('c0','u1','SP'),('c1','u1','SP'),('c2','u1','RJ'),('c3','u2','SP'),('c4','u3','RJ'),('c5','u4','SP');
    INSERT INTO orders VALUES ('o0','c0','delivered','2017-12-01','2017-12-03','2017-12-05'),('o1','c1','delivered','2018-01-01','2018-01-03 10:00:00','2018-01-03'),('o2','c2','delivered','2018-03-31 23:59:59','2018-04-05','2018-04-04'),('o3','c3','canceled','2018-03-01',NULL,NULL),('o4','c4','delivered','2018-04-01','2018-04-03','2018-04-02'),('o5','c5','delivered','2018-05-01','2018-04-30','2018-05-04');
    INSERT INTO order_items VALUES ('o0','p1',10),('o1','p1',30),('o1','p1',20),('o1','p2',50),('o2','p1',100),('o3','p1',999),('o4','p1',50);
    INSERT INTO products VALUES ('p1','cat1'),('p2','cat2');
    INSERT INTO category_translation VALUES ('cat1','translated');
    INSERT INTO order_reviews VALUES ('o1',5),('o1',3),('o2',4),('o3',2),('o4',1),('o5',9);''')
    return db


def test_agent(engine):
    def call(id,name,args): return NS(id=id,function=NS(name=name,arguments=json.dumps(args)))
    def response(calls=(),text='',reason=None): return NS(choices=[NS(finish_reason=reason or ('tool_calls' if calls else 'stop'),message=NS(tool_calls=list(calls),content=text))],usage=NS(prompt_tokens=10,completion_tokens=10))
    class Mock:
        def __init__(self,fail=False): self.i=0; self.fail=fail; self.chat=NS(completions=NS(create=self.create))
        def create(self,**kw):
            self.i+=1; assert kw['extra_body']['thinking']['type']=='disabled'
            if self.i==1: return response([call('a','compare_metrics',{})])
            if self.fail: return response(text='截断',reason='length')
            if self.i==2:
                assert kw['messages'][-1]['role']=='tool' and kw['messages'][-1]['tool_call_id']=='a'
                evidence=json.loads(kw['messages'][-1]['content']); metrics=[r['metric'] for r in evidence['priority_issues']]
                calls=[call(f'x{i}{j}','drilldown',{'metric':m,'dimension':d}) for i,m in enumerate(metrics) for j,d in enumerate(DIMS)]
                return response(calls+[call('dec','decompose_sales',{})])
            return response(text='基于指标比较[E01]和下钻证据[E02]，此处为模拟报告。')
    out=Agent(engine,Mock()).run('test'); assert out['status']=='success',out
    assert out['api_calls']==3 and not out['coverage_missing']
    assert all(r['status']=='success' for r in out['trace'])
    assert Agent(engine,Mock(True)).run('test')['status']=='partial'
    print('PASS: 模拟模型读取指标后动态下钻、工具消息ID、覆盖校验、截断保留证据')


def synthetic():
    db=fixture(); engine=Analytics(reader(db),'2018-01','2018-03','2018-04','2018-06')
    b,c=[r[0] for r in engine.rows('platform')]
    assert b['sales_amount']==D(200) and c['sales_amount']==D(50)
    assert b['total_orders']==3 and c['total_orders']==2
    assert b['sales_orders']==2 and c['sales_orders']==1
    assert b['purchasing_users']==1 and b['repeat_rate']==100 and c['purchasing_users']==2 and c['repeat_rate']==0
    assert b['valid_delivery_n']==2 and b['late_delivery_rate']==50 and c['valid_delivery_n']==1 and c['late_delivery_rate']==100
    assert b['review_n']==4 and b['average_review_score']==D('3.5') and c['review_n']==1
    for dim in DIMS: assert engine.drill('sales_amount',dim)['sales_residual']==0
    assert engine.drill('late_delivery_rate','state')['eligible_groups']==0
    seg=engine.rows('user_segment')[0]; assert next(r for r in seg if r['dim']=='returning_at_start')['sales_amount']==200
    d=engine.decomposition(); assert d['residual']==0 and d['order_effect']+d['aov_effect']==d['delta']
    try: engine.drill('sales_amount','state; DROP TABLE orders'); raise AssertionError('bad dimension')
    except ValueError: pass
    try: Analytics(reader(db),'2018-01','2018-03','2018-03','2018-05'); raise AssertionError('overlap accepted')
    except ValueError: pass
    print('PASS: 7项指标、去重粒度、同日送达、异常日期、无明细、用户分层、三维金额对账、参数白名单、零/小分母')
    test_agent(engine); db.close()


def real(path):
    import pandas as pd
    db=sqlite3.connect(':memory:'); specs={'orders':('olist_orders_dataset.csv',['order_id','customer_id','order_status','order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date']), 'customers':('olist_customers_dataset.csv',['customer_id','customer_unique_id','customer_state']), 'order_items':('olist_order_items_dataset.csv',['order_id','product_id','price']), 'products':('olist_products_dataset.csv',['product_id','product_category_name']), 'category_translation':('product_category_name_translation.csv',['product_category_name','product_category_name_english']), 'order_reviews':('olist_order_reviews_dataset.csv',['order_id','review_score'])}
    f={}
    with zipfile.ZipFile(path) as z:
        for name,(filename,cols) in specs.items():
            f[name]=pd.read_csv(z.open(filename),usecols=cols); f[name].to_sql(name,db,index=False)
    for table,col in [('orders','order_id'),('orders','order_purchase_timestamp'),('order_items','order_id'),('customers','customer_id'),('products','product_id'),('category_translation','product_category_name'),('order_reviews','order_id')]: db.execute(f'CREATE INDEX idx_{table}_{col} ON {table}({col})')
    engine=Analytics(reader(db),'2018-01','2018-03','2018-04','2018-06'); b,c=[x[0] for x in engine.rows('platform')]
    o=f['orders']; cs=f['customers']; items=f['order_items']; rev=f['order_reviews']
    for start,end,r in [('2018-01-01','2018-04-01',b),('2018-04-01','2018-07-01',c)]:
        os=o[(o.order_purchase_timestamp>=start)&(o.order_purchase_timestamp<end)]; dl=os[os.order_status=='delivered']; ids=dl.merge(cs,on='customer_id').groupby('customer_unique_id').size(); it=dl[['order_id']].merge(items,on='order_id'); v=dl[dl.order_delivered_customer_date.notna()&dl.order_estimated_delivery_date.notna()&(dl.order_delivered_customer_date>=dl.order_purchase_timestamp)]; re=rev[rev.review_score.between(1,5)&rev.order_id.isin(os.order_id)]
        assert r['total_orders']==len(os) and r['sales_amount']==D(int((it.price*100).round().sum()))/100 and r['sales_orders']==it.order_id.nunique()
        assert r['purchasing_users']==len(ids) and r['repeat_users']==int((ids>=2).sum())
        assert r['valid_delivery_n']==len(v) and r['late_n']==int((v.order_delivered_customer_date.str[:10]>v.order_estimated_delivery_date.str[:10]).sum())
        assert r['review_n']==len(re) and r['score_sum']==int(re.review_score.sum())
    for dim in DIMS:
        assert engine.drill('sales_amount',dim)['sales_residual']==0
        if dim!='category':
            for rows,plat in zip(engine.rows(dim),(b,c)):
                for key in ('total_orders','sales_orders','review_n','score_sum','late_n','valid_delivery_n'): assert sum(r[key] for r in rows)==plat[key],(dim,key)
    print('PASS: 原始Olist CSV，七项指标独立Pandas核对，地区/品类/用户金额对账')
    for r in engine.compare()['metrics']: print(r['metric'],r['base'],r['current'],r['delta'])
    print('priority:',[r['metric'] for r in engine.compare()['priority_issues']]); print('decomposition:',engine.decomposition())
    test_agent(engine); db.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--archive'); args=parser.parse_args(); synthetic()
    if args.archive: real(args.archive)
    print('V5 offline tests passed. Real MySQL/DeepSeek/Streamlit still need local acceptance.')
