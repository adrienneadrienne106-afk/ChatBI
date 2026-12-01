"""Bounded completion of an LLM-declared analysis contract, not intent certification.
Only deterministic existing evidence; no SQL or model calls. Fail closed on ambiguity.
"""
from .chatbi_sql_compiler import RULES, STATES, canonical_periods
from .chatbi_fact_bank import dec, duration
from .chatbi_conclusion import fmt, label, scope_text, derived_unit, FIELDS

REVISION='answer-contract-2'
OPS=('values','compare','rank','share','describe','extrema','contribution','delivery_decomposition','chart')
PROMPT='''\n【分析任务完整性】比较、排名、占比、分布、贡献、配送结构分解或组合任务，先调用 declare_analysis，按用户所需逐项声明 operation、metric、periods、grain、dimension、customer_state；无维度/州用null。可与首批查询并行，但声明须排在查询前。compare/contribution/delivery_decomposition 使用两个不重叠的独立期间（即使SQL按月一次查询）；rank须声明top_k/order；其余不要加排名参数。简单取数可直接查询，未声明则不认证任务完整性。全年目标季度在可比季度中的名次使用专用rank_quarter，不声明普通rank。模型仍负责理解意图，声明不可事后修改。程序会复用本轮可信证据补全已声明分析，无需为同一分析再次调用工具；必要时自行查询所需证据，不能省略用户条件。仅凭正确原始数值不代表已完成排名或比较。图表用reuse_evidence的chart=true，未知/不支持的分析明确说明。每项用户交付要求都必须对应操作，不把取数values当作已经完成分析。比如分组数值及其占比/合计分母应声明share（该事实包含三者），跨期贡献表包含基期本期值及净变化，不另声明重复values；多个分析目标如排名及占比应分别声明。最高/最低分组及两者差值、相对差异使用extrema（同一完整分组集合，不需要预知极值月份），不要只声明rank；结构分解事实同时包含确定性主要来源解读。先核对期间、对象、维度、指标、分母和输出形式，不能仅声明取数。最终仍遵循claims契约。'''

def validate(items,*,implicit_delivery_dimension=False):
    if not isinstance(items,list) or not 1<=len(items)<=4:raise ValueError('声明1至4项分析任务')
    out=[]
    for a in items:
        required={'operation','metric','periods','grain','dimension','customer_state'}
        if not isinstance(a,dict) or not required<=set(a) or set(a)-required-{'top_k','order'}:raise ValueError('分析契约字段不合法')
        if implicit_delivery_dimension and a.get('operation')=='delivery_decomposition' and a.get('dimension') is None:
            a={**a,'dimension':'group_name'}
        op,mid,g,d,s=(a[k] for k in ('operation','metric','grain','dimension','customer_state'))
        if any(not isinstance(x,str) for x in (op,mid,g)) or op not in OPS or g not in ('period','month','quarter','year') or d not in (None,'state','category','group_name') or s is not None and (not isinstance(s,str) or s not in STATES):raise ValueError('分析契约参数不合法')
        ps=canonical_periods(a['periods']);pair=op in ('compare','contribution','delivery_decomposition')
        if pair and (len(ps)!=2 or tuple(a['periods'][0])!=ps[0] or duration(ps[0])!=duration(ps[1])):raise ValueError('跨期分析需先后等长的两个期间')
        if op=='delivery_decomposition':
            if mid!='conditional_negative_review_rate' or d!='group_name' or g not in ('period','month') or g=='month' and any(p[0]!=p[1] for p in ps):raise ValueError('配送分解契约不合法')
        elif mid not in RULES or d=='group_name' or d=='category' and mid!='sales_amount':raise ValueError('暂不支持该分析指标或维度契约')
        if op=='compare' and d is not None or op=='contribution' and d not in ('state','category') or d in ('state','category') and g!='period':raise ValueError('分析粒度与维度不兼容')
        if op=='rank':
            if type(a.get('top_k')) is not int or not 1<=a['top_k']<=100 or a.get('order') not in ('asc','desc'):raise ValueError('排名需要方向和Top-K')
        elif 'top_k' in a or 'order' in a:raise ValueError('非排名任务不接受排名参数')
        normalized={**a,'periods':[list(p) for p in ps]}
        if normalized in out:raise ValueError('重复分析任务')
        out.append(normalized)
    return out

def sources(bank,allowed,a):
    out={}
    for eid in sorted(allowed):
        try:
            x=bank.source(eid,a['metric'])
            if x['eid'] not in allowed or x['dimension']!=a['dimension'] or x['state']!=a['customer_state']:continue
            out[x['eid']]=x
        except (ValueError,TypeError,KeyError,ArithmeticError):continue
    return list(out.values())

def one(xs):
    if len(xs)!=1:raise ValueError('缺少唯一匹配的可信证据（或存在多份候选）')
    return xs[0]

def derive(bank,allowed,a,views,renderer=None):
    op,mid,g=a['operation'],a['metric'],a['grain'];ps=canonical_periods(a['periods'])
    xs=sources(bank,allowed,a) if op!='delivery_decomposition' else []
    if op=='compare':
        # Match each target cell by exact underlying interval, never aggregate monthly ratios.
        choices=[]
        for p in ps:
            choices.append(one([(x,key) for x in xs for key,period in x['group_periods'].items() if period==p and (x['grain']==g or {x['grain'],g}=={'period','month'} and p[0]==p[1])]))
        (b,bg),(c,cg)=choices
        f=bank.analyze(op,c['eid'],mid,base_evidence_id=b['eid'],base_group=bg,current_group=cg)
    elif op=='contribution':
        b,c=[one([x for x in xs if x['periods']==(p,) and x['grain']==g]) for p in ps]
        f=bank.analyze(op,c['eid'],mid,base_evidence_id=b['eid'])
    elif op=='delivery_decomposition':
        ds=[]
        for eid in sorted(allowed):
            try:
                x=bank.delivery(eid)
                if x['state']==a['customer_state'] and x['grain']==g:ds.append(x)
            except (ValueError,TypeError,KeyError,ArithmeticError):continue
        choices=[]
        for p in ps:
            choices.append(one([(x,p[0] if g=='month' else 'ALL') for x in ds if (g=='month' and x['periods'][0][0]<=p[0]<=x['periods'][0][1]) or (g=='period' and x['periods']==(p,))]))
        (b,bg),(c,cg)=choices
        f=bank.analyze(op,c['eid'],mid,base_evidence_id=b['eid'],base_group=bg,current_group=cg)
    else:
        exact=[x for x in xs if x['periods']==ps and x['grain']==g]
        if op in ('values','chart'):
            # A split pair covers precisely two requested intervals, not one combined interval.
            # No aggregation, coercion, or selection between ambiguous candidates.
            chosen=[one(exact)] if exact else [one([x for x in xs if x['periods']==(p,) and x['grain']==g]) for p in ps]
            sections=[]
            for x in chosen:
                if x['expected'] is not None and set(x['data'])!=x['expected']:raise ValueError('请求分组不完整')
                matching=[v for v in views if v.get('id')==x['eid'] or isinstance(v.get('source_evidence_ids'),dict) and v['source_evidence_ids'].get(mid)==x['eid']]
                if not matching or op=='chart' and not any(v.get('chart') is True for v in matching):raise ValueError('请求的数据表或图表未进入展示结果')
                if renderer is not None and op=='values':
                    from .chatbi_fact_report import render_values
                    sections.append(render_values(bank,x['eid'],mid,allowed)['text'])
                else:
                    text=f"{label(bank,mid)}（{scope_text(x['periods'],a['customer_state'],a['dimension'])}）：已提供{len(x['data'])}组数据{'及图表展示指令' if op=='chart' else '表格'}。"
                    if op=='values' and len(x['data'])<=8:
                        text+=' '+ '；'.join(f"{key if key!='ALL' else '整体'}：{fmt(v,x['unit'])}" for key,v in x['data'].items())+'。'
                    text+=' [证据 '+x['eid']+']'
                    if any(not z['complete_time_coverage'] for z in x['cells'].values()):text+=' 时间覆盖存在限制。'
                    sections.append(text)
            return {'evidence_ids':[x['eid'] for x in chosen],'text':'\n\n'.join(sections),'fact_id':None}
        x=one(exact)
        f=bank.analyze(op,x['eid'],mid,**({'top_k':a['top_k'],'order':a['order']} if op=='rank' else {}))
    return (renderer or render)(bank,f)

def render(bank,f):
    op=f['kind'];rows=f['rows'];mid=f['metric'];unit=f['unit'];name=label(bank,mid)
    scopes=' / '.join(scope_text(s['periods'],s['customer_state'],s['dimension']) for s in f['source_scopes'])
    if op=='compare':
        r=rows[0];text=f"{name}：{r['base_period']} 为 {fmt(r['base'],unit)}，{r['current_period']} 为 {fmt(r['current'],unit)}，{fmt(r['direction'])}，净变化 {fmt(r['delta'],derived_unit(f,'delta'))}，相对变化 {fmt(r['relative_pct'],'%')}。"
    elif op=='rank':
        text=f"{name}（{'降序' if '排名方向：降序' in f['note'] else '升序'}；返回分组范围）："+'；'.join(f"第{r['rank']}名 {r['group']}，{fmt(r['value'],unit)}" for r in rows[:20])+'。'
        if len(rows)>20:text+=f'其余名次见完整派生事实表（共{len(rows)}组）。'
    elif op=='extrema':
        r=rows[0];text=f"{name}：最高 {'、'.join(r['max_groups'])} {fmt(r['max'],unit)}；最低 {'、'.join(r['min_groups'])} {fmt(r['min'],unit)}；差值 {fmt(r['range'],derived_unit(f,'range'))}；相对差异 {fmt(r['relative_pct'],'%')}。"
    elif op=='delivery_decomposition':
        r=rows[-1];text=f"{name}：{fmt(r['base_rate_pct'],'%')} → {fmt(r['current_rate_pct'],'%')}，净变化 {fmt(r['delta_pp'],'百分点')}，组内效应 {fmt(r['within_pp'],'百分点')}，结构效应 {fmt(r['structure_pp'],'百分点')}。"
    elif op in ('share','contribution'):
        field='share_pct' if op=='share' else 'contribution_pct';text=f"{name}（{FIELDS[op][field]}）："+'；'.join(f"{r['group']} {fmt(r[field],'%')}" for r in rows[:20])+'。'
        if len(rows)>20:text+=f'其余分组见完整派生事实表（共{len(rows)}组）。'
    else:
        text=f"{name}："+'；'.join(f"{FIELDS[op][key]} {fmt(v,derived_unit(f,key))}" for key,v in rows[0].items() if key in FIELDS[op])+'。'
    return {'fact_id':f['fact_id'],'evidence_ids':f['source_evidence_ids'],'text':text+'（'+scopes+'） [事实 '+f['fact_id']+']\n口径：'+f['note']}

def complete(bank,allowed,plan,premises,views,renderer=None):
    """Return independent status and deterministic supplementation; no model prose."""
    obligations=[];texts=[];seen=set()
    for a in plan or []:
        try:
            result=derive(bank,allowed,a,views,renderer=renderer)
            obligations.append({'requirement':a,'status':'satisfied',**result})
            texts.append(result['text']);seen.add(result['fact_id'])
        except (ValueError,TypeError,KeyError,ArithmeticError,IndexError) as exc:
            obligations.append({'requirement':a,'status':'missing','reason':str(exc)[:180]})
    # A validated premise is useful even without an explicit plan. Recompute from trusted cells.
    supplements=[]
    for p in premises:
        if p.get('verdict')!='supported' or not set(p['evidence_ids'])<=allowed:continue
        a={'operation':'compare','metric':p['metric'],'periods':[p['base_period'],p['current_period']],'grain':'period','dimension':None,'customer_state':None}
        try:
            result=derive(bank,set(p['evidence_ids']),validate([a])[0],views,renderer=renderer)
            if result['fact_id'] not in seen:
                supplements.append(result);texts.append(result['text']);seen.add(result['fact_id'])
        except (ValueError,TypeError,KeyError,ArithmeticError,IndexError):continue
    status='not_declared' if not plan else 'satisfied_declared_contract' if all(x['status']=='satisfied' for x in obligations) else 'incomplete_declared_contract'
    if any(x['status']=='missing' for x in obligations):
        texts.append('未完成的声明任务：'+'；'.join(x['requirement']['operation']+' / '+x['requirement']['metric']+'：'+x['reason'] for x in obligations if x['status']=='missing')+'。不能视为完整分析。')
    if plan:texts.append('完整性仅针对模型声明的分析契约，不证明该契约覆盖全部用户意图。')
    return {'revision':REVISION,'status':status,'obligations':obligations,'premise_supplements':supplements,'answer':'\n\n'.join(texts)}
