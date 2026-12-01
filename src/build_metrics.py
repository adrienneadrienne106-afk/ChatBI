"""Build the Olist metric dictionary and SQL examples. Python 3.9+.
python src/build_metrics.py --verify  # optional live read-only SQL checks
"""
import argparse
import json
from pathlib import Path
from getpass import getpass
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
K = ROOT / 'knowledge'
M = []
O = 'FROM orders o'
I = O + ' JOIN order_items i ON o.order_id = i.order_id'
C = O + ' JOIN customers c ON o.customer_id = c.customer_id'
P = O + ' JOIN order_payments p ON o.order_id = p.order_id'
R = O + ' JOIN order_reviews r ON o.order_id = r.order_id'
D = "o.order_status = 'delivered'"
T = 'orders.order_purchase_timestamp'
REP = C + ' WHERE ' + D + ' GROUP BY c.customer_unique_id'
VALID_TIME = D + ' AND o.order_purchase_timestamp IS NOT NULL AND o.order_delivered_customer_date IS NOT NULL AND o.order_delivered_customer_date >= o.order_purchase_timestamp'
VALID_LATE = VALID_TIME + ' AND o.order_estimated_delivery_date IS NOT NULL'
CATEGORY = "COALESCE(t.product_category_name_english, p.product_category_name, 'unknown')"
CATFROM = I + ' JOIN products p ON i.product_id = p.product_id LEFT JOIN category_translation t ON p.product_category_name = t.product_category_name'

def add(mid, name, domain, definition, formula, tables, grain, scope, unit, sql, question, note='', dimensions=()):
    M.append(dict(metric_id=mid, label_zh=name, domain=domain, definition=definition,
                  formula=formula, source_tables=tables.split(','), grain=grain,
                  filters=scope, time_field=T, time_scope='全历史；有时间条件时按下单时间过滤，复购在所选期间内重新计算',
                  unit=unit, dimensions=list(dimensions), aliases=[name], sql=sql.strip(), example_question=question, note=note))

add('total_orders','总订单量','交易','全部状态的订单数量','COUNT(*)','orders','订单','全部订单','笔',f'SELECT COUNT(*) AS total_orders {O}','历史总订单量是多少？')
add('delivered_orders','已送达订单量','交易','状态为delivered的订单数','COUNT(*)','orders','订单',D,'笔',f'SELECT COUNT(*) AS delivered_orders {O} WHERE {D}','已送达订单有多少笔？')
add('sales_amount','商品销售额','交易','已送达订单商品明细金额之和，不含运费','SUM(price)','orders,order_items','商品明细',D,'BRL',f'SELECT SUM(i.price) AS sales_amount {I} WHERE {D}','已送达订单的商品销售额是多少？','不等于平台净收入或支付金额。')
add('payment_amount','支付金额','交易','已送达订单对应支付记录金额合计','SUM(payment_value)','orders,order_payments','支付记录',D,'BRL',f'SELECT SUM(p.payment_value) AS payment_amount {P} WHERE {D}','已送达订单对应的支付金额是多少？','支付金额可能含运费；不代表退款后净收入。若询问全部订单支付金额，需明确取消等状态的处理。')
add('average_order_value','客单价','交易','已送达订单中有商品明细的订单平均商品金额','商品销售额 / 有商品明细的已送达订单数','orders,order_items','订单（由明细汇总）',D,'BRL/笔',f'SELECT ROUND(SUM(i.price)/NULLIF(COUNT(DISTINCT i.order_id),0),2) AS average_order_value {I} WHERE {D}','已送达订单的平均客单价是多少？','本项目指订单均价；人均消费金额另有定义。')
add('average_item_price','件单价','交易','已送达订单的平均商品明细金额','SUM(price) / COUNT(*)','orders,order_items','商品明细',D,'BRL/件',f'SELECT ROUND(AVG(i.price),2) AS average_item_price {I} WHERE {D}','已送达商品平均件单价是多少？','明细行视作一件；金额字段不能为空，AVG忽略NULL。')
add('ordering_users','下单用户数','用户','至少有一笔订单的独立消费者数','COUNT(DISTINCT customer_unique_id)','orders,customers','消费者','全部订单','人',f'SELECT COUNT(DISTINCT c.customer_unique_id) AS ordering_users {C}','历史下单用户数是多少？')
add('purchasing_users','购买用户数','用户','至少有一笔已送达订单的独立消费者数','COUNT(DISTINCT customer_unique_id)','orders,customers','消费者',D,'人',f'SELECT COUNT(DISTINCT c.customer_unique_id) AS purchasing_users {C} WHERE {D}','历史购买用户数是多少？')
add('repeat_users','复购用户数','用户','期间内有至少两笔已送达订单的独立消费者数量','COUNT(消费者 WHERE 订单数>=2)','orders,customers','消费者',D,'人',f'SELECT COUNT(*) AS repeat_users FROM (SELECT c.customer_unique_id {REP} HAVING COUNT(DISTINCT o.order_id)>=2) u','历史复购用户有多少？','按customer_unique_id识别，不是按customer_id。')
add('repeat_rate','复购率','用户','复购用户占购买用户比例','复购用户数 / 购买用户数 * 100','orders,customers','消费者',D,'%',f'SELECT ROUND(100.0*SUM(CASE WHEN n>=2 THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0),2) AS repeat_rate FROM (SELECT c.customer_unique_id, COUNT(DISTINCT o.order_id) AS n {REP}) u','历史购买用户复购率是多少？','按同一统计期间内的已送达订单计数，不是跨期留存。')
add('spend_per_user','人均消费金额','用户','已送达商品金额除以有商品明细的独立购买用户数','商品销售额 / 对应独立购买用户数','orders,order_items,customers','消费者',D,'BRL/人',f'SELECT ROUND(SUM(i.price)/NULLIF(COUNT(DISTINCT c.customer_unique_id),0),2) AS spend_per_user {I} JOIN customers c ON o.customer_id=c.customer_id WHERE {D}','已送达商品的人均消费金额是多少？')
add('items_sold','商品销量','商品','已送达订单中的商品明细行数','COUNT(*)','orders,order_items','商品明细',D,'件',f'SELECT COUNT(*) AS items_sold {I} WHERE {D}','已送达商品销量是多少？','数据没有独立quantity字段，明细行按一件统计。')
add('sold_products','成交商品数','商品','至少出现在一个已送达订单中的不同商品ID数量','COUNT(DISTINCT product_id)','orders,order_items','商品',D,'个',f'SELECT COUNT(DISTINCT i.product_id) AS sold_products {I} WHERE {D}','有多少种商品发生已送达成交？','不是在售SKU数，数据没有在售状态。')
add('category_sales_share','品类销售额占比','商品','各品类已送达商品金额占全部已送达商品金额比例','品类销售额 / 全部商品销售额 * 100','orders,order_items,products,category_translation','品类',D,'%',f'''WITH cat AS (SELECT {CATEGORY} AS category, SUM(i.price) AS sales_amount {CATFROM} WHERE {D} GROUP BY {CATEGORY})
SELECT category, sales_amount, ROUND(100.0*sales_amount/NULLIF(SUM(sales_amount) OVER (),0),2) AS category_sales_share FROM cat ORDER BY sales_amount DESC, category''','各商品品类的销售额及占比是多少？','缺失品类归unknown，未翻译品类保留原名；分母为所有品类金额。',('category',))
add('active_sellers','活跃商家数','商家','有已送达商品明细的商家数','COUNT(DISTINCT seller_id)','orders,order_items','商家',D,'家',f'SELECT COUNT(DISTINCT i.seller_id) AS active_sellers {I} WHERE {D}','有已送达订单的活跃商家有多少？')
add('seller_sales','商家销售额','商家','每个商家对应的已送达商品金额','SUM(price) GROUP BY seller_id','orders,order_items','商家',D,'BRL',f'SELECT i.seller_id, SUM(i.price) AS seller_sales {I} WHERE {D} GROUP BY i.seller_id ORDER BY seller_sales DESC, i.seller_id','各商家的商品销售额排名如何？','不代表商家结算净收入。',('seller_id',))
add('seller_orders','商家订单量','商家','每个商家参与的已送达订单去重数量','COUNT(DISTINCT order_id) GROUP BY seller_id','orders,order_items','商家',D,'笔',f'SELECT i.seller_id, COUNT(DISTINCT i.order_id) AS seller_orders {I} WHERE {D} GROUP BY i.seller_id ORDER BY seller_orders DESC, i.seller_id','各商家的已送达订单量排名如何？','跨商家订单可能被多个商家计数；商家订单量之和不是全站订单量。',('seller_id',))
for mid,name,status,q in [('delivery_rate','订单送达率','delivered','订单送达率是多少？'),('cancellation_rate','订单取消率','canceled','订单取消率是多少？'),('unavailable_rate','无法履约率','unavailable','无法履约率是多少？')]:
    add(mid,name,'物流',f'状态为{status}的订单占全部订单的比例',f'{status}订单量 / 全部订单量 * 100','orders','订单','全部订单（分子按状态）','%',f"SELECT ROUND(100.0*SUM(CASE WHEN o.order_status='{status}' THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0),2) AS {mid} {O}",q,'反映历史数据快照状态，并非实时或最终履约概率。')
add('average_fulfillment_days','平均履约时长','物流','已送达且下单、送达时间有效的订单平均下单至送达天数','AVG(时间差秒数 / 86400)','orders','订单',VALID_TIME,'天',f'SELECT ROUND(AVG(TIMESTAMPDIFF(SECOND,o.order_purchase_timestamp,o.order_delivered_customer_date)/86400.0),2) AS average_fulfillment_days {O} WHERE {VALID_TIME}','平均下单至送达耗时多少天？','不将缺失时长填成0；只核对这两个端点的顺序。')
add('late_delivery_rate','配送超时率','物流','有效已送达订单中实际送达自然日晚于预计送达自然日的比例','超时订单数 / 有效已送达订单数 * 100','orders','订单',VALID_LATE,'%',f'SELECT ROUND(100.0*SUM(CASE WHEN DATE(o.order_delivered_customer_date)>DATE(o.order_estimated_delivery_date) THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0),2) AS late_delivery_rate {O} WHERE {VALID_LATE}','已送达订单的配送超时率是多少？','按自然日判断，同日送达不算超时。')
add('average_review_score','评价平均分','服务','有效评价关联记录的平均评分','AVG(review_score)','orders,order_reviews','评价-订单关联','评分1至5；全部状态','分',f'SELECT ROUND(AVG(r.review_score),2) AS average_review_score {R} WHERE r.review_score BETWEEN 1 AND 5','平台评价记录的平均评分是多少？','按评价关联记录加权；不是独立评价ID或订单平均分。')
add('negative_review_rate','差评率','服务','有效评价关联记录中评分1或2分的比例','1至2分记录数 / 1至5分记录数 * 100','orders,order_reviews','评价-订单关联','评分1至5；全部状态','%',f'SELECT ROUND(100.0*SUM(CASE WHEN r.review_score<=2 THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0),2) AS negative_review_rate {R} WHERE r.review_score BETWEEN 1 AND 5','平台评价记录的差评率是多少？','差评阈值为本项目定义。')
add('review_coverage','订单评价覆盖率','服务','所有订单中至少有一条有效评分的订单比例','有有效评价订单数 / 全部订单数 * 100','orders,order_reviews','订单','全部订单；评价评分1至5','%',f'SELECT ROUND(100.0*COUNT(DISTINCT r.order_id)/NULLIF(COUNT(DISTINCT o.order_id),0),2) AS review_coverage {O} LEFT JOIN order_reviews r ON o.order_id=r.order_id AND r.review_score BETWEEN 1 AND 5','全部订单中有有效评价的比例是多少？','未评价订单不作为零分。')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--verify',action='store_true',help='在本地MySQL执行标准只读SQL并生成验证报告')
    args=parser.parse_args()
    required=['schema.json','tables.json','fields.json','relationships.json','data_quality.json']
    missing=[x for x in required if not (K/x).is_file()]
    if missing: raise SystemExit('缺少知识库文件：'+', '.join(missing))
    schema=json.loads((K/'schema.json').read_text(encoding='utf-8'))
    if schema.get('database')!='olist': raise SystemExit('数据库元数据不是olist')
    assert len(M)==25 and len({m['metric_id'] for m in M})==25
    for m in M:
        if set(m['source_tables'])-set(schema['tables']): raise SystemExit('数据表不匹配：'+m['metric_id'])
    metrics={'database':'olist','version':'1.0','note':'项目定义，非Olist官方指标。默认全历史，金额BRL，时间按订单下单时间。比率单位为百分数。无有效分母返回NULL。','metrics':M}
    examples=[{'metric_id':m['metric_id'],'question':m['example_question'],'sql':m['sql'],'scope':'全历史','unit':m['unit']} for m in M]
    examples.append({'metric_id':'sales_amount','question':'2018年1月至8月各月商品销售额是多少？','sql':f"SELECT DATE_FORMAT(o.order_purchase_timestamp,'%Y-%m') AS month, SUM(i.price) AS sales_amount {I} WHERE {D} AND o.order_purchase_timestamp >= '2018-01-01' AND o.order_purchase_timestamp < '2018-09-01' GROUP BY month ORDER BY month",'scope':'2018年1月至8月，按下单时间','unit':'BRL'})
    outputs={'metrics.json':metrics,'sql_examples.json':{'examples':examples,'note':'用于开发及提示词示例，不作为独立测试集。'}}
    for name,value in outputs.items():
        target=K/name
        if target.exists() and json.loads(target.read_text(encoding='utf-8'))!=value:
            raise SystemExit(f'{name} 已存在且内容不同，请先备份或重命名，避免覆盖。')
    for name,value in outputs.items():
        target=K/name
        target.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print('已生成：',target)
    print(f'指标数量：{len(M)}；SQL示例：{len(examples)}')
    if not args.verify: return
    from sqlalchemy import create_engine, URL, text
    engine=create_engine(URL.create('mysql+pymysql',username='root',password=getpass('请输入本地MySQL密码：'),host='127.0.0.1',port=3306,database='olist',query={'charset':'utf8mb4'}))
    results=[]
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql('START TRANSACTION READ ONLY')
            for e in examples:
                try:
                    cursor=conn.execute(text(e["sql"]))
                    rows=cursor.mappings().all()
                    result={'metric_id':e['metric_id'],'question':e['question'],'status':'executed','row_count':len(rows),'sample':[dict(r) for r in rows[:5]]}
                    print('执行成功：',e['metric_id'], '行数：',len(rows), '首行：',dict(rows[0]) if rows else '无记录')
                except Exception as err:
                    result={'metric_id':e['metric_id'],'question':e['question'],'status':'failed','error':str(err)}
                    print('执行失败：',e['metric_id'],str(err))
                results.append(result)
            conn.rollback()
    finally: engine.dispose()
    out=ROOT/'evaluation'/'metric_validation.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({'checked_at':datetime.now().isoformat(),'note':'仅验证SQL是否能执行及记录样例；不等于业务正确率。','results':results},ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf-8')
    ok=sum(r['status']=='executed' for r in results)
    print(f'SQL执行检查：{ok}/{len(results)}；报告：{out}')
    if ok!=len(results): raise SystemExit(1)

if __name__=='__main__': main()
