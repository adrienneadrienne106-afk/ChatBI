"""Offline tests. Optional --archive path/to/archive.zip checks the original Olist CSVs."""
import argparse, sqlite3, sys, zipfile
from pathlib import Path
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import chatbi_analytics as a

def reader(conn):
    conn.row_factory=sqlite3.Row
    return lambda sql,p:[dict(r) for r in conn.execute(sql.replace('%s','?'),p)]

def check(read):
    d=a.dashboard(read,'2018-05','2018-06'); x=a.compare(read,'2018-05','2018-06'); de=x['decomposition']
    assert sum(r['sales_amount'] for r in d['monthly'])==d['kpi']['sales_amount']
    assert sum(r['total_orders'] for r in d['monthly'])==d['kpi']['total_orders']
    assert sum(r['sales_orders'] for r in d['monthly'])==d['kpi']['sales_orders']
    assert de['order_effect']+de['aov_effect']==de['delta'] and de['residual']==0
    for dim,v in x['dimensions'].items():
        assert v['residual']==0 and v['net']==de['delta'],dim
        assert v['gains']-v['losses']==v['net']
    assert a.decompose({'sales_amount':0,'sales_orders':0},{'sales_amount':10,'sales_orders':1})['order_effect'] is None
    assert a.next_month('2017-12')=='2018-01-01'
    assert a.rate(1,0) is None
    try: a.bounds('2018-09','2018-09'); raise AssertionError('invalid month accepted')
    except ValueError: pass
    print('PASS: 时间边界、指标加总、对称拆解、维度贡献、零分母检查')
    print('基准月',x['base']); print('分析月',x['current']); print('拆解',de)
    return d,x

def synthetic():
    conn=sqlite3.connect(':memory:')
    conn.executescript('''CREATE TABLE orders(order_id TEXT,customer_id TEXT,order_status TEXT,order_purchase_timestamp TEXT);
CREATE TABLE customers(customer_id TEXT,customer_unique_id TEXT,customer_state TEXT);
CREATE TABLE order_items(order_id TEXT,product_id TEXT,price NUMERIC);
CREATE TABLE products(product_id TEXT,product_category_name TEXT);
CREATE TABLE category_translation(product_category_name TEXT,product_category_name_english TEXT);
INSERT INTO customers VALUES ('c1','u1','SP'),('c2','u1','RJ'),('c3','u2','SP'),('c4','u3','RJ'),('c5','u3','SP');
INSERT INTO orders VALUES ('o1','c1','delivered','2018-05-01'),('o2','c2','delivered','2018-05-31 23:59:59'),('o3','c3','canceled','2018-05-10'),('o4','c4','delivered','2018-06-01'),('o5','c5','delivered','2018-06-12'),('o6','c4','delivered','2018-07-01');
INSERT INTO products VALUES ('p1','cat1'),('p2',NULL),('p3','cat3');
INSERT INTO category_translation VALUES ('cat1','translated');
INSERT INTO order_items VALUES ('o1','p1',40),('o1','p2',60),('o2','p3',100),('o3','p1',999),('o4','p1',150),('o6','p1',999);
''')
    d,x=check(reader(conn))
    assert d['kpi']['sales_amount']==D(350) and d['kpi']['total_orders']==5 and d['kpi']['sales_orders']==3 and d['kpi']['purchasing_users']==2
    assert d['kpi']['delivered_orders']==4
    assert x['decomposition']['order_effect']==D(-125) and x['decomposition']['aov_effect']==D(75)
    assert set(r['dimension_value'] for r in x['dimensions']['category']['rows'])=={'translated','unknown','cat3'}
    assert a.monthly(reader(conn),'2018-04','2018-06')[0]['sales_amount'] is None
    print('PASS: 多商品订单、取消单排除、跨月用户去重、缺明细、缺品类、边界时刻、缺月')
    conn.close()

def real_archive(path):
    import pandas as pd
    conn=sqlite3.connect(':memory:')
    specs={'orders':('olist_orders_dataset.csv',['order_id','customer_id','order_status','order_purchase_timestamp']), 'customers':('olist_customers_dataset.csv',['customer_id','customer_unique_id','customer_state']), 'order_items':('olist_order_items_dataset.csv',['order_id','product_id','price']), 'products':('olist_products_dataset.csv',['product_id','product_category_name']), 'category_translation':('product_category_name_translation.csv',['product_category_name','product_category_name_english'])}
    frames={}
    with zipfile.ZipFile(path) as z:
        for name,(filename,cols) in specs.items():
            frames[name]=pd.read_csv(z.open(filename),usecols=cols); frames[name].to_sql(name,conn,index=False)
    for table,col in [('orders','order_id'),('order_items','order_id'),('customers','customer_id'),('products','product_id'),('category_translation','product_category_name')]: conn.execute(f'CREATE INDEX idx_{table} ON {table}({col})')
    d,x=check(reader(conn))
    o=frames['orders']; i=frames['order_items']; c=frames['customers']; p=frames['products']; t=frames['category_translation']
    j=o[o.order_status=='delivered'].merge(i,on='order_id',validate='one_to_many').merge(c,on='customer_id',validate='many_to_one').merge(p,on='product_id',how='left',validate='many_to_one').merge(t,on='product_category_name',how='left',validate='many_to_one')
    j['category']=j.product_category_name_english.fillna(j.product_category_name).fillna('unknown')
    j['month']=j.order_purchase_timestamp.str[:7]; j['cents']=(j.price*100).round().astype('int64')
    for m,k in [('2018-05','base'),('2018-06','current')]:
        z=j[j.month==m]; v=x[k]
        assert v['sales_amount']==D(int(z.cents.sum()))/100 and v['sales_orders']==z.order_id.nunique()
        assert v['purchasing_users']==o[(o.order_status=='delivered')&o.order_purchase_timestamp.str.startswith(m)].merge(c,on='customer_id').customer_unique_id.nunique()
        for dim,col in [('state','customer_state'),('category','category')]:
            expected={str(k):D(int(v))/100 for k,v in z.groupby(col).cents.sum().items()}
            actual={r['dimension_value']:r[k+'_sales' if k=='base' else 'current_sales'] for r in x['dimensions'][dim]['rows']}
            assert all(actual.get(k)==v for k,v in expected.items()),dim
    print('PASS: 原始Olist CSV，独立Pandas金额/订单数/用户数/地区与品类分组对照')
    for dim,v in x['dimensions'].items(): print(dim,'top loss',v['rows'][0],'top gain',v['rows'][-1])
    conn.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--archive'); args=parser.parse_args(); synthetic()
    if args.archive: real_archive(args.archive)
    print('V4 offline tests passed; live MySQL / Streamlit / DeepSeek still require local acceptance.')
