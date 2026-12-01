"""V3.1 local regression checks. No API, no database, no holdout."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.chatbi_retrieval import clarification, context_for, select_knowledge
from run_eval import load_cases

def run():
    cases=load_cases('dev')
    queries=[c for c in cases if c['expected_status']=='query']
    assert len(queries)==54, len(queries)
    for c in queries:
        assert clarification(c['question'],[]) is None, c['id']
    print('PASS: 54/54 开发集查询题通过本地澄清门槛（非SQL准确率）')
    for q in ['分析那个州的商品销售额。','帮我统计销售情况。','查询该商家的订单量，只返回该指标数值。','这个商品的销量是多少？']:
        assert clarification(q,[]), q
    for q in ['商品销售额是多少？仅输出这个指标的数值。','2018年客单价是多少？只需返回该指标值。','请给我整体经营概览']:
        assert clarification(q,[]) is None, q
    history=[dict(question='2017年订单量是多少？',status='success',interpretation='',sql='',rows=[])]
    assert context_for('2018年销售额是多少？只返回该指标数值。',history)==[]
    assert context_for('那2018年同期呢？',history)
    from src.chatbi_cli import load_knowledge
    k=load_knowledge()
    for q in ['2017年下半年评价关联记录数、独立评价ID数、获得评价的订单数分别是多少？不限制订单状态，返回三项。','统计上半年评论条数和订单数']:
        _,t=select_knowledge(k,q)
        assert t['fallback'] and t['example_count']==0, t
    _,t=select_knowledge(k,'2018年商品销售额是多少？')
    assert 'sales_amount' in t['injected_metrics'] and not t['fallback'],t
    print('PASS: 指代、独立问题、追问、评价计数回退及普通指标检索')
    print('V3.1 本地回归通过；真实模型准确率待重新评测。')
if __name__=='__main__': run()
