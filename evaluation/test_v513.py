"""Replay actual second attempt and synthetic oversized first attempt, no API or DB."""
import json,sys
from pathlib import Path
from types import SimpleNamespace as NS
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from src.chatbi_verifier import verify,recover_claims
from src.chatbi_agent_v51 import Agent
from run_agent_eval_v51 import evaluate,summary

def run():
    fixture=json.loads((ROOT/'evaluation/regression_a01_v513.json').read_text(encoding='utf-8'))
    ev=fixture['evidence']; claims=fixture['claims']; bad=claims[-1]; good=claims[:-1]
    raw={'claims':claims}
    strict=verify(raw,ev); assert not strict['passed'] and strict['passed_n']==5 and not strict['rendered']
    rc=recover_claims(raw,ev); assert (rc['checked_n'],rc['passed_n'],rc['selected_n'])==(6,5,5) and rc['selected_indices']==list(range(1,6)),rc
    assert '指标可加性错误' in rc['errors'][0]
    assert recover_claims({'claims':[bad]},ev)['selected_n']==0
    assert recover_claims({'claims':[good[0]]*33},ev)['checked_n']==0
    assert recover_claims({'claims':[]},ev)['selected_n']==0
    assert recover_claims('{"claims":[{"value":NaN}]}',ev)['selected_n']==0
    oversized=list(good)+[bad]+[{'type':'value','evidence':'E01','metric':r['metric'],'field':'current','value':r['current']} for r in ev[0]['data']['metrics']]+[good[0]]
    assert len(oversized)==14 and not verify({'claims':oversized},ev)['passed']
    rc=recover_claims({'claims':oversized},ev); assert rc['checked_n']==14 and rc['passed_n']==13 and rc['selected_n']<=12 and 6 not in rc['selected_indices'],rc
    print('PASS: real 6 claims: 5 retained, wrong additivity rejected; synthetic 14 claims bounded, wrong claim rejected; invalid and oversized beyond hard cap rejected')
    class Replay:
        periods=ev[0]['data']['periods']
        def compare(self):return ev[0]['data']
        def drill(self,m,d):return next(e['data'] for e in ev if e['tool']=='drilldown' and e['data']['metric']==m and e['data']['dimension']==d)
        def decomposition(self):return next(e['data'] for e in ev if e['tool']=='decompose_sales')
    def call(i,e):return NS(id=str(i),function=NS(name=e['tool'],arguments=json.dumps(e['args'])))
    class Mock:
        def __init__(self,seq):self.i=0; self.seq=seq; self.chat=NS(completions=NS(create=self.create))
        def create(self,**kw):
            self.i+=1
            if self.i==1: calls=[call(1,ev[0])]
            elif self.i==2:calls=[call(i,e) for i,e in enumerate(ev[1:],2)]
            else:
                assert kw['response_format']=={'type':'json_object'} and 'tools' not in kw
                calls=[]
            return NS(choices=[NS(finish_reason='tool_calls' if calls else 'stop',message=NS(tool_calls=calls,content='' if calls else json.dumps({'claims':self.seq[self.i-3]})))],usage=NS(prompt_tokens=10,completion_tokens=10))
    gold=json.loads((ROOT/'evaluation/agent_cases_v51.json').read_text(encoding='utf-8'))[0]
    for seq,api in [([claims],3),([oversized],3),([[],claims],4)]:
        out=Agent(Replay(),Mock(seq)).run('A01 replay'); assert (out['status'],out['verification_status'],out['api_calls'])==('fallback','partially_verified',api),out
        assert '模型提出且通过结构化校验的补充事实' in out['report']
        assert '客户所在州的总订单量在该期完整分组中不可直接加总' not in out['report']
        score=evaluate(gold,out); sm=summary([score]); assert score['task_pass'] and not score['model_claims_verified'] and sm['partial_verified_n']==1 and sm['deterministic_only_n']==0 and sm['fallback_n']==1,sm
    print('PASS: simulated partial recovery after first response or retry; strict score not inflated; gold task still passes')
if __name__=='__main__':run()
