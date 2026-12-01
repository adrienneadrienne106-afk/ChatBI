"""Additional manual acceptance cases, separate from frozen pilot/analysis/candidate.
Independent pandas data reference. Not a blind test or a second SQLite audit.
"""
import json
from pathlib import Path
try:from .build_analysis_cases import reference,Oracle
except ImportError:from build_analysis_cases import reference,Oracle

def build():
    o=Oracle();cases=[]
    def vals(r):return next(iter(r['expected'].values()))
    def add(q,refs,gold):cases.append({'id':f'F{len(cases)+1:02}','question':q,'reference_tables':refs,'analysis_expected':gold})
    r=reference(o,'sales_amount','2017-07','2017-10','month','MG');v=vals(r);den=sum(v.values());add('2017年7至10月，MG州客户的各月商品销售额、占这四个月合计的比例及分母分别是什么？',[r],{'total':den,'rows':[{'group':g,'value':x,'share_pct':100*x/den} for g,x in v.items()]})
    r=reference(o,'total_orders','2017-12',dim='state');v=vals(r);rows=[{'group':g,'value':x,'rank':1+sum(y<x for y in v.values())} for g,x in sorted(v.items(),key=lambda z:(z[1],z[0]))];add('2017年12月，按客户州统计全部状态订单量，列出最低五名、订单量及名次，边界并列全部保留。',[r],[x for x in rows if x['rank']<=5])
    for a,b in [('2017-10','2017-11'),('2017-11','2017-12'),('2018-01','2018-02'),('2018-06','2018-07')]:
        r0,r1=reference(o,'total_orders',a,dim='state'),reference(o,'total_orders',b,dim='state');v0,v1=vals(r0),vals(r1)
        if v0.keys()==v1.keys() and sum(v0.values())!=sum(v1.values()):break
    else:raise ValueError('no shared state set')
    d={g:v1[g]-v0[g] for g in v0};net=sum(d.values());add(f'{a}与{b}全站各州总订单量净变化多少？请展示每州变化量及净变化贡献率、总净变化分母，允许负贡献。',[r0,r1],{'total_delta':net,'rows':[{'group':g,'delta':x,'contribution_pct':100*x/net} for g,x in sorted(d.items())]})
    a,b='2018-01','2018-02';state='RJ';refs=[reference(o,m,t,state=state,dim='group_name',delivery=True) for t in (a,b) for m in ('review_count','negative_count')];n0,k0,n1,k1=map(vals,refs);assert n0.keys()==k0.keys()==n1.keys()==k1.keys() and len(n0)==4 and min(*n0.values(),*n1.values())>0
    w0={g:n/sum(n0.values()) for g,n in n0.items()};w1={g:n/sum(n1.values()) for g,n in n1.items()};p0={g:100*k0[g]/n for g,n in n0.items()};p1={g:100*k1[g]/n for g,n in n1.items()};wi=sum((w0[g]+w1[g])/2*(p1[g]-p0[g]) for g in n0);st=sum((p0[g]+p1[g])/2*(w1[g]-w0[g]) for g in n0);old=100*sum(k0.values())/sum(n0.values());new=100*sum(k1.values())/sum(n1.values());assert abs(new-old-wi-st)<1e-9
    add('RJ州客户2018年1月和2月有效已送达且配送时间非负订单的条件差评率，按[0,3]、(3,7]、(7,14]、大于14天四组，用有效评价记录数权重作对称中点分解，给出两期率、净变化、组内效应与结构效应（百分点），不作因果解释。',refs,{'base_rate_pct':old,'current_rate_pct':new,'delta_pp':new-old,'within_pp':wi,'structure_pp':st})
    return {'note':'额外手工验收题；独立Pandas CSV参考答案，未进行额外SQLite审计，非外部盲测。不可替代冻结正式集。','cases':cases}
if __name__=='__main__':
    path=Path(__file__).with_name('report_acceptance_cases.json');path.write_text(json.dumps(build(),ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8');print(path)
