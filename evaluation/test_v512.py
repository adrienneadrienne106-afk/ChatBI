"""Regression for real A01 repair failure. No API or database credentials needed."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from src.chatbi_verifier import verify
from src.chatbi_agent_v51 import Agent
from types import SimpleNamespace as NS
from test_v5 import fixture,reader
from src.chatbi_agent_tools import Analytics,DIMS

def run():
    data=json.loads((ROOT/'evaluation/regression_a01_v512.json').read_text(encoding='utf8')); ev=data['evidence']; claims=data['claims']
    check=verify({'claims':claims},ev); assert check['passed'] and check['passed_n']==12,check
    for rank,metric in [(2,'repeat_rate'),(1,'total_orders'),(4,'purchasing_users'),(1,'sales_amount')]:
        assert not verify({'claims':[{'type':'rank','evidence':'E01','metric':metric,'rank':rank}]},ev)['passed']
    for invalid,count in [([],0),([claims[0]]*13,13),({},None)]:
        check=verify({'claims':invalid},ev); assert not check['passed'] and check['submitted_count']==count,check
    print('PASS: actual A01 claims 12/12; 4 wrong ranks rejected; 3 malformed claim lists diagnosed')
    # Replay actual tool evidence with a simulated model; assert first final output uses JSON mode.
    class Replay:
        periods=ev[0]['data']['periods']
        def compare(self):return ev[0]['data']
        def drill(self,m,d):return next(e['data'] for e in ev if e['tool']=='drilldown' and e['data']['metric']==m and e['data']['dimension']==d)
        def decomposition(self):return next(e['data'] for e in ev if e['tool']=='decompose_sales')
    def call(i,e):return NS(id=str(i),function=NS(name=e['tool'],arguments=json.dumps(e['args'])))
    class Mock:
        def __init__(self):self.i=0; self.chat=NS(completions=NS(create=self.create))
        def create(self,**kw):
            self.i+=1
            if self.i==1: calls=[call(1,ev[0])]
            elif self.i==2:calls=[call(i,e) for i,e in enumerate(ev[1:],2)]
            else:
                assert kw['response_format']=={'type':'json_object'} and 'tools' not in kw
                calls=[]
            return NS(choices=[NS(finish_reason='tool_calls' if calls else 'stop',message=NS(tool_calls=calls,content='' if calls else json.dumps({'claims':claims})))],usage=NS(prompt_tokens=10,completion_tokens=10))
    out=Agent(Replay(),Mock()).run('A01 replay'); assert out['status']=='success' and out['verification_status']=='verified' and out['api_calls']==3,out
    print('PASS: simulated A01 uses JSON mode for first final response; no fallback')
if __name__=='__main__':run()
