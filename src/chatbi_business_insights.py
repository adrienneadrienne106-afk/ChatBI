"""Deterministic descriptive insights from already checked facts only.
No LLM, no SQL, no causal or unsupported global claims.
"""
from .chatbi_fact_bank import dec
from .chatbi_conclusion import fmt,derived_unit

def group_text(g):
    return str(g).replace('|','\\|').replace('\n',' ')

def signed(v,u):
    return ('+' if dec(v)>0 else '')+fmt(v,u)

def contribution_totals(f):
    rows=f['rows'];base=sum(dec(r['base']) for r in rows);current=sum(dec(r['current']) for r in rows);delta=current-base
    if not all(dec(r['total_delta'])==delta and dec(r['delta'])==dec(r['current'])-dec(r['base']) for r in rows):raise ValueError('贡献合计不一致')
    return base,current,delta,delta*100/base if base else None

def insight(f):
    kind=f['kind'];rows=f['rows'];u=f['unit']
    if kind=='contribution':
        b,c,d,rel=contribution_totals(f)
        text=f'返回分组合计由 {fmt(b,u)} 变为 {fmt(c,u)}，净变化 {signed(d,u)}。'
        if rel is not None:text+=f' 相对变化 {signed(rel,"%")}。'
        pos=[r for r in rows if dec(r['delta'])>0];neg=[r for r in rows if dec(r['delta'])<0]
        for group,title,select in [(pos,'最大正向变化',max),(neg,'最大负向变化',min)]:
            if group:
                value=select(dec(r['delta']) for r in group);tied=[r for r in group if dec(r['delta'])==value];names='、'.join(group_text(r['group']) for r in tied)
                text+=f' {title}为 {names}（各 {signed(value,u)}'
                if tied[0]['contribution_pct'] is not None:text+=f'，各占净变化 {fmt(tied[0]["contribution_pct"],"%")} '
                text+='）。'
        return text
    if kind=='delivery_decomposition':
        total=rows[-1];groups=rows[:-1]
        if total['group']!='TOTAL' or not groups:return ''
        w,s,d=(dec(total[k]) for k in ('within_pp','structure_pp','delta_pp'))
        text=f'组内效应 {signed(w,"百分点")}，结构效应 {signed(s,"百分点")}。'
        if d:
            same=[(x,n) for x,n in ((w,'组内效应'),(s,'结构效应')) if x*d>0]
            if same:
                best=max(abs(x) for x,n in same);text+='与总体变化方向一致且绝对值最大的分解项为'+'、'.join(n for x,n in same if abs(x)==best)+'。'
        for field,title in [('within_pp','组内效应'),('structure_pp','结构效应')]:
            for sign,word in [(1,'正向'),(-1,'负向')]:
                eligible=[r for r in groups if dec(r[field])*sign>0]
                if eligible:
                    value=max((dec(r[field]) for r in eligible),key=abs);names='、'.join(group_text(r['group']) for r in eligible if dec(r[field])==value)
                    text+=f' {title}最大{word}分组：{names}（各 {signed(value,"百分点")}）。'
                    tied=[r for r in eligible if dec(r[field])==value]
                    if len(tied)==1:
                        r=tied[0];a,b=('base_review_weight_pct','current_review_weight_pct') if field=='structure_pp' else ('base_rate_pct','current_rate_pct')
                        text+=f' 该组'+('评价权重' if field=='structure_pp' else '条件差评率')+f'由 {fmt(r[a],"%")} 变为 {fmt(r[b],"%")}。'
        return text+' 仅为描述性分解，不代表因果效应。'
    if kind=='share':
        best=max(dec(r['share_pct']) for r in rows);names='、'.join(group_text(r['group']) for r in rows if dec(r['share_pct'])==best)
        return f'返回分组中占比最高的是 {names}（各 {fmt(best,"%")}）。'
    if kind=='rank':
        first=[r for r in rows if r['rank']==1]
        if first:return '返回排名首位：'+'、'.join(group_text(r['group']) for r in first)+f'（各 {fmt(first[0]["value"],u)}）。'
    return ''
