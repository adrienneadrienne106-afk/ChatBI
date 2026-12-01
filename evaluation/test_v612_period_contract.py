"""Regression for documented period labels; no model/database calls."""
import sys
from pathlib import Path
from decimal import Decimal
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.chatbi_query_v6 import result_table
from src.chatbi_query_spec import validate_standard_result
from src.chatbi_main_agent import make_spec

def reject(fn):
    try: fn()
    except ValueError: return
    raise AssertionError("invalid result accepted")

def run():
    count=0
    for mid,a,b,val in [
        ('total_orders','2018-04','2018-06','19979'),
        ('delivered_orders','2018-04','2018-06','19646'),
        ('sales_amount','2018-04','2018-06','2807156.64'),
        ('average_order_value','2018-04','2018-06','142.89'),
        ('average_fulfillment_days','2018-04','2018-06','10.77'),
        ('negative_review_rate','2018-04','2018-06','11.94'),
        ('late_delivery_rate','2018-04','2018-06','4.17'),
        ('sales_amount','2018-01','2018-03','2704438.38'),
        ('average_fulfillment_days','2017-04','2017-06','12.48')]:
        scope={'state':'confirmed','periods':[[a,b]],'time_field':'orders.order_purchase_timestamp','source_questions':[],'inherited':False}
        spec=make_spec(mid,scope,'period','test')
        cols=['period',mid]
        rows,nums=result_table(cols,[(a+'~'+b,Decimal(val))])
        validate_standard_result(spec,cols,rows,False)
        assert nums==[mid]
        count+=1
        print('PASS period:',mid,a,b)
        reject(lambda:validate_standard_result(spec,cols,[['2016-01~2016-03',val]],False))
        reject(lambda:validate_standard_result(spec,['month',mid],[[a,val],[b,val]],False))
        count+=2
    for col,label in [('period','2018-13~2018-14'),('period','2018-06~2018-04'),('period','2018-04~foo'),('period','2018-04~2018-06~2018-09'),('category','2018-04~2018-06'),('period','a'*32),('customer_id','2018-04~2018-06')]:
        reject(lambda:result_table([col,'sales_amount'],[(label,1)]))
        count+=1
    print('PASS total:',count)
if __name__=='__main__':run()
