"""V6.0.5 offline regression: frozen session evidence, mock API, actual SQLGlot/SQLite and Streamlit."""
import json
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.chatbi_agent_v6 import Agent, decision, align_results
from src.chatbi_cli import load_knowledge
from src.chatbi_insights_v6 import make_bank
from src.chatbi_query_v6 import query, guard, metric_contracts, check_population
from src.chatbi_sessions_v6 import Store
from test_v602 import Mock, calls

K = load_knowledge()
D = json.loads((ROOT/'evaluation/v605_evidence.json').read_text(encoding='utf8'))
QUESTION = D['question']
TIME = 'average_fulfillment_days'
RATE = 'negative_review_rate'
GOAL = QUESTION.split('，')[0]
PLAN = {'blocks':[{'kind':'finding','heading':'两项指标发生变化','facts':['F001','F002'],'text':'比较值见核心指标。'},
                  {'kind':'action','heading':'检查运输','facts':['F002'],'text':'进一步核查。',
                   'target':{'metric':RATE,'dimension':'承运商'}}]}


def generated(e, metadata=None):
    return {'status':'query','sql':e['sql'],'interpretation':e['interpretation'],
            'column_metadata':metadata or {}}


def take_rows(e):
    from decimal import Decimal
    rows=[[Decimal(str(v)) if c in e['numeric'] and v is not None else v
           for c,v in zip(e['columns'],r)] for r in e['rows']]
    return e['columns'],rows,False


def regression():
    contracts=metric_contracts(K['metrics']['metrics'],GOAL)
    assert {c['metric_id'] for c in contracts}=={TIME,RATE}
    assert all(c['formula'] and c['filters'] and c['grain'] and c['time_field'] for c in contracts)
    good,bad=D['standard'],D['restricted']
    try:
        check_population(bad['sql'],contracts,GOAL)
    except ValueError as exc:
        assert RATE in str(exc)
    else:
        raise AssertionError('wrong population accepted')
    check_population(good['sql'],contracts,GOAL)
    check_population(bad['sql'],contracts,'仅限已送达订单，比较履约时长和差评率')
    print('PASS: 真实会话 SQL，拒绝共享过滤；标准与用户明确子集通过')

    db=sqlite3.connect(':memory:')
    db.executescript("""CREATE TABLE orders(order_id INTEGER,order_status TEXT,order_purchase_timestamp TEXT);
    CREATE TABLE order_reviews(order_id INTEGER,review_score INTEGER);
    INSERT INTO orders VALUES(1,'delivered','2018-05'),(2,'canceled','2018-05'),(3,'delivered','2018-06');
    INSERT INTO order_reviews VALUES(1,5),(1,3),(2,1),(3,5);""")
    sql="""WITH shipped AS (
       SELECT order_purchase_timestamp AS month, COUNT(*) AS delivered_orders FROM orders
       WHERE order_status='delivered' GROUP BY order_purchase_timestamp
    ), rated AS (
       SELECT o.order_purchase_timestamp AS month, 100.0*SUM(CASE WHEN r.review_score IN (1,2) THEN 1 ELSE 0 END)/COUNT(*) AS negative_review_rate
       FROM orders o JOIN order_reviews r ON r.order_id=o.order_id WHERE r.review_score BETWEEN 1 AND 5 GROUP BY o.order_purchase_timestamp
    ) SELECT rated.month AS month,shipped.delivered_orders AS delivered_orders,rated.negative_review_rate AS negative_review_rate
    FROM rated LEFT JOIN shipped ON rated.month=shipped.month ORDER BY rated.month"""
    def read(_,statement):
        cur=db.execute(statement)
        return [s[0] for s in cur.description],cur.fetchall(),False
    model=Mock([{'status':'query','interpretation':'fixture','sql':sql}])
    result=query(model,'mock',K,'unused','比较已送达订单量和差评率',execute_fn=read)
    assert result['status']=='success' and abs(result['rows'][0][2]-100/3)<1e-6 and result['rows'][0][1]==1,result
    db.close()
    print('PASS: 实际 SQLite 与 SQLGlot，独立分母、多评关联、按月对齐')

    for text in (QUESTION,'比较两个月销售额','每月差评率趋势'):
        assert decision(text,knowledge=K)=='light'
    for text in ('验证是否存在关联','为什么增长','分析物流与评价的关系','进一步核查增长驱动'):
        assert decision(text,knowledge=K)=='agent'
    assert decision(GOAL,depth='deep',knowledge=K)=='agent'
    history=[{'question':QUESTION,'status':'success','kind':'agent','execution_path':'light'}]
    assert decision('那上个月呢？',history,knowledge=K)=='light'
    assert decision('为什么？',history,knowledge=K)=='agent'
    print('PASS: 任务目标、历史与手选深度分流')

    # All requests go through the production query wrapper. Only transport and MySQL rows are replaced.
    from sqlglot import parse_one,exp
    def single(mid):
        m=next(x for x in K['metrics']['metrics'] if x['metric_id']==mid)
        expr=parse_one(m['sql'],read='mysql')
        period="DATE_FORMAT(o.order_purchase_timestamp,'%Y-%m')"
        expr=expr.select(period+' AS month').where("o.order_purchase_timestamp>='2018-05-01' AND o.order_purchase_timestamp<'2018-07-01'").group_by(period)
        return {'status':'query','sql':expr.sql(dialect='mysql'),'interpretation':m['filters']}
    def replay_rows(_,sql):
        from decimal import Decimal
        cols=[p.alias_or_name for p in parse_one(sql,read='mysql').selects]
        return cols,[[Decimal(r[good['columns'].index(c)]) if c!='month' else r[0] for c in cols] for r in good['rows']],False
    model=Mock([generated(bad),single(TIME),single(RATE)])
    with patch('src.chatbi_query_v6.v1.execute_query',replay_rows):
        agent=Agent(model,'mock',K,'unused',None,insight_mode=True,depth='balanced')
        out=agent.run(QUESTION,light=True)
    assert out['status']=='success' and not out['exploration'],out
    assert [e['stage'] for e in out['events'] if e.get('kind')=='model']==['nl2sql','sql_repair','nl2sql']
    assert out['counters']['sql_executions']==2 and out['counters']['recorded_prompt_tokens']==30
    assert len(out['query_trace'][0]['attempts'])==2 and len(model.requests)==3
    facts=out['report']['insights']['facts']
    assert {f['metric'] for f in facts if f['id'] in out['report']['core_facts']}=={TIME,RATE}
    assert any(f['delta']=='-1.16' and f['delta_unit']=='个百分点' for f in facts)
    action=out['report']['insights']['blocks'][-1]
    assert action['boundary']=='database' and action['facts']
    assert out['events'][-1]['used_evidence']==['E01','E02'] and len(out['report']['aligned']['rows'])==2
    print('PASS: 轻量链路，口径修复、报告依赖、逐请求用量与证据对账')

    model=Mock([single(TIME),single(RATE)])
    with patch('src.chatbi_query_v6.v1.execute_query',replay_rows):
        plain=Agent(model,'mock',K,'unused',None,insight_mode=True).run(GOAL,light=True)
    assert len(model.requests)==2 and plain['status']=='success' and plain['counters']['repairs']==0
    print('PASS: 异粒度独立取数、零规划/Gap/报告模型，按月对齐')
    a,b=plain['evidence']
    aligned=align_results([a,dict(b,rows=b['rows'][:1])])
    assert aligned['rows'][1][-1] is None
    assert align_results([a,dict(b,rows=b['rows']+b['rows'][:1])]) is None

    refs=D['additional']
    time_col=refs[1]['numeric'][-1]
    extra={**refs[1],'column_metadata':{time_col:{'label':'运输段时长','unit':'天','scope':'有效交接及送达时间','grain':'订单','source':'sql_generation_unverified'}},
           'units':{time_col:'天'},'labels':{time_col:'运输段时长'}}
    bank=make_bank([good,refs[0],extra])
    derived=next(f for f in bank if f['metric']==time_col)
    assert derived['base']=='8.73461098' and derived['grain']=='订单' and derived['evidence']==[extra['id']]
    unknown=next(f for f in bank if f['metric']==refs[0]['numeric'][0])
    assert unknown['unit'] is None and unknown['meaning'] is None and len(unknown['samples'])==2
    grouped=dict(extra,columns=['state','month',time_col],numeric=[time_col],
                 rows=[['SP','2018-05',10],['SP','2018-06',8],['RJ','2018-05',5],['RJ','2018-06',6]])
    comparisons=[f for f in make_bank([grouped]) if f['kind']=='comparison']
    assert sorted((f['group_filter']['state'],f['delta'],len(f['samples'])) for f in comparisons)==[('RJ','1',2),('SP','-2',2)]
    print('PASS: 衍生字段来源、原值、粒度、未知单位与组内两期对齐')

    def tool(q):
        return {'tool':'query_data','args':{'question':q}}
    def lookup(client,model,k,password,q,ctx,mode):
        if q=='可选检查': return {'status':'error','error_detail':'未取得样本'}
        obj={'核心比较':good,'环节结果':extra}.get(q,good)
        return dict(obj,status='success')
    model=Mock([calls([tool('核心比较'),tool('环节结果'),tool('可选检查')]),'READY',PLAN])
    out2=Agent(model,'mock',K,'unused',None,query_fn=lookup,insight_mode=True,depth='balanced').run(QUESTION)
    assert out2['status']=='success' and len(out2['report']['optional_failures'])==1
    wire=json.loads(model.requests[-1]['messages'][-1]['content'])
    assert any(f['metric']==time_col and f['samples'] for f in wire['facts'])
    assert 'E02' in out2['events'][-1]['used_evidence']
    assert any(b.get('boundary')=='external' and '映射' in b['text'] for b in out2['report']['insights']['blocks'])
    def incomplete(*args):
        return dict(good,status='success',columns=['month',TIME],numeric=[TIME],rows=[[r[0],r[1]] for r in good['rows']])
    missing=Agent(Mock([generated(good)]),'mock',K,'unused',None,query_fn=incomplete,insight_mode=True).run(GOAL,light=True)
    assert missing['status']=='partial' and RATE in missing['report']['coverage_missing']
    absent=Agent(Mock([]),'mock',K,'unused',None,query_fn=lookup,insight_mode=True).run('按州比较两个月差评率',light=True)
    assert absent['status']=='partial' and any('州' in x for x in absent['report']['coverage_missing'])
    print('PASS: 报告消费补查事实，可选失败保留，核心指标或请求维度缺失降级')

    from src import chatbi_ui_v6 as ui
    from streamlit.testing.v1 import AppTest
    with tempfile.TemporaryDirectory() as tmp:
        store=Store(Path(tmp)/'data/chatbi_sessions_v6.sqlite3')
        sid=store.new()
        # A V604-style stored result lacks execution_path, core_facts and structured values.
        import copy
        old=copy.deepcopy(out); old['report'].pop('core_facts')
        for f in old['report']['insights']['facts']:
            for key in list(f):
                if key not in ('id','evidence','kind','metric','text'): del f[key]
        for saved in (old,out):
            tid=store.begin(sid,QUESTION);store.finish(sid,tid,saved)
        with patch.object(ui,'ROOT',Path(tmp)):
            app=AppTest.from_string('from src.chatbi_ui_v6 import render\nrender()',default_timeout=20).run()
        assert not app.exception,app.exception
        frames=[w for w in app.dataframe if '相对变化' in w.value.columns]
        assert any('-1.16 个百分点' in list(w.value['变化量']) for w in frames)
        assert all('相对变化' not in w.value.columns for section in app.expander for w in section.dataframe)
        assert any('11.93%' in w.value for w in app.markdown)
        from contextlib import nullcontext
        import os
        ui_model=Mock([single(TIME),single(RATE)])
        with patch.object(ui,'ROOT',Path(tmp)), patch.dict(os.environ,{'DEEPSEEK_API_KEY':'fixture','CHATBI_DB_PASSWORD':'fixture'}), patch.object(ui,'OpenAI',return_value=nullcontext(ui_model)), patch('src.chatbi_query_v6.v1.execute_query',replay_rows), patch.object(ui,'mysql_reader',side_effect=AssertionError('unneeded fixed connection')):
            app.chat_input[0].set_value(QUESTION).run()
        assert not app.exception and len(ui_model.requests)==2
        last=store.turns(sid)[-1]['result']
        assert last['status']=='success' and last['execution_path']=='light' and last['report']['core_facts']
    print('PASS: Streamlit AppTest，新旧会话首屏、输入框→轻量查询→持久化，无固定连接')


def csv_benchmark(live=False):
    """Local CSV gold and optional DeepSeek test. SQL is adapted only for the in-memory test DB."""
    import os
    from datetime import datetime
    import pandas as pd
    from sqlglot import exp, parse_one
    cols=['order_id','order_status','order_purchase_timestamp','order_delivered_customer_date','order_estimated_delivery_date',
          'order_delivered_carrier_date','order_approved_at']
    orders=pd.read_csv(ROOT/'data/raw/olist_orders_dataset.csv',usecols=cols)
    reviews=pd.read_csv(ROOT/'data/raw/olist_order_reviews_dataset.csv',usecols=['order_id','review_score'])
    cohort=orders[orders.order_purchase_timestamp.str[:7].isin(['2018-05','2018-06'])].copy()
    cohort['month']=cohort.order_purchase_timestamp.str[:7]
    valid=cohort[(cohort.order_status=='delivered') & (cohort.order_delivered_customer_date>=cohort.order_purchase_timestamp)].copy()
    valid['days']=(pd.to_datetime(valid.order_delivered_customer_date)-pd.to_datetime(valid.order_purchase_timestamp)).dt.total_seconds()/86400
    rated=cohort.merge(reviews[reviews.review_score.between(1,5)],on='order_id',validate='one_to_many')
    rates=rated.assign(negative=rated.review_score.le(2)).groupby('month').negative.mean()*100
    gold={TIME:list(valid.groupby('month').days.mean()),RATE:list(rates)}
    def matches(metric,values):
        return len(values)==2 and all(abs(float(a)-b)<=0.0051 for a,b in zip(values,gold[metric]))
    assert matches(TIME,[r[1] for r in D['standard']['rows']]) and matches(RATE,[r[2] for r in D['standard']['rows']])
    print('PASS: 原始 CSV / 独立 pandas 金标',gold)
    with sqlite3.connect(':memory:') as db:
        orders.to_sql('orders',db,index=False)
        reviews.to_sql('order_reviews',db,index=False)
        db.execute('CREATE INDEX reviews_by_order ON order_reviews(order_id)')
        db.execute('CREATE INDEX orders_by_id ON orders(order_id)')
        def elapsed(unit,start,end):
            if start is None or end is None: return None
            seconds=(datetime.fromisoformat(end)-datetime.fromisoformat(start)).total_seconds()
            return int(seconds/{'DAY':86400,'HOUR':3600,'MINUTE':60,'SECOND':1}[unit.upper()])
        db.create_function('test_elapsed',3,elapsed)
        def adapt(node):
            if isinstance(node,exp.TimestampDiff):
                return exp.Anonymous(this='test_elapsed',expressions=[exp.Literal.string(node.args['unit'].name),
                                    node.expression.copy(),node.this.copy()])
            return node
        def read(_,sql):
            sqlite_sql=parse_one(sql,read='mysql').transform(adapt).sql(dialect='sqlite')
            cur=db.execute(sqlite_sql); rows=cur.fetchmany(101)
            return [c[0] for c in cur.description],rows[:100],len(rows)>100
        _,rows,_=read('',D['standard']['sql'])
        assert matches(TIME,[r[1] for r in rows]) and matches(RATE,[r[2] for r in rows])
        print('PASS: SQLite 只读查询回放，与独立 CSV 金标一致')
        if not live: return
        from openai import OpenAI
        with OpenAI(api_key=os.environ['DEEPSEEK_API_KEY'],base_url='https://api.deepseek.com',timeout=60,max_retries=0) as client, patch('src.chatbi_query_v6.v1.execute_query',read):
            out=Agent(client,os.getenv('DEEPSEEK_MODEL','deepseek-flash'),K,'',None,insight_mode=True,depth='balanced').run(QUESTION,light=True)
        facts=out['report'].get('insights',{}).get('facts',[])
        comparisons={f['metric']:[f['base'],f['current']] for f in facts if f['kind']=='comparison'}
        print(json.dumps({'status':out['status'],'seconds':out['seconds'],'counters':out['counters'],'comparisons':comparisons,
                          'query_status':[q['status'] for q in out['query_trace']],'report_errors':out['report'].get('insights',{}).get('errors'),
                          'events':out['events']},ensure_ascii=False))
        assert out['status']=='success' and all(matches(m,comparisons.get(m,[])) for m in gold)
        print('PASS: 真实 DeepSeek + 本地 SQLite，两个核心指标及建议生成')


if __name__=='__main__':
    if sys.argv[1:] in (['--csv-gold'],['--live-sqlite']):
        csv_benchmark(live='--live-sqlite' in sys.argv)
    else:
        regression()
