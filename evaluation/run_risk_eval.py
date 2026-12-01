"""Replay fixed SQL against read-only MySQL. No LLM/API. Baseline vs adaptive.
The four correct Unknowns are V613 regression cases, plus four deliberately
wrong variants. Report actual guard outcomes rather than force a pass.
"""
import argparse,json,os,sys
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.chatbi_cli import load_knowledge
from src.chatbi_main_agent import make_spec
from src.chatbi_sql_compiler import scope_for
from src.chatbi_query_v6 import query
from src.chatbi_risk_execution import Budget
from src.chatbi_sessions_v6 import dump

def cases():
    original=json.loads((ROOT/'evaluation'/'semantic_challenge_v613.json').read_text(encoding='utf8'))['cases']
    fixed=[x for x in original if x['id'] in ('S57','S58','S59','S60')]
    changes={
        'S57':('COUNT(*)','COUNT(*) + 1'),
        'S58':('/86400.0','/43200.0'),
        'S59':('<= 2','<= 3'),
        'S60':('SUM(c.revenue)','SUM(c.revenue) * 2'),
    }
    bad=[]
    for c in fixed:
        a,b=changes[c['id']];assert a in c['sql'],c['id'];bad.append({**c,'id':c['id']+'-wrong','truth':'incorrect','sql':c['sql'].replace(a,b,1)})
    return fixed+bad

def main():
    p=argparse.ArgumentParser();p.add_argument('--live',action='store_true');p.add_argument('--limit',type=int,default=8);a=p.parse_args()
    if not a.live or a.limit<1:p.error('需要显式 --live；只读MySQL，无API调用')
    import sqlglot,pymysql
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False);pw=os.getenv('CHATBI_DB_PASSWORD')
    if not pw:p.error('请配置 CHATBI_DB_PASSWORD')
    k=load_knowledge();records=[];out=ROOT/'evaluation'/'runs'/('risk_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True)
    for c in cases()[:a.limit]:
        mid=c['metric'];s=scope_for(c['periods']);q=f'查询 {mid}，按下单时间 {dump(c["periods"])} 指定期间，统计粒度 {c["grain"]}。';spec=make_spec(mid,s,c['grain'],q)
        def gen(*args):return {'status':'query','sql':c['sql'],'interpretation':'固定SQL重放，不使用模型'}
        for variant in ('ast_only','adaptive'):
            budget=Budget() if variant=='adaptive' else None
            r=query(None,'replay',k,pw,q,generate_fn=gen,fast=True,focus=(mid,),confirmed_scope=s,query_spec=spec,semantic_mode='enforce',adaptive_budget=budget)
            rec={'id':c['id'],'truth':c['truth'],'variant':variant,'status':r['status'],'verification':r.get('sql_verification'),'risk':r.get('risk_execution'),'sql_attempts':sum(e.get('stage')=='database' for e in r.get('events',[])),'budget':budget.wire() if budget else None,'result':r}
            records.append(rec);print(c['id'],variant,r['status'],r.get('sql_verification'),(r.get('risk_execution') or {}).get('reference',{}).get('status','-'),flush=True)
    summary={}
    for variant in ('ast_only','adaptive'):
        rs=[r for r in records if r['variant']==variant];summary[variant]={'n':len(rs),'wrong_returned':sum(r['truth']=='incorrect' and r['status']=='success' for r in rs),'correct_blocked':sum(r['truth']=='correct' and r['status']!='success' for r in rs),'reference_matched':sum(r['verification']=='reference_result_matched' for r in rs),'reference_mismatch':sum((r.get('risk') or {}).get('reference',{}).get('status')=='mismatch' for r in rs),'sql_attempts':sum(r['sql_attempts'] for r in rs)}
    (out/'cases.json').write_text(dump(records),encoding='utf8');(out/'summary.json').write_text(dump({'note':'固定SQL重放，零真实模型调用；保留AST/安全门，失败重放相同SQL，不是模型修复能力实验；同一MySQL数据源两条计算路径，不是独立数据源或通用等价证明。','results':summary}),encoding='utf8');print(out)
if __name__=='__main__':main()
