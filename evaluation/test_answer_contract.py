"""Fixed contract coverage challenges, historical replay, native mocks; no API/DB."""
import sys,json,time,copy,argparse
from pathlib import Path
from types import SimpleNamespace as N
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'evaluation'))
from test_conclusion import fixtures,ev,val,payload,table,compiler,K,Mock
from src.chatbi_answer_contract import validate,complete
from src.chatbi_fact_bank import FactBank
from src.chatbi_main_agent import MainAgent

P=[['2018-05','2018-05'],['2018-06','2018-06']]
def req(op='compare',metric='sales_amount',periods=P,grain='period',dimension=None,customer_state=None,**kw):
 return dict(operation=op,metric=metric,periods=periods,grain=grain,dimension=dimension,customer_state=customer_state,**kw)

def fixed():
 b,*_=fixtures();reg=b.registry;records=[]
 def ck(name,a,allowed,expected,views=(),premises=(),contains=None):
  bank=FactBank(reg,K);t=time.perf_counter();r=complete(bank,set(allowed),validate(a) if a else None,premises,views);dt=time.perf_counter()-t
  assert r['status']==expected,(name,r)
  if contains:assert contains in r['answer'],(name,r)
  records.append(dict(name=name,status=r['status'],seconds=dt));print('PASS',name);return r,bank
 ok='satisfied_declared_contract';bad='incomplete_declared_contract'
 ck('monthly cells equivalent to two single periods',[req()],['e1'],ok,contains='下降')
 ck('direction uses canonical facts',[req()],['e1'],ok,contains='-20 %')
 ck('wrong metric',[req(metric='total_orders')],['e1'],bad)
 ck('wrong region',[req(customer_state='SP')],['e1'],bad)
 ck('ambiguous multiple source candidates',[req()],['e1','z'],bad)
 ck('provisional evidence blocked',[req()],['u'],bad)
 ck('truncation blocked',[req()],['trunc'],bad)
 ck('unreused history blocked',[req()],[],bad)
 ck('contract mismatch blocked',[req()],['badcontract'],bad)
 ck('monthly ratio not multi-month aggregate',[req(metric='negative_review_rate',periods=[['2018-03','2018-04'],['2018-05','2018-06']])],['r'],bad)
 ck('zero base growth undefined',[req()],['z'],ok,contains='未定义')
 rank=req('rank',periods=[P[1]],dimension='state',top_k=1,order='desc')
 r,bank=ck('rank correct ties',[rank],['s1'],ok,contains='第1名')
 assert len(bank.derived[r['obligations'][0]['fact_id']]['rows'])==2 and 'SP' in r['answer'] and 'MG' in r['answer'] and 'RJ' not in r['answer']
 ck('ascending rank',[dict(rank,order='asc')],['s1'],ok,contains='RJ')
 ck('ranking scope mismatch',[dict(rank,periods=[P[0]])],['s1'],bad)
 ck('share additive',[req('share',periods=[P[1]],dimension='state')],['s1'],ok,contains='返回分组占比')
 ck('share non-additive',[req('share',metric='negative_review_rate',periods=[['2018-05','2018-06']],grain='month')],['r'],bad)
 ck('descriptive statistics',[req('describe',periods=[P[1]],dimension='state')],['s1'],ok,contains='分组等权均值')
 ck('contribution',[req('contribution',dimension='state')],['s0','s1'],ok,contains='净变化贡献率')
 ck('contribution missing base',[req('contribution',dimension='state')],['s1'],bad)
 ck('delivery decomposition',[req('delivery_decomposition',metric='conditional_negative_review_rate',grain='month',dimension='group_name')],['d'],ok,contains='结构效应')
 ck('delivery scope mismatch',[req('delivery_decomposition',metric='conditional_negative_review_rate',grain='month',dimension='group_name',customer_state='SP')],['d'],bad)
 ck('compound missing obligation',[req(),rank],['e1'],bad,contains='未完成的声明任务')
 ck('compound both satisfied',[req(),rank],['e1','s1'],ok)
 raw=req('values',periods=[['2018-05','2018-06']],grain='month')
 ck('values displayed',[raw],['e1'],ok,[dict(reg['e1'],chart=False)],contains='100')
 ck('values not displayed',[raw],['e1'],bad)
 chart=dict(raw,operation='chart')
 ck('chart instruction present',[chart],['e1'],ok,[dict(reg['e1'],chart=True)])
 ck('chart absent',[chart],['e1'],bad,[dict(reg['e1'],chart=False)])
 ck('no plan no coverage assertion',None,['e1'],'not_declared')
 p=dict(verdict='supported',metric='sales_amount',evidence_ids=['e1'],base_period=P[0],current_period=P[1])
 r,_=ck('confirmed premise automatically supplemented',None,['e1'],'not_declared',premises=[p],contains='下降');assert len(r['premise_supplements'])==1
 r,_=ck('premise not duplicated',[req()],['e1'],ok,premises=[p]);assert not r['premise_supplements']
 r,_=ck('uncertain premise not promoted',None,['e1'],'not_declared',premises=[dict(p,verdict='uncertain')]);assert not r['premise_supplements']
 r,_=ck('premise references unused source',None,[],'not_declared',premises=[p]);assert not r['premise_supplements']
 # Missing time groups and state ambiguity don't get silently repaired.
 reg['missing']=ev(eid='missing',rows=[['2018-05',100]])
 ck('missing month for requested rank',[req('rank',periods=[['2018-05','2018-06']],grain='month',top_k=1,order='desc')],['missing'],bad)
 for name,a in [('unknown op',[req('cause')]),('reverse periods',[req(periods=P[::-1])]),('duplicate requirement',[req(),req()]),('bad top k',[dict(rank,top_k=True)]),('wrong dimension',[req(dimension='state')]),('extra field',[dict(req(),text='causal')]),('too many',[req()]*5),('unsupported metric',[req(metric='profit')])]:
  try:validate(a)
  except ValueError:records.append(dict(name=name,status='invalid_plan'));print('PASS',name)
  else:raise AssertionError(name)
 return records

class PlanMock(Mock):
 def create(self,**kw):
  self.i+=1;self.calls.append(copy.deepcopy(kw));calls=[];content=None
  a=req(customer_state='SP' if self.mode=='missing' else None)
  if self.i==1:
   calls=[('declare_analysis',{'requirements':[a]}),('query_metric',{'metric':'sales_amount','periods':[['2018-05','2018-06']],'grain':'month'})]
   if self.mode=='late':calls.reverse()
  else:
   data=[json.loads(m['content'])['data'] for m in kw['messages'] if m['role']=='tool'];eid=next(t['id'] for t in data if 'id' in t)
   content=payload(val(eid,v=999 if self.mode=='badclaim' else 100))
  tc=[N(id=f'{self.i}-{i}',function=N(name=t,arguments=json.dumps(a))) for i,(t,a) in enumerate(calls)]
  return N(choices=[N(finish_reason='tool_calls' if tc else 'stop',message=N(content=content,tool_calls=tc))],usage=N(prompt_tokens=10,completion_tokens=1,total_tokens=11))

def integration():
 n=0
 for mode,expect in [('good','satisfied_declared_contract'),('missing','incomplete_declared_contract'),('late','not_declared'),('badclaim','satisfied_declared_contract')]:
  client=PlanMock(mode);r=MainAgent(client,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True).run('比较销售额')
  cv=r['conclusion_verification'];assert cv['completeness']['status']==expect,(mode,cv)
  assert r['model_calls']==2 and r['sql_executions']==1,(mode,r)
  if mode=='good':assert '下降' in r['answer'] and '程序核对的分析结果' in r['answer'] and r['status']=='success'
  if mode=='missing':assert r['status']=='partial' and '未完成的声明任务' in r['answer']
  if mode=='late':assert r['status']=='partial' and any(t['tool']=='declare_analysis' and t['status']=='error' for t in r['trace'])
  if mode=='badclaim':assert cv['status']=='evidence_only_fallback' and '999' not in r['answer'] and r['status']=='partial' and '下降' in r['answer']
  n+=1;print('PASS mock',mode)
 c=Mock('correct');r=MainAgent(c,'mock',K,compiler_execute_fn=compiler,enable_conclusion=True,enable_answer_contract=False).run('销售额')
 assert 'completeness' not in r['conclusion_verification'] and all(t['function']['name']!='declare_analysis' for t in c.calls[0]['tools']);print('PASS legacy contract off');return n+1

def replay(path):
 records=[]
 for line in Path(path).read_text(encoding='utf8').splitlines():
  r=json.loads(line)
  if r['task_id'] not in ('P07','P12'):continue
  t=r['turns'][0];x=t['result'];bank=FactBank({e['id']:e for e in x['evidence']},K);allowed=set(bank.registry)
  if r['task_id']=='P07':
   # Supplied manually from the known user question; this is NOT model plan generation.
   plan=validate([req('rank',metric='sales_amount',periods=[['2018-01','2018-01']],dimension='state',top_k=3,order='desc')])
   c=complete(bank,allowed,plan,[],x['views']);assert c['status']=='satisfied_declared_contract';f=bank.derived[c['obligations'][0]['fact_id']]
   assert [v['group'] for v in f['rows']]==['SP','RJ','MG'];assert [round(float(v['value']),2) for v in f['rows']]==[368611.43,117268.05,113543.88]
  else:
   c=complete(bank,allowed,None,x['premise_checks'],x['views']);assert len(c['premise_supplements'])==1;f=bank.derived[c['premise_supplements'][0]['fact_id']];assert f['rows'][0]['direction']=='increase' and f['rows'][0]['delta']=='1596';assert '28.13' in c['answer']
  records.append({'task_id':r['task_id'],'status':c['status'],'answer':c['answer'],'fact':f});print('PASS historical evidence replay',r['task_id'])
 assert len(records)==2
 return records
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--replay',type=Path);p.add_argument('--output',type=Path);a=p.parse_args();rs=fixed();n=integration();rr=replay(a.replay) if a.replay else [];out={'fixed_n':len(rs),'mock_n':n,'historical_replay_n':len(rr),'fixed_seconds':sum(x.get('seconds',0) for x in rs),'cases':rs,'replay':rr,'note':'Fixed fixtures and mocked model; P07 plan manually specified from known question; P12 uses recorded premise; not live model plan generation or independent intent accuracy.'}
 if a.output:a.output.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
 print('PASS_COUNT',len(rs)+n+len(rr));print('SUMMARY',json.dumps({k:v for k,v in out.items() if k not in ('cases','replay')},ensure_ascii=False))
