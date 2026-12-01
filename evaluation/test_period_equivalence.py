"""Independent synthetic boundary cases for month equivalence and premise checks."""
import sys,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'evaluation')]
from src.chatbi_period_equivalence import month_scope,month_rows_equivalent,GRAIN_PROMPT
from src.chatbi_request_risk import check_premise
from benchmark.metrics import score_turn
M='total_orders';p=['2018-02','2018-02'];q=['2018-03','2018-03'];ps=[p,q];n=0
T=dict(periods=ps,grain='period',dimension=None,state=None,expected={M:{'2018-02~2018-02':10,'2018-03~2018-03':20}})
E=dict(id='a',metric=M,periods=ps,grain='month',columns=['month',M],numeric=[M],rows=[['2018-02',10],['2018-03',20]],execution_path='deterministic_compiler',sql_verification='compiled_contract_and_safety_checked',truncated=False)
A=dict(metric=M,evidence_ids=['a'],base_period=p,current_period=q,direction='increase');metrics={M:{'unit':'笔'}}
def ck(label,ok):
 global n
 assert ok,label;n+=1;print('PASS',label)
def score(e=E,t=T):return score_turn(t,{'evidence':[e]})['numeric_match']
def verdict(e=E,a=A):return check_premise(a,{'a':e},metrics)['verdict']
ck('two single months equivalent',score() and verdict()=='supported')
ck('contiguous span with monthly rows',score({**E,'periods':[['2018-02','2018-03']]}) and verdict({**E,'periods':[['2018-02','2018-03']]})=='supported')
ck('reordered month rows',score({**E,'rows':E['rows'][::-1]}) and verdict({**E,'rows':E['rows'][::-1]})=='supported')
ck('one month scalar equivalence',score({**E,'periods':[p],'rows':E['rows'][:1]},{**T,'periods':[p],'expected':{M:{'ALL':10}}}))
ck('multi-month aggregate cannot use month rows',not score(E,{**T,'periods':[['2018-02','2018-03']],'expected':{M:{'ALL':30}}}))
for label,change in [('missing month',{'rows':E['rows'][:1]}),('duplicate month',{'rows':[E['rows'][0]]*2}),('wrong month',{'rows':[['2018-01',10],E['rows'][1]]}),('extra month',{'rows':E['rows']+[['2018-04',30]]}),('extra scope',{'periods':[['2018-02','2018-04']]}),('overlap',{'periods':[p,p]}),('missing label',{'columns':[M],'rows':[[10],[20]]}),('truncated',{'truncated':True}),('filtered state',{'customer_state':'SP'}),('business dimension',{'dimension':'state','columns':['month','state',M],'rows':[['2018-02','SP',10],['2018-03','SP',20]]})]:
 e={**E,**change};ck(label,not score(e) and verdict(e)=='uncertain')
ck('untrusted evidence does not confirm premise',verdict({**E,'sql_verification':'business_semantics_unconfirmed'})=='uncertain')
ck('query spec allows month dimension only',verdict({**E,'query_spec':{'dimensions':['month'],'filters':[]}})=='supported')
ck('query spec extra filter rejected',verdict({**E,'query_spec':{'dimensions':['month'],'filters':[{'field':'state'}]}})=='uncertain')
ck('wrong direction contradicted',verdict(E,{**A,'direction':'decrease'})=='contradicted')
ck('invalid calendar rejected',month_scope([['2018-13','2018-13']]) is None)
ck('nonadjacent exact singleton periods',month_rows_equivalent([p,['2018-05','2018-05']],[p,['2018-05','2018-05']]))
ck('nonadjacent cannot use intervening range',not month_rows_equivalent([p,['2018-05','2018-05']],[['2018-02','2018-05']]))
ck('explicit grain prompt exists','连续时间范围' in GRAIN_PROMPT and '默认' in GRAIN_PROMPT)
print('PASS_COUNT',n)
