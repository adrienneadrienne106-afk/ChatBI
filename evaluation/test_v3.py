"""Offline tests using local knowledge and simulated model/database. No API or MySQL."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src import chatbi_service_v3 as svc
from src.chatbi_retrieval import select_knowledge, context_for, clarification

def run(knowledge):
    checks=[]
    def check(name, predicate):
        assert predicate,name
        checks.append(name); print('PASS',name)
    original=json.dumps(knowledge,sort_keys=True,ensure_ascii=False)
    q='各州的商品销售额、订单量和客单价分别是多少？'
    selected,trace=select_knowledge(knowledge,q)
    check('联合指标及分母依赖',{'sales_amount','total_orders','average_order_value','delivered_orders'}<=set(trace['injected_metrics']))
    check('全局关系与质量规则完整',selected['relationships']==knowledge['relationships'] and selected['data_quality']==knowledge['data_quality'] and selected['schema']==knowledge['schema'])
    check('精简指标、示例不超过3条',len(trace['injected_metrics'])<25 and trace['example_count']<=3)
    _,t=select_knowledge(knowledge,'什么是订单商品序号？请介绍其含义')
    check('未识别指标回退',t['fallback'] and len(t['injected_metrics'])==25)
    full,t=select_knowledge(knowledge,q,mode='full')
    check('全量对照保留25指标且不注入SQL示例',len(t['injected_metrics'])==25 and 'sql_examples' not in full and all('sql' not in m for m in full['metrics']['metrics']))
    check('不修改原知识库',json.dumps(knowledge,sort_keys=True,ensure_ascii=False)==original)
    history=[dict(question='2018年1月至8月每月商品销售额是多少？',status='success',interpretation='按月、已送达',sql='SELECT 1',rows=[('PRIVATE_RESULT_SENTINEL',)])]
    ctx=context_for('那2017年同期呢？',history)
    check('追问使用历史而不发送结果行',len(ctx)==1 and 'PRIVATE_RESULT_SENTINEL' not in json.dumps(ctx))
    check('独立问题不继承历史',context_for('平台历史复购率是多少？',history)==[])
    check('无上下文指代和宽泛问题触发澄清',bool(clarification('分析那个州的商品销售额。',[])) and bool(clarification('帮我统计销售情况。',[])))
    check('明确经营概览不触发本地澄清',clarification('请给我整体经营概览',[]) is None)
    history2=[dict(question='分析那个州的商品销售额。',status='clarify',interpretation='哪个州？',sql='',rows=[])]
    check('澄清回复引用上一轮',len(context_for('SP州',history2))==1)
    class Client:
        def __init__(self): self.chat=NS(completions=self); self.messages=[]
        def create(self,**kw):
            self.messages.append(kw['messages']); return NS(choices=[NS(finish_reason='stop',message=NS(content=json.dumps({'status':'query','sql':'SELECT 1','interpretation':'模拟结果'})))])
    client=Client()
    with patch.object(svc.v1,'validate_sql',side_effect=lambda sql,tables:sql),patch.object(svc.v1,'execute_query',return_value=(['value'],[(1,)],False)) as execute:
        out=svc.ask(client,'test',knowledge,'NOT_REAL_PASSWORD','分析那个州的商品销售额。',log_enabled=False)
        check('本地澄清零API零SQL',out['status']=='clarify' and not client.messages and not execute.called and 'total_seconds' in out)
        out=svc.ask(client,'test',knowledge,'NOT_REAL_PASSWORD','那2017年同期呢？',log_enabled=False,history=history)
        check('模拟端到端查询',out['status']=='success' and out['rows']==[(1,)] and out['context_turns']==1)
        wire=json.dumps(client.messages,ensure_ascii=False)
        check('发送内容不包含历史结果和密码','PRIVATE_RESULT_SENTINEL' not in wire and 'NOT_REAL_PASSWORD' not in wire)
    with patch.object(svc.v1,'validate_sql',side_effect=ValueError('blocked')),patch.object(svc.v1,'execute_query') as execute:
        out=svc.ask(Client(),'test',knowledge,'pw','查询订单量',log_enabled=False)
        check('校验拒绝不执行不重试',out['status']=='error' and len(out['attempts'])==1 and not execute.called)
    with patch.object(svc.v1,'validate_sql',side_effect=lambda sql,tables:sql),patch.object(svc,'mysql_error',return_value=1054),patch.object(svc.v1,'execute_query',side_effect=[Exception(1054,'Unknown column'),(['value'],[(1,)],False)]):
        out=svc.ask(Client(),'test',knowledge,'pw','查询订单量',log_enabled=False)
        check('可修复错误仅重试一次',out['status']=='success' and len(out['attempts'])==2)
    print(f'V3 离线自测：{len(checks)}/{len(checks)} 通过（模拟API/数据库，不代表真实准确率）。')

if __name__=='__main__': run(svc.v1.load_knowledge())
