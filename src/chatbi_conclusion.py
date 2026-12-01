"""Bounded conclusion verification. Never certifies arbitrary LLM prose or intent.
The model selects evidence and asserts typed values; only canonical text is rendered.
"""
import json
from decimal import Decimal, ROUND_HALF_UP, localcontext
from .chatbi_fact_bank import dec
from .chatbi_sql_compiler import COUNT_METRICS

REVISION='structured-conclusion-1'
PROMPT='''\n【最终结论契约】如果本轮查询、复用或分析了数据，最后一条 assistant 消息必须仅为 JSON 对象 {"claims":[...]}，不输出自由文字、Markdown或额外字段。每个断言引用当前工具结果，最多20条。标准原始数值：{"type":"value","evidence_id":"工具返回的id","metric":"指标ID","group":"ALL或实际分组标签","value":"数值"}；配送分桶原始数值另加 "delivery_bin":"实际分桶名"，指标ID为 eligible_delivered_orders / valid_review_records / negative_review_records / conditional_negative_review_rate。派生断言：{"type":"derived","fact_id":"analyze_evidence返回的fact_id","row":0,"field":"实际rows字段名","value":"值"}，row为从0起的行号，direction使用increase/decrease/unchanged，未定义用JSON null。整数须精确，其他数值可保留两位小数。需要比较、排名、占比、归因时先用分析工具计算，不自行算数。仅返回表格或图表时可用 {"type":"table","evidence_id":"工具返回的id"}（只展示证据，不认证分析结论）。尽可能覆盖用户所问，不选择无关事实。灵活查询无受支持事实时用table。不要输出无依据因果或建议。无数据的闲聊、澄清、指标定义仍可自然回答；有数据时禁止在JSON外附加自由文本。程序将核对断言并生成规范化结论，错误会降级为证据展示。'''

FIELDS={
 'compare':{'base':'基期值','current':'本期值','delta':'绝对变化','relative_pct':'相对变化','direction':'变化方向'},
 'rank':{'value':'指标值','rank':'名次','ties':'并列组数'},
 'share':{'value':'指标值','observed_total':'返回分组总量','share_pct':'返回分组占比'},
 'extrema':{'min':'最小值','max':'最大值','range':'极差','relative_pct':'相对差异'},
 'describe':{'group_count':'分组数','min':'最小值','max':'最大值','range':'极差','median':'中位数','unweighted_group_mean':'分组等权均值'},
 'contribution':{'base':'基期值','current':'本期值','delta':'分组净变化','total_delta':'返回分组净变化合计','contribution_pct':'净变化贡献率'},
 'delivery_decomposition':{'base_review_weight_pct':'基期有效评价权重','current_review_weight_pct':'本期有效评价权重','base_rate_pct':'基期条件差评率','current_rate_pct':'本期条件差评率','delta_pp':'条件差评率净变化','within_pp':'组内效应','structure_pp':'结构效应'},
}
SPECIAL={'eligible_delivered_orders':'有效已送达订单数','valid_review_records':'有效评价记录数','negative_review_records':'差评记录数','conditional_negative_review_rate':'条件差评率'}
COUNT_FIELDS={'rank','ties','group_count'}

def unique_pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('重复JSON键')
        out[k]=v
    return out

def parse(text):
    if not isinstance(text,str) or len(text)>24000:raise ValueError('结论格式或长度无效')
    data=json.loads(text,object_pairs_hook=unique_pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('非有限JSON数值')))
    if not isinstance(data,dict) or set(data)!={'claims'} or not isinstance(data['claims'],list) or not 1<=len(data['claims'])<=20:raise ValueError('结论必须为含1至20条claims的JSON对象')
    return data['claims']

def equal(actual,claimed,integer=False):
    if actual is None:return claimed is None
    if actual in ('increase','decrease','unchanged'):return isinstance(claimed,str) and actual==claimed
    if isinstance(claimed,bool) or not isinstance(claimed,(str,int,float)):return False
    if len(str(claimed))>100:return False
    a,b=dec(actual),dec(claimed)
    if abs(b)>Decimal('1e24'):return False
    if a==b:return True
    if integer:return False
    with localcontext() as ctx:
        ctx.prec=60
        return b==a.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)

def fmt(v,unit=''):
    if v is None:return '未定义'
    if v in ('increase','decrease','unchanged'):return {'increase':'上升','decrease':'下降','unchanged':'不变'}[v]
    n=dec(v)
    with localcontext() as ctx:
        ctx.prec=60
        s=format(n.quantize(Decimal('.01'),rounding=ROUND_HALF_UP),'f').rstrip('0').rstrip('.')
    return ('0' if s in ('','-0') else s)+(' '+unit if unit else '')

def scope_text(periods,state,dimension=None):
    p='、'.join(' 至 '.join(x) if x[0]!=x[1] else x[0] for x in periods)
    return p+'；'+('客户州 '+state if state else '未限定客户州')+('；分组 '+str(dimension) if dimension else '')

def label(bank,mid):return SPECIAL.get(mid,bank.catalog.get(mid,{}).get('label_zh',mid))

def derived_unit(f,field):
    if field in COUNT_FIELDS:return ''
    if field=='direction':return ''
    if field.endswith('_pp'):return '百分点'
    if field.endswith('_pct'):return '%'
    if field in ('delta','range') and f['unit']=='%':return '百分点'
    return f['unit']

def verify(text,bank,allowed):
    """All-or-nothing. Only current or explicitly reused source IDs are eligible."""
    lines=[];checked=[];tables=[];seen=set();used=set()
    try:
        claims=parse(text)
        for c in claims:
            if not isinstance(c,dict):raise ValueError('断言不是对象')
            typ=c.get('type')
            if typ=='table':
                if set(c)!={'type','evidence_id'}:raise ValueError('表格断言字段非法')
                eid=c['evidence_id']
                if not isinstance(eid,str) or eid not in allowed or eid not in bank.registry:raise ValueError('表格证据未在本轮使用')
                key=('table',eid);tables.append(eid);used.add(eid)
                # No verification of arbitrary flexible result: only display its evidence.
                checked.append({'type':typ,'evidence_id':eid,'verification':'display_only'})
            elif typ=='value':
                required={'type','evidence_id','metric','group','value'}
                if not required<=set(c) or set(c)-required-{'delivery_bin'}:raise ValueError('原始断言字段非法')
                eid,mid,g=c['evidence_id'],c['metric'],c['group'];bin_=c.get('delivery_bin')
                if any(not isinstance(x,str) for x in (eid,mid,g)) or eid not in allowed or bin_ is not None and not isinstance(bin_,str):raise ValueError('原始证据未在本轮使用或参数非法')
                if bank.registry[eid].get('execution_path')=='deterministic_delivery_analysis':
                    fs=[x for x in bank.delivery(eid)['cells'].values() if x['metric']==mid and x['group']==g and x['delivery_bin']==bin_]
                    if len(fs)!=1:raise ValueError('配送分桶事实不存在')
                    f=fs[0]
                else:
                    if 'delivery_bin' in c:raise ValueError('非配送证据不能指定分桶')
                    f=bank.source(eid,mid)['cells'].get(g)
                    if f is None:raise ValueError('分组事实不存在')
                actual=f['value'];integer=mid in COUNT_METRICS or mid in set(SPECIAL)-{'conditional_negative_review_rate'}
                if not equal(actual,c['value'],integer):raise ValueError('原始断言与事实数值不一致')
                key=('value',f['fact_id']);used.add(eid)
                scope=scope_text([f['period']],f['customer_state'],f.get('dimension'))
                group=('；分组 '+g if g!='ALL' else '')+('；配送 '+bin_ if bin_ else '')
                note='；快照边界或完整覆盖未确认' if not f['complete_time_coverage'] else ''
                if bin_:note+='；有效已送达订单子总体，非全状态差评率'
                lines.append(f"- {label(bank,mid)}（{scope}{group}）：{fmt(actual,f['unit'])}。{note} [证据 {f['source_evidence_id']}]" )
                checked.append({'type':typ,'fact_id':f['fact_id'],'evidence_id':eid,'metric':mid,'group':g,'claimed':c['value'],'actual':actual})
            elif typ=='derived':
                if set(c)!={'type','fact_id','row','field','value'}:raise ValueError('派生断言字段非法')
                fid,i,field=c['fact_id'],c['row'],c['field']
                if not isinstance(fid,str) or fid not in bank.derived or type(i) is not int or not isinstance(field,str):raise ValueError('派生事实不存在或参数非法')
                f=bank.derived[fid];fields=FIELDS.get(f['kind'],{})
                if not set(f['source_evidence_ids'])<=allowed:raise ValueError('派生证据未在本轮使用')
                if not 0<=i<len(f['rows']) or field not in fields or field not in f['rows'][i]:raise ValueError('派生事实行或字段不存在')
                row=f['rows'][i];actual=row[field]
                integer=field in COUNT_FIELDS or f['metric'] in COUNT_METRICS and field in ('base','current','delta','value','observed_total','total_delta','min','max','range')
                if not equal(actual,c['value'],integer):raise ValueError('派生断言与事实不一致')
                key=('derived',fid,i,field);used.update(f['source_evidence_ids'])
                scopes=' / '.join(scope_text(s['periods'],s['customer_state'],s['dimension']) for s in f['source_scopes'])
                sub='；'+str(row['group']) if 'group' in row else ''
                if 'base_period' in row:sub+='；'+row['base_period']+' → '+row['current_period']
                lines.append(f"- {label(bank,f['metric'])}（{scopes}{sub}）：{fields[field]} {fmt(actual,derived_unit(f,field))}。 [事实 {fid}]" )
                checked.append({'type':typ,'fact_id':fid,'row':i,'field':field,'claimed':c['value'],'actual':actual,'source_evidence_ids':f['source_evidence_ids']})
            else:raise ValueError('未知断言类型')
            if key in seen:raise ValueError('重复断言')
            seen.add(key)
        if not lines:
            return {'revision':REVISION,'status':'evidence_only','claims':checked,'tables':tables,'used_evidence_ids':sorted(used),'answer':'已取得下方数据证据；本轮仅展示数据，不认证额外分析结论。'}
        # Preserve all business caveats of selected derived facts, once each.
        notes=list(dict.fromkeys(bank.derived[c['fact_id']]['note'] for c in checked if c['type']=='derived'))
        answer='**已核对的结构化事实**\n\n'+'\n'.join(lines)
        if tables:answer+='\n\n另有数据表仅作证据展示，未认证其额外分析结论。'
        if notes:answer+='\n\n口径限制：'+'；'.join(notes)
        answer+='\n\n数值展示最多保留两位小数。仅验证上述断言与受支持证据一致；不证明用户意图已完整满足、源数据绝对正确或因果关系。'
        return {'revision':REVISION,'status':'verified_structured_claims','claims':checked,'tables':tables,'used_evidence_ids':sorted(used),'answer':answer}
    except (ValueError,TypeError,KeyError,ArithmeticError,IndexError,RecursionError) as exc:
        return {'revision':REVISION,'status':'evidence_only_fallback','claims':[],'error':str(exc)[:180] if isinstance(exc,ValueError) else type(exc).__name__,'answer':'本轮模型结论未通过结构化核验，已停止发布其自由文本。请查看下方查询证据与程序分析事实；未确认业务口径的数据仅供参考。'}
