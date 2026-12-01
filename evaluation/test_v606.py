"""Date provenance and deterministic tool failures. All API responses are simulated."""
import json
import sys
from pathlib import Path
from test_v602 import Mock, calls
from test_v5 import fixture, reader
from src import chatbi_agent_v6 as agent
from src.chatbi_cli import load_knowledge

def turn(q, kind='query', status='success'):
    return dict(question=q,kind=kind,status=status)

def run():
    history=[turn('2017年第二季度商品销售额是多少？'),turn('和第一季度相比呢？')]
    history += [turn('为什么增长了？','agent',s) for s in ('partial','success','partial','clarify')]
    q='客单价为什么会上升？'
    assert agent.quarter_periods(agent.period_source(q,history))==[('2017-01','2017-03'),('2017-04','2017-06')]
    assert agent.quarter_periods(agent.period_source('改成第三季度和第四季度',history))[0][0]=='2017-07'
    assert agent.quarter_periods(agent.period_source('比较2018年第一季度和第二季度',history))[0][0]=='2018-01'
    assert not agent.quarter_periods(agent.period_source(q,[turn('对比第一季度和第二季度')]))
    assert not agent.quarter_periods(agent.period_source(q,[turn('2017年第二季度销量'),turn('支付方式有哪些？')]))
    assert agent.quarter_periods(agent.period_source(q,[turn('分析2017年第一季度和第二季度','agent')]))
    args=dict(base_start='2018-01',base_end='2018-03',current_start='2018-04',current_end='2018-06')
    call={'tool':'decompose_sales','args':args}
    db=fixture()
    try:
        seq=calls([call,dict(call,args=dict(reversed(list(args.items())))),call])
        out=agent.Agent(Mock([seq,'READY']),'mock',load_knowledge(),'',reader(db)).run('为什么增长了？')
        assert [x['status'] for x in out['trace']]==['error','cached_error','cached_error']
        assert not out['fixed_sql_trace']
        explicit='比较2018年第一季度和第二季度'
        for question,h in [(explicit,[]),(q,[turn(explicit,'agent','partial')])]:
            out=agent.Agent(Mock([calls([call]),'READY',{'sections':[],'actions':[],'clarification':''}]),'mock',load_knowledge(),'',reader(db)).run(question,h)
            assert out['trace'][0]['status']=='success' and out['fixed_sql_trace']
    finally: db.close()
    if len(sys.argv)>1:
        rows=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
        for i in (4,5):
            h=[dict(t['result'],question=t['question']) for t in rows[:i]]
            assert agent.quarter_periods(agent.period_source(rows[i]['question'],h))==[('2018-01','2018-03'),('2018-04','2018-06')]
    print('PASS: dates, context boundaries, precedence, ambiguous dates, cached failures and fixed SQLite tool')

if __name__=='__main__': run()
