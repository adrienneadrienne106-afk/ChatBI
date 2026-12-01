"""Additive presentation layer for ChatBI fact-report result dictionaries.
Does not execute SQL, call models, modify evidence, or change verification decisions.
"""
from __future__ import annotations
import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
import pandas as pd

STYLE = """<style>
.block-container {max-width: 1480px; padding-top: 3.15rem; padding-bottom: 6rem;}
[data-testid="stSidebar"] [data-testid="stSidebarContent"] {padding: .5rem .55rem;}
[data-testid="stSidebar"] h1 {font-size: 1.55rem; letter-spacing: -.025em;}
[data-testid="stSidebar"] button {width:100%; text-align:left; justify-content:flex-start;}
[data-testid="stChatMessage"] h3 {font-size:1.15rem; letter-spacing:-.01em;}
[data-testid="stChatMessage"] p {line-height:1.68;}
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] table th {border-top:1px solid rgba(128,145,165,.22);}
[data-testid="stAlert"] {border-radius:9px;}
[data-testid="stChatInput"] textarea {line-height:1.5;}
.chatbi-welcome {border:1px solid rgba(128,145,165,.24); border-radius:14px; padding:1.2rem 1.4rem; margin-bottom:.75rem; background:rgba(100,130,170,.045);}
[data-testid="stSidebar"] {border-right: 1px solid rgba(128,145,165,.22);}
[data-testid="stChatMessage"] {border: 1px solid rgba(128,145,165,.20); border-radius: 12px; padding: .85rem 1rem; margin-bottom: .65rem;}
[data-testid="stMetric"] {border: 1px solid rgba(128,145,165,.23); border-radius: 10px; padding: .75rem .9rem;}
[data-testid="stMetricLabel"] {font-size: .85rem;}
[data-testid="stMetricValue"] {font-size: 1.35rem; font-variant-numeric: tabular-nums;}
[data-testid="stMarkdownContainer"] table {width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: .92rem;}
[data-testid="stMarkdownContainer"] th {background: rgba(100,130,170,.09); font-weight: 600;}
[data-testid="stMarkdownContainer"] td, [data-testid="stMarkdownContainer"] th {padding: .6rem .75rem; border-bottom: 1px solid rgba(128,145,165,.20);}
[data-testid="stMarkdownContainer"] tr:nth-child(even) {background: rgba(100,130,170,.035);}
[data-testid="stExpander"] {border-radius: 10px;}
[data-testid="stChatInput"] {border-radius: 12px;}
.chatbi-eyebrow {font-size: .72rem; font-weight: 650; letter-spacing: .14em; color: #6483a8; margin: .15rem 0 .35rem;}
/* Override native Streamlit red without changing an existing user config. */
[data-testid="stBaseButton-primary"],button[kind="primary"] {background:#285DA8!important;border-color:#285DA8!important;color:#fff!important;}
[data-testid="stBaseButton-primary"]:hover,button[kind="primary"]:hover {background:#214D8B!important;border-color:#214D8B!important;}
[data-testid="stChatMessageAvatarUser"] {background:#285DA8!important;}
[data-testid="stAppDeployButton"],.stAppDeployButton {display:none!important;}
[data-testid="stSidebar"] button p {overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%;}
[data-testid="stSidebar"] button {min-height:2.15rem;padding:.35rem .6rem;}
[data-testid="stMetricValue"] {font-size:clamp(1.1rem,1.8vw,1.7rem);}
[data-testid="stHeading"] h1 {font-size:1.8rem;line-height:1.2;margin:0;}
[data-testid="stChatMessage"] [data-testid="stVerticalBlock"] {gap:.65rem;}
</style>"""

STATUS = {'success':'已返回结果', 'partial':'部分完成 / 待确认', 'clarify':'需要补充信息', 'unavailable':'当前数据无法支持', 'error':'执行未完成', 'failed':'执行未完成'}
VERIFY = {'verified_fact_report':'事实引用已核验', 'recovered_fact_report':'已从可信事实恢复', 'supplemented_fact_report':'已补充可信事实', 'verified_structured_claims':'数值断言已核验', 'evidence_only':'仅展示证据', 'evidence_only_fallback':'报告核验失败，已降级', 'incomplete':'报告不完整', 'disabled':'未启用结论核验', 'request_decision_unverified':'请求决策未独立核验','unverified_no_evidence':'未引用数据证据','program_premise_correction':'程序核验前提'}
COMPLETE = {'satisfied_declared_contract':'已满足声明的任务', 'incomplete_declared_contract':'部分声明任务未完成', 'not_declared':'未声明任务', 'not_evaluated':'未评价', 'not_recorded':'未记录'}
LABELS = {'total_orders':'总订单量','delivered_orders':'已送达订单量','sales_amount':'商品销售额','negative_review_rate':'差评率','conditional_negative_review_rate':'条件差评率','review_count':'有效评价数','negative_count':'差评数','delivery_rate':'订单送达率','average_review_score':'平均评分','average_fulfillment_days':'平均履约时长','state':'客户州','month':'月份','group_name':'分组','period':'期间'}
BINS = {'0-3天':0,'[0,3]天':0,'3-7天':1,'(3,7]天':1,'7-14天':2,'(7,14]天':2,'14天以上':3,'>14天':3,'(14,+∞)天':3}
# Only collapse exact duplicate month labels; never collapse actual ranges.
SAME_MONTH = re.compile(r'(?<!\d)(\d{4}-(?:0[1-9]|1[0-2]))(?:\s*[~～至—–]\s*|\s*\\~\s*|\s*~~\s*|(?=\d{4}-))\1(?!\d)')


def format_period_text(text: str) -> str:
    return SAME_MONTH.sub(r'\1', text)


def _dict(value):
    return value if isinstance(value, Mapping) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _known_ids(result):
    ids = {str(e.get('id')) for e in _list(result.get('evidence'))+_list(result.get('views')) if isinstance(e, Mapping) and e.get('id')}
    bank = _dict(result.get('fact_bank'))
    for f in _list(bank.get('derived_facts')) + _list(bank.get('raw_facts')):
        if isinstance(f, Mapping) and f.get('fact_id'):
            ids.add(str(f['fact_id']))
    return ids


def prepare_answer(result):
    """Presentation only. Keep warnings, units, scopes and all numerical content.
    Move exact known reference IDs from verified report heading suffixes to audit.
    The original answer stays available verbatim in the audit panel.
    """
    answer = result.get('answer')
    answer = str(answer) if answer is not None else ''
    v = _dict(result.get('conclusion_verification'))
    if v.get('revision') != 'fact-report-1':
        return answer
    ids = _known_ids(result)
    lines = []
    for line in answer.splitlines():
        # Never rewrite arbitrary user-facing free text or a table's data cells.
        if line.startswith('**') and not line.startswith('**模型报告'):
            line = re.sub(r'\s+\[(?:证据|事实) ([A-Za-z0-9-]+)\]$', lambda m: '' if m[1] in ids else m[0], line)
        # Do not strip caveats or change dates inside SQL/trace (not rendered here).
        if not line.lstrip().startswith('|'):
            line = format_period_text(line)
        else:
            # The first column is a period label only when the entire cell matches.
            cells=line.split('|')
            if len(cells)>2 and SAME_MONTH.fullmatch(cells[1].strip()):
                cells[1]=' '+format_period_text(cells[1].strip())+' '
                line='|'.join(cells)
        lines.append(line)
    return '\n'.join(lines)


def ordered_chart(view):
    """Return (records, label_field, numeric_fields, order) or None.
    Only chart when the existing view explicitly requests it. No new arithmetic.
    """
    if view.get('chart') is not True or view.get('truncated'):
        return None
    cols, rows = _list(view.get('columns')), _list(view.get('rows'))
    if len(cols)<2 or not rows or len(rows)>100 or any(not isinstance(c,str) for c in cols) or len(set(cols))!=len(cols):
        return None
    label = next((c for c in cols if c in ('group_name','month','period','state','category','year','quarter','day','group')),None)
    if not label:
        return None
    numeric = [c for c in _list(view.get('numeric')) if c in cols and c != label]
    if label=='group_name' and 'negative_review_rate' in numeric and all(isinstance(r,(list,tuple)) and len(r)==len(cols) and str(r[cols.index(label)]) in BINS for r in rows):
        numeric=['negative_review_rate']  # do not mix counts with percentages
    if len(numeric)!=1:
        return None  # mixed units stay in the table, not a misleading chart
    field=numeric[0]; records=[]
    for row in rows:
        if not isinstance(row,(list,tuple)) or len(row)!=len(cols): return None
        x=format_period_text(str(row[cols.index(label)]))
        try:
            d=Decimal(str(row[cols.index(field)]))
            if not d.is_finite(): return None
            y=float(d)
        except (InvalidOperation,ValueError,OverflowError): return None
        if not (-float('inf')<y<float('inf')): return None
        records.append({'label':x,'value':y})
    order=list(dict.fromkeys(r['label'] for r in records))
    if len(order)!=len(records): return None
    if all(x in BINS for x in order): order.sort(key=BINS.get)
    elif all(re.fullmatch(r'\d{4}-\d{2}(?:-\d{2})?',x) for x in order): order.sort()
    return records,label,field,order


def apply_style(st):
    st.markdown(STYLE, unsafe_allow_html=True) # fixed CSS, never interpolate model/user text


def render_header(st, title='ChatBI', subtitle='可信数据分析工作台'):
    st.title(title+' · '+subtitle)
    st.caption('ANALYTICS WORKSPACE  /  自然语言问数 · 统计分析 · 证据追溯')


def _show_table(st, e):
    cols,rows=_list(e.get('columns')),_list(e.get('rows'))
    if cols and rows:
        # Keep original precision and null values in evidence; no recalculation.
        st.dataframe(pd.DataFrame([r for r in rows if isinstance(r,(list,tuple)) and len(r)==len(cols)],columns=cols), hide_index=True,use_container_width=True)
    elif cols:
        st.caption('无返回记录。')
    if e.get('truncated'): st.warning('该证据已截断，不代表完整结果集。')


def _period_label(periods):
    if not isinstance(periods, (tuple,list)) or not periods:
        return '期间未记录'
    return '、'.join(str(p[0]) if isinstance(p,(tuple,list)) and len(p)==2 and p[0]==p[1] else ' 至 '.join(map(str,p)) if isinstance(p,(tuple,list)) and len(p)==2 else str(p) for p in periods)

def _chart_spec(records, order, label, field, title, *, horizontal=False):
    dims={'field':'label','type':'nominal','sort':order,'title':label,'axis':{'labelAngle':0}}
    vals={'field':'value','type':'quantitative','title':title,'scale':{'zero':True}}
    return {'mark':{'type':'bar','cornerRadius':3,'color':'#527BAA'},'height':min(560,max(210,len(order)*20)) if horizontal else 230,'encoding':{'x':vals if horizontal else dims,'y':dims if horizontal else vals,'tooltip':[{'field':'label','type':'nominal','title':label},{'field':'value','type':'quantitative','title':title}]}}


def _show_charts(st, result):
    seen=set(); charts=[]
    for v in _list(result.get('views')):
        if not isinstance(v,Mapping) or v.get('chart') is not True or v.get('id') in seen:continue
        seen.add(v.get('id'))
        c=ordered_chart(v)
        if c:charts.append((v,c));continue
        # Preserve multi-metric and scalar charts as separate axes, never mix units.
        cols,rows=_list(v.get('columns')),_list(v.get('rows'))
        measures=[x for x in _list(v.get('numeric')) if x in cols]
        if v.get('execution_path')=='deterministic_delivery_analysis':measures=[x for x in measures if x=='negative_review_rate']
        if v.get('truncated') or not rows or len(rows)>100:continue
        dims=[x for x in cols if x not in _list(v.get('numeric'))]
        for field in measures:
            try:
                records=[{'label':' / '.join(format_period_text(str(r[cols.index(d)])) for d in dims) if dims else str(i+1),'value':float(Decimal(str(r[cols.index(field)])))} for i,r in enumerate(rows)]
                order=[r['label'] for r in records]
                if len(set(order))!=len(order) or any(not (-float('inf')<r['value']<float('inf')) for r in records):continue
                if all(x in BINS for x in order):order.sort(key=BINS.get)
                charts.append((v,(records,dims[0] if len(dims)==1 else 'group_name',field,order)))
            except (ValueError,TypeError,IndexError,ArithmeticError):continue
    if not charts:return False
    st.markdown('### 数据可视化')
    for v,(data,label,field,order) in charts:
        title=LABELS.get(field,field)
        if v.get('execution_path')=='deterministic_delivery_analysis' and field=='negative_review_rate':title='条件差评率（%）'
        elif field in ('negative_review_rate','delivery_rate','conditional_negative_review_rate'):title+='（%）'
        st.caption(f"{title} · {_period_label(v.get('periods'))} · {v.get('customer_state') or '未限定客户州'}")
        if v.get('sql_verification') not in ('compiled_contract_and_safety_checked','reference_result_matched','bounded_business_contract_checked','aligned_compiler_evidence'):
            st.warning('此图来自查询证据，业务语义未完全确认。')
        spec=_chart_spec(data,order,LABELS.get(label,label),field,title,horizontal=len(order)>12)
        st.vega_lite_chart(pd.DataFrame(data),spec,use_container_width=True)
    return True


def _show_fact_chart(st,result):
    # Only use facts actually rendered by the verification protocol. No additional inference.
    cv=_dict(result.get('conclusion_verification')); rendered=set(cv.get('rendered_fact_ids') or [])
    facts=[f for f in _list(_dict(result.get('fact_bank')).get('derived_facts')) if f.get('fact_id') in rendered]
    if len(facts)>1:
        # For rank + extrema over the same source, use the rank chart without duplicating the extremes.
        if {f.get('kind') for f in facts}=={'rank','extrema'} and len({tuple(f.get('source_evidence_ids',[])) for f in facts})==1:facts=[f for f in facts if f['kind']=='rank']
    if len(facts)!=1:return
    f=facts[0];kind=f.get('kind');rows=f.get('rows') or [];title=LABELS.get(f.get('metric'),f.get('metric') or '')
    try:
        if kind=='share':pairs=[(r['group'],r['share_pct']) for r in rows];title+='占比（%）'
        elif kind=='rank':pairs=[(r['group'],r['value']) for r in rows];title+=' · '+str(f.get('unit',''))
        elif kind=='contribution':
            pos=sorted((r for r in rows if Decimal(r['delta'])>0),key=lambda r:Decimal(r['delta']),reverse=True)[:5];neg=sorted((r for r in rows if Decimal(r['delta'])<0),key=lambda r:Decimal(r['delta']))[:5]
            pairs=[(r['group'],r['delta']) for r in pos+neg];title+='净变化（正负各最多5组） · '+str(f.get('unit',''))
        elif kind=='compare':pairs=[(format_period_text(rows[0]['base_period']),rows[0]['base']),(format_period_text(rows[0]['current_period']),rows[0]['current'])];title+=' · '+str(f.get('unit',''))
        elif kind=='delivery_decomposition':pairs=[('组内效应',rows[-1]['within_pp']),('结构效应',rows[-1]['structure_pp'])];title='差评率变化分解（百分点）'
        else:return
        if not 2<=len(pairs)<=30 or any(v is None for _,v in pairs):return
        data=[{'label':str(k),'value':float(Decimal(str(v)))} for k,v in pairs];order=[r['label'] for r in data]
        if len(set(order))!=len(order) or any(not (-float('inf')<r['value']<float('inf')) for r in data):return
    except (TypeError,ValueError,KeyError,IndexError,ArithmeticError):return
    st.markdown('### 数据可视化')
    spec=_chart_spec(data,order,'分组','value',title,horizontal=kind=='contribution' or len(order)>12)
    if kind in ('contribution','delivery_decomposition'):
        spec['encoding']['color']={'condition':{'test':'datum.value < 0','value':'#C87870'},'value':'#527BAA'}
    st.vega_lite_chart(pd.DataFrame(data),spec,use_container_width=True)
    if kind in ('contribution','delivery_decomposition'):st.caption('描述性计算，不代表因果贡献。')
    return True


def _views_in_main(st,result):
    cv=_dict(result.get('conclusion_verification'));status=cv.get('status')
    claimed_tables=set(cv.get('tables') or [])
    claimed_tables.update(c.get('evidence_id') for c in cv.get('claims',[]) if isinstance(c,Mapping) and c.get('type')=='table')
    # A fallback may have no data section in its prose; keep its usable data up front.
    show_all=status not in ('verified_fact_report','supplemented_fact_report','recovered_fact_report') or not cv.get('rendered_fact_ids') and not any(c.get('type')=='values' for c in cv.get('claims',[]) if isinstance(c,Mapping))
    covered=set(cv.get('used_evidence_ids') or [])
    # For recovered / supplemented output keep any uncovered or explicitly table-selected view visible.
    selected=[];seen=set()
    for v in _list(result.get('views')):
        if not isinstance(v,Mapping) or v.get('id') in seen:continue
        seen.add(v.get('id'))
        if show_all or v.get('id') in claimed_tables or v.get('id') not in covered:selected.append(v)
    if selected:
        st.markdown('### 数据明细')
        for v in selected:
            st.caption(f"{LABELS.get(v.get('metric'),v.get('metric') or '查询结果')} · {_period_label(v.get('periods'))}")
            _show_table(st,v)
    for rank in _list(result.get('ranks')):
        st.markdown('### 季度排名')
        st.write(f"{rank['target']} 在 {len(rank['comparable_quarters'])} 个可比季度中，升序第 {rank['ascending']} 名，降序第 {rank['descending']} 名。")
        st.caption(rank['coverage_note']+' 排除：'+ '、'.join(rank['partial_or_unconfirmed_quarters']))


def _render_report_sections(st,answer):
    """Preserve original Markdown and all rows; collapse only long deterministic tables.
    Table detection is based on canonical renderer format, not user free text.
    """
    lines=answer.splitlines();buf=[];i=0
    def flush():
        if any(x.strip() for x in buf):st.markdown('\n'.join(buf).strip())
        buf.clear()
    while i<len(lines):
        if lines[i].startswith('| ') and i+1<len(lines) and re.fullmatch(r'\|(?: --- \|)+',lines[i+1]):
            j=i+2
            while j<len(lines) and lines[j].startswith('| '):j+=1
            if j-i-2>10:
                flush()
                with st.expander(f'查看全部 {j-i-2} 行分析明细',expanded=False):
                    # Keep displayed rounded strings; the raw precision is in the audit JSON.
                    def cells(line):return [x.strip().replace(r'\|','|') for x in re.split(r'(?<!\\)\|',line)[1:-1]]
                    headers=cells(lines[i]);rows=[cells(x) for x in lines[i+2:j]]
                    if headers and len(set(headers))==len(headers) and all(len(x)==len(headers) for x in rows):
                        frame=pd.DataFrame(rows,columns=headers)
                        st.dataframe(frame,hide_index=True,use_container_width=True,height=min(420,36*(len(rows)+1)))
                    else:st.markdown('\n'.join(lines[i:j]))
                i=j;continue
        buf.append(lines[i]);i+=1
    flush()


def _render_business_answer(st,result):
    """Use KPI cards in place of an exact known deterministic summary line.
    All other content and warnings are preserved; no inferred or recalculated values.
    """
    answer=prepare_answer(result) or '本轮未返回可展示的回答。'
    cv=_dict(result.get('conclusion_verification'))
    ids=set(cv.get('rendered_fact_ids') or [])
    facts=[f for f in _list(_dict(result.get('fact_bank')).get('derived_facts')) if isinstance(f,Mapping) and f.get('fact_id') in ids]
    if len(facts)>1 and {f.get('kind') for f in facts}=={'rank','extrema'} and len({tuple(f.get('source_evidence_ids',[])) for f in facts})==1:facts=[f for f in facts if f['kind']=='extrema']
    if cv.get('revision')=='fact-report-1' and len(facts)==1:
        try:
            from .chatbi_fact_report import display_period,DIRECTIONS
            from .chatbi_conclusion import fmt,derived_unit
            f=facts[0];kind=f['kind'];rows=f['rows']
            def field(r,k):return fmt(r[k],derived_unit(f,k))
            cards=[];line=None
            if kind=='contribution':
                from .chatbi_business_insights import contribution_totals
                b,c,d,rel=contribution_totals(f);bp=display_period(rows[0]['base_period']);cp=display_period(rows[0]['current_period'])
                cards=[(bp,fmt(b,f['unit'])),(cp,fmt(c,f['unit'])),('净变化',('+' if d>0 else '')+fmt(d,f['unit']))]
                if rel is not None:cards.append(('相对变化',('+' if rel>0 else '')+fmt(rel,'%')))
            elif kind=='share':
                cards=[('合计（分母）',field(rows[0],'observed_total'))]
            elif kind=='extrema':
                r=rows[0];cards=[('最高值',field(r,'max')),('最低值',field(r,'min')),('差值',field(r,'range')),('相对差异',field(r,'relative_pct'))]
            elif kind=='compare':
                r=rows[0];b=display_period(r['base_period']);c=display_period(r['current_period']);direction=DIRECTIONS[r['direction']]
                line=f"{b}：{field(r,'base')}；{c}：{field(r,'current')}。{direction}，净变化 {field(r,'delta')}，相对变化 {field(r,'relative_pct')}。"
                cards=[(b,field(r,'base')),(c,field(r,'current')),('净变化 · '+direction,field(r,'delta')),('相对变化',field(r,'relative_pct'))]
            elif kind=='delivery_decomposition':
                r=rows[-1];b=display_period(r['base_period']);c=display_period(r['current_period'])
                if r['group']=='TOTAL':
                    line=f"{b}：{field(r,'base_rate_pct')}；{c}：{field(r,'current_rate_pct')}。净变化 **{field(r,'delta_pp')}**，组内效应 **{field(r,'within_pp')}**，结构效应 **{field(r,'structure_pp')}**。"
                    cards=[(b,field(r,'base_rate_pct')),(c,field(r,'current_rate_pct')),('净变化',field(r,'delta_pp')),('组内效应',field(r,'within_pp')),('结构效应',field(r,'structure_pp'))]
            if line and answer.splitlines().count(line)==1:
                before,after=answer.split(line,1)
                if before.strip():_render_report_sections(st,before.strip())
                # Up to three cards per row; narrower than a five-card row on laptop screens.
                for start in range(0,len(cards),3 if len(cards)==5 else 2):
                    subset=cards[start:start+(3 if len(cards)==5 else 2)]
                    for col,(title,value) in zip(st.columns(len(subset)),subset):col.metric(title,value)
                if after.strip():_render_report_sections(st,after.strip())
                return
            if cards:
                ncols=2 if len(cards)==4 else 3
                for start in range(0,len(cards),ncols):
                    subset=cards[start:start+ncols]
                    for col,(title,value) in zip(st.columns(len(subset)),subset):col.metric(title,value)
        except (KeyError,IndexError,TypeError,ValueError,ArithmeticError):pass
    if cv.get('revision')=='fact-report-1':_render_report_sections(st,answer)
    else:st.markdown(answer)


def render_result(st, result, *, key_prefix='chatbi', show_charts=True):
    """Render one existing result; caller owns session/history and Agent execution.
    key_prefix must be unique for each message in the current page.
    """
    result=_dict(result); v=_dict(result.get('conclusion_verification')); comp=_dict(v.get('completeness')); ctx=_dict(result.get('context_retrieval'))
    status=result.get('status'); vs=v.get('status'); cs=comp.get('status')
    # Do not infer task success from verification status.
    labels=[STATUS.get(status,str(status or '状态未记录'))]
    if vs and vs!='unverified_no_evidence':labels.append(VERIFY.get(vs,str(vs)))
    if cs and cs!='not_declared':labels.append(COMPLETE.get(cs,str(cs)))
    st.caption(' · '.join(labels))
    if v.get('recovered_tool_errors'):st.caption('已自动恢复中间参数异常，相关证据已核验。')
    if _dict(v.get('plan_review')).get('status')=='added':st.caption('已补充声明的分析要求，基于现有证据计算。')
    if status in ('error','failed'): st.warning('本轮执行未完成。')
    if status=='partial' or cs=='incomplete_declared_contract': st.warning('部分分析或核验尚未完成；请以实际回答及证据为准。')
    if vs in ('recovered_fact_report','evidence_only_fallback','incomplete','evidence_only') or (v.get('candidate_status') in ('incomplete','evidence_only_fallback')):
        st.info('本轮使用证据展示或恢复机制，未通过的模型候选报告不作为已确认结论发布。')
    if any(e.get('sql_verification') in ('business_semantics_unconfirmed','business_semantics_failed_shadow','safety_and_aggregate_gate_only') for e in _list(result.get('views')) if isinstance(e,Mapping)):
        st.warning('部分数据的业务语义尚未完全验证，只可作为初步线索。')
    _render_business_answer(st,result)
    _views_in_main(st,result)
    if show_charts:
        kinds={f.get('kind') for f in _list(_dict(result.get('fact_bank')).get('derived_facts')) if f.get('fact_id') in set(v.get('rendered_fact_ids') or [])}
        if kinds=={'delivery_decomposition'}:
            _show_fact_chart(st,result)
            with st.expander('查看各期配送分组图表',expanded=False):_show_charts(st,result)
        else:
            shown=_show_charts(st,result)
            if not shown:_show_fact_chart(st,result)
    sec=result.get('seconds'); timing=f'{sec:.2f} 秒' if isinstance(sec,(int,float)) else '耗时未记录'
    st.caption(f"{timing} · 查询执行 {result.get('sql_executions','—')} 次 · 模型调用 {result.get('model_calls','—')} 次")
    with st.expander('分析依据与技术审计', expanded=False):
        tabs=st.tabs(['数据证据','可信验证','SQL 与工具','检索与性能','原始报告'])
        with tabs[0]:
            evidence=list(_list(result.get('evidence')))
            known={e.get('id') for e in evidence if isinstance(e,Mapping)}
            evidence.extend(e for e in _list(result.get('views')) if isinstance(e,Mapping) and e.get('id') not in known)
            if not evidence: st.caption('没有查询证据。')
            for i,e in enumerate(evidence,1):
                if not isinstance(e,Mapping): continue
                st.markdown(f'**证据 {i} · {LABELS.get(e.get("metric"),e.get("metric") or "分析查询")}**')
                st.caption(str(e.get('id',''))+' · '+str(e.get('sql_verification','未记录')))
                if e.get('interpretation'): st.write(e['interpretation'])
                _show_table(st,e)
                if e.get('risk_execution'): st.json(e['risk_execution'],expanded=False)
                st.divider()
            st.markdown('**展示视图与季度排名**'); st.json({'views':result.get('views',[]),'ranks':result.get('ranks',[])},expanded=False)
        with tabs[1]:
            st.markdown('**结论核验与声明任务**')
            st.json(v,expanded=False)
            st.markdown('**Fact Bank · 原始及派生事实**')
            bank=_dict(result.get('fact_bank'))
            for f in _list(bank.get('derived_facts')):
                if not isinstance(f,Mapping):continue
                st.caption(f"{f.get('kind','')} · {LABELS.get(f.get('metric'),f.get('metric'))} · {f.get('fact_id','')}")
                if f.get('rows'):st.dataframe(pd.DataFrame(f['rows']),hide_index=True,use_container_width=True)
            st.json(bank,expanded=False)
            st.markdown('**请求风险与前提核验**')
            st.json({k:result.get(k) for k in ('request_decision','premise_checks','risk_budget','prose_verification')},expanded=False)
        with tabs[2]:
            for e in _list(result.get('evidence')):
                if isinstance(e,Mapping) and e.get('sql'):
                    st.caption(str(e.get('id','SQL'))); st.code(e['sql'],language='sql')
            st.markdown('**执行轨迹**'); st.json(result.get('trace') or [],expanded=False)
            st.markdown('**查询追溯**'); st.json(result.get('query_trace') or [],expanded=False)
            st.markdown('**完整查询证据记录**');st.json(result.get('evidence') or [],expanded=False)
        with tabs[3]:
            st.json(ctx,expanded=False)
            st.json({k:result.get(k) for k in ('seconds','main_model_calls','model_calls','compiled_queries','logical_queries','sql_executions','events')},expanded=False)
        with tabs[4]:
            st.markdown('**原始报告（未修改）**'); st.text(str(result.get('answer') or ''))
            st.download_button('下载原始报告',str(result.get('answer') or ''),file_name='chatbi_answer.md',mime='text/markdown',key=key_prefix+'_answer')
            import json
            st.download_button('下载完整审计 JSON',json.dumps(result,ensure_ascii=False,default=str,indent=2),file_name='chatbi_audit.json',mime='application/json',key=key_prefix+'_audit')
