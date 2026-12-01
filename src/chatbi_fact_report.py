"""Fact-reference reporting: no model-supplied numbers or free prose published.
Only current-turn trusted computations or explicitly selected query evidence.
A recovered report does not certify model intent or task completeness.
"""
import json, re
from .chatbi_conclusion import fmt, label, scope_text, derived_unit, unique_pairs, FIELDS

REVISION='fact-report-1'
PROMPT='''\n【最终报告】数据任务最后只返回 JSON {"reports":[...]}，1至20个引用，不要复述数值、行号、字段或自然语言；不加Markdown代码围栏、解释、重复引用或虚构ID。最后检查原问题每个交付要求，不能用原始取数表替代用户明确要求的派生分析。分析工具成功后用 {"type":"fact","fact_id":"实际D编号"}，程序展示完整派生表（比较、排名、占比含分母、贡献含总净变化、配送分解、极值比较）。标准取数用 {"type":"values","evidence_id":"实际证据编号","metric":"指标ID"}，程序展示对应全表。非标准/仅画图用 {"type":"table","evidence_id":"实际证据编号"}（只展示证据，不认证分析结论）。可组合多个引用，覆盖所有用户要求，不选无关事实。必须先获得可信数据和计算事实，不自行计算。无数据的闲聊、澄清仍自然回答；数据任务不得输出自由文字。'''

def display_period(value):
    text=str(value)
    m=re.fullmatch(r'(20\d{2}-(?:0[1-9]|1[0-2]))~\1',text)
    return m.group(1) if m else text.replace('~',' 至 ') if re.fullmatch(r'20\d{2}-\d{2}~20\d{2}-\d{2}',text) else text

NAMES={'compare':'跨期比较','rank':'排名','share':'占比','describe':'描述统计','extrema':'极值比较','contribution':'净变化贡献','delivery_decomposition':'配送结构分解'}
DIRECTIONS={'increase':'上升','decrease':'下降','unchanged':'不变'}
BINS_DISPLAY={'0-3天':'[0,3]天','3-7天':'(3,7]天','7-14天':'(7,14]天','14天以上':'>14天'}

def table(headers,rows):
    return '| '+' | '.join(headers)+' |\n| '+' | '.join(['---']*len(headers))+' |\n'+'\n'.join('| '+' | '.join(str(x).replace('|','\\|').replace('\n',' ') for x in r)+' |' for r in rows)

def render_fact(bank,f):
    op=f['kind'];rows=f['rows'];mid=f['metric'];unit=f['unit'];name=label(bank,mid)
    if op not in NAMES or not rows or len(rows)>100:raise ValueError('派生报告类型或行数不支持')
    # Human-facing labels only; underlying periods, source scopes and fact IDs remain unchanged.
    groups={}
    for s in sorted(f['source_scopes'],key=lambda x:x['periods']):
        key=(s['customer_state'],s['dimension'])
        periods=groups.setdefault(key,[])
        for pair in s['periods']:
            if pair not in periods:periods.append(pair)
    dims={'state':'客户州','category':'商品品类','group_name':'配送时长'}
    scopes=' / '.join(scope_text(sorted(periods),state,None)+('；按'+dims.get(dim,str(dim))+'分组' if dim else '') for (state,dim),periods in groups.items())
    def field(r,k):return fmt(r[k],derived_unit(f,k))
    if op=='compare':
        r=rows[0];text=f"{display_period(r['base_period'])}：{field(r,'base')}；{display_period(r['current_period'])}：{field(r,'current')}。{DIRECTIONS[r['direction']]}，净变化 {field(r,'delta')}，相对变化 {field(r,'relative_pct')}。"
    elif op=='extrema':
        r=rows[0];high='、'.join(display_period(g) for g in r['max_groups']);low='、'.join(display_period(g) for g in r['min_groups'])
        text=f"最高：**{high}**，{field(r,'max')}；最低：**{low}**，{field(r,'min')}。差值 **{field(r,'range')}**，相对高出 **{field(r,'relative_pct')}**（以最低值为分母）。"
    elif op=='rank':
        direction='降序' if '排名方向：降序' in f['note'] else '升序'
        text=direction+'排名（返回分组范围，边界并列保留）：\n\n'+table(['名次','分组','指标值','并列组数'],[(r['rank'],display_period(r['group']),field(r,'value'),r['ties']) for r in rows])
    elif op=='share':
        text='合计（分母）：**'+field(rows[0],'observed_total')+'**。\n\n'+table(['分组','指标值','占比'],[(display_period(r['group']),field(r,'value'),field(r,'share_pct')) for r in rows])
    elif op=='contribution':
        text=f"{display_period(rows[0]['base_period'])} → {display_period(rows[0]['current_period'])}；总净变化（分母）：**{field(rows[0],'total_delta')}**。\n\n"+table(['分组','基期','本期','净变化','净变化贡献率'],[(r['group'],field(r,'base'),field(r,'current'),field(r,'delta'),field(r,'contribution_pct')) for r in rows])
    elif op=='delivery_decomposition':
        r=rows[-1]
        if r['group']!='TOTAL':raise ValueError('缺少分解合计')
        text=f"{display_period(r['base_period'])}：{field(r,'base_rate_pct')}；{display_period(r['current_period'])}：{field(r,'current_rate_pct')}。净变化 **{field(r,'delta_pp')}**，组内效应 **{field(r,'within_pp')}**，结构效应 **{field(r,'structure_pp')}**。\n\n"+table(['配送分组','基期评价权重','本期评价权重','基期条件差评率','本期条件差评率','组内效应','结构效应'],[(BINS_DISPLAY.get(z['group'],z['group']),*[field(z,k) for k in ('base_review_weight_pct','current_review_weight_pct','base_rate_pct','current_rate_pct','within_pp','structure_pp')]) for z in rows[:-1]])
    else:
        text=table(['统计量','数值'],[(FIELDS[op][k],field(rows[0],k)) for k in FIELDS[op]])
    from .chatbi_business_insights import insight
    summary=insight(f)
    if summary:
        idx=text.find('\n\n| ')
        if idx>=0:text=text[:idx]+'\n\n**业务洞察**：'+summary+text[idx:]
        else:text=text+'\n\n**业务洞察**：'+summary
    return {'fact_id':f['fact_id'],'evidence_ids':f['source_evidence_ids'],'text':f"**{name} · {NAMES[op]}**（{scopes}） [事实 {f['fact_id']}]\n\n{text}\n\n口径：{f['note']}"}

def render_values(bank,eid,mid,allowed):
    x=bank.source(eid,mid)
    # An aligned view is only valid if the real underlying source is allowed.
    if x['eid'] not in allowed:raise ValueError('底层证据未在本轮使用')
    if x['expected'] is not None and set(x['data'])!=x['expected']:raise ValueError('请求分组缺失')
    rows=[(display_period(g) if g!='ALL' else '整体',fmt(v,x['unit'])) for g,v in x['data'].items()]
    text=f"**{label(bank,mid)}**（{scope_text(x['periods'],x['state'],x['dimension'])}） [证据 {x['eid']}]\n\n"+table(['分组','数值'],rows)
    if any(not v['complete_time_coverage'] for v in x['cells'].values()):text+='\n\n时间覆盖存在限制。'
    return {'fact_id':None,'evidence_ids':[x['eid']],'text':text,'value_metric':mid}

def parse(text):
    if not isinstance(text,str) or len(text)>24000:raise ValueError('报告引用格式或长度无效')
    d=json.loads(text,object_pairs_hook=unique_pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('非有限JSON值')))
    if not isinstance(d,dict) or set(d)!={'reports'} or not isinstance(d['reports'],list) or not 1<=len(d['reports'])<=20:raise ValueError('报告须为含1至20个reports引用的JSON对象')
    return d['reports']

def verify(text,bank,allowed):
    checked=[];sections=[];seen=set();used=set();tables=[]
    try:
        for r in parse(text):
            if not isinstance(r,dict):raise ValueError('报告引用不是对象')
            typ=r.get('type')
            if typ=='fact':
                if set(r)!={'type','fact_id'} or not isinstance(r['fact_id'],str):raise ValueError('事实引用字段非法')
                fid=r['fact_id'];f=bank.derived.get(fid)
                if not f or not set(f['source_evidence_ids'])<=allowed:raise ValueError('事实不存在或来源未在本轮使用')
                key=(typ,fid);s=render_fact(bank,f);sections.append(s);used.update(s['evidence_ids'])
                checked.append({**r,'source_evidence_ids':s['evidence_ids']})
            elif typ in ('values','table'):
                if set(r)!=({'type','evidence_id','metric'} if typ=='values' else {'type','evidence_id'}):raise ValueError('证据引用字段非法')
                eid=r['evidence_id']
                if not isinstance(eid,str) or eid not in allowed or eid not in bank.registry:raise ValueError('证据未在本轮使用')
                if typ=='values':
                    if not isinstance(r['metric'],str):raise ValueError('指标非法')
                    s=render_values(bank,eid,r['metric'],allowed);key=(typ,s['evidence_ids'][0],r['metric']);sections.append(s);used.update(s['evidence_ids'])
                else:key=(typ,eid);tables.append(eid);used.add(eid)
                checked.append(r)
            else:raise ValueError('未知报告引用类型')
            if key in seen:raise ValueError('重复报告引用')
            seen.add(key)
        return {'revision':REVISION,'status':'verified_fact_report' if sections else 'evidence_only','claims':checked,'sections':sections,'tables':tables,'used_evidence_ids':sorted(used)}
    except (ValueError,TypeError,KeyError,ArithmeticError,IndexError,RecursionError) as e:
        return {'revision':REVISION,'status':'evidence_only_fallback','claims':[],'sections':[],'tables':[],'used_evidence_ids':[],'error':str(e)[:180] if isinstance(e,ValueError) else type(e).__name__}

def recover(bank,allowed):
    """Only program-generated facts; never repair/interpret invalid model content."""
    out=[]
    for f in bank.derived.values():
        if set(f['source_evidence_ids'])<=allowed:
            try:out.append(render_fact(bank,f))
            except (ValueError,TypeError,KeyError,ArithmeticError,IndexError):continue
    return out

def finalize(candidate,bank,allowed,plan,premises,views,*,model_final,enable_contract):
    """Compose reports from checked references, then independently evaluate declared tasks.
    Recovery is partial even when it renders all available facts: never certifies the failed candidate.
    """
    from .chatbi_answer_contract import complete
    result=verify(candidate,bank,allowed) if model_final else {'revision':REVISION,'status':'incomplete','claims':[],'sections':[],'tables':[],'used_evidence_ids':[],'error':'模型未返回完整报告引用'}
    # An evidence-only reference must point to a table actually in the displayed views.
    if set(result['tables'])-{v['id'] for v in views}:
        result.update(status='evidence_only_fallback',claims=[],sections=[],tables=[],used_evidence_ids=[],error='引用的证据表未进入展示结果')
    original=result['status'];result['candidate_status']=original
    sections=result.pop('sections');extra=[];seen={s['fact_id'] for s in sections if s['fact_id']}
    coverage=None
    if enable_contract:
        coverage=complete(bank,allowed,plan,premises,views,renderer=render_fact)
        coverage.pop('answer');result['completeness']=coverage
        for o in coverage['obligations']+coverage['premise_supplements']:
            if o.get('status','satisfied')!='satisfied':continue
            fid=o['fact_id']
            if fid and fid in seen:continue
            # Raw value tables already selected by reference should not be repeated.
            if not fid and o.get('requirement',{}).get('operation')=='values':
                if any(not s['fact_id'] and s['evidence_ids']==o['evidence_ids'] for s in sections):continue
                a=o['requirement']
                # Full contribution table includes both raw group values; don't repeat them.
                if len(o['evidence_ids'])==2 and any(
                    f['kind']=='contribution' and f['metric']==a['metric'] and set(f['source_evidence_ids'])==set(o['evidence_ids'])
                    and f['fact_id'] in seen for f in bank.derived.values()):continue
            extra.append(o);seen.add(fid) if fid else None
    bad=original in ('evidence_only_fallback','incomplete')
    recovered=[]
    omitted_analysis=not bad and bool(bank.derived) and not any(s.get('fact_id') for s in sections+extra)
    if bad or omitted_analysis:
        for s in recover(bank,allowed):
            if s['fact_id'] not in seen:recovered.append(s);seen.add(s['fact_id'])
    all_sections=sections+extra+recovered
    covered=[bank.derived[s['fact_id']] for s in all_sections if s.get('fact_id') in bank.derived and bank.derived[s['fact_id']]['kind']=='contribution']
    all_sections=[s for s in all_sections if not (s.get('requirement',{}).get('operation')=='values' and len(s['evidence_ids'])==2 and any(f['metric']==s['requirement']['metric'] and set(f['source_evidence_ids'])==set(s['evidence_ids']) for f in covered))]
    # A full share report includes the same complete raw value table and denominator.
    shares=[bank.derived[s['fact_id']] for s in all_sections if s.get('fact_id') in bank.derived and bank.derived[s['fact_id']]['kind']=='share']
    def redundant_values(s):
        a=s.get('requirement',{})
        mid=s.get('value_metric') or (a.get('metric') if a.get('operation')=='values' else None)
        return not s.get('fact_id') and mid is not None and any(f['metric']==mid and set(f['source_evidence_ids'])==set(s['evidence_ids']) for f in shares)
    all_sections=[s for s in all_sections if not redundant_values(s)]
    result['rendered_fact_ids']=list(dict.fromkeys(s['fact_id'] for s in all_sections if s.get('fact_id')))
    result['recovered_fact_ids']=[s['fact_id'] for s in recovered]
    result['used_evidence_ids']=sorted(set(result['used_evidence_ids'])|{i for s in all_sections for i in s['evidence_ids']})
    if bad:
        if all_sections:result['status']='recovered_fact_report'
        answer='**模型报告引用未通过核验或未完整返回。** 未发布模型候选内容；以下仅展示已有证据支持的程序计算，不能认定全部用户需求已完成。'
    elif omitted_analysis and recovered:
        result['status']='supplemented_fact_report'
        answer='**模型未引用已经计算的分析事实。** 下列程序结果为自动补充，尚未确认用户意图覆盖。'
    elif all_sections:
        result['status']='verified_fact_report'
        answer='**程序核对的分析结果**'
    else:answer='已取得下方数据证据；本轮仅展示数据，不认证额外分析结论。'
    if all_sections:answer+='\n\n'+'\n\n'.join(s['text'] for s in all_sections)
    if coverage and coverage['status']=='incomplete_declared_contract':
        answer+='\n\n未完成的声明任务：'+'；'.join(o['requirement']['operation']+' / '+o['requirement']['metric']+'：'+o['reason'] for o in coverage['obligations'] if o['status']=='missing')+'。'
    if coverage and coverage['status']=='satisfied_declared_contract':answer+='\n\n程序已满足模型声明的任务契约；不证明该契约覆盖全部用户意图。'
    else:answer+='\n\n本轮未确认全部用户意图的覆盖情况。'
    answer+=' 数值展示最多保留两位小数；不证明源数据绝对正确或因果关系。'
    result['answer']=answer
    return result
