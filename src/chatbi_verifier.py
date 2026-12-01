"""Typed claim verification and deterministic evidence-grounded report. No free-text claim is certified."""
import json, math
from decimal import Decimal
from .chatbi_agent_tools import METRICS,DIMS,RATES

ADD={'state':{'sales_amount','total_orders'},'category':{'sales_amount'},'user_segment':{'sales_amount','total_orders','purchasing_users'}}
FIELDS={'base','current','delta','relative_pct','base_n','current_n'}
DECOMP={'delta','change_pct','order_effect','aov_effect','aov_base','aov_current','residual'}
GROUP={'no_prior_purchase_at_start':'期初无历史购买记录','returning_at_start':'期初已有购买记录'}
RULES='''最终输出严格JSON对象 {"claims":[...]}，不输出自由文本。至少1条至多12条，建议仅3—6条；不要输出空数组或超过12条；可选择值得强调的事实，不必覆盖全部指标（程序自动生成核心报告）。所有值依据工具证据，不能引用未看到的组。允许且只允许以下结构：
{"type":"value","evidence":"E01","metric":"sales_amount","field":"delta","value":102.34}（compare_metrics）
{"type":"value","evidence":"E02","group":"SP","field":"current","value":1.23}（drilldown）
{"type":"value","evidence":"E11","field":"order_effect","value":-100}（decompose_sales）
{"type":"direction","evidence":"E02","group":"SP","direction":"down"}（up/down/flat；compare_metrics用metric替代group）
{"type":"rank","evidence":"E02","group":"SP","rank":1}（下钻不利变化排名1—5）
{"type":"rank","evidence":"E01","metric":"repeat_rate","rank":1}（compare_metrics 的 priority_issues 优先级排名，不是七项指标的任意排名）
{"type":"intersection","evidences":["E02","E05"],"group":"SP","condition":"top_adverse"}（同维度，不同指标；condition可用top_adverse或down）
{"type":"additive","dimension":"state","metric":"total_orders","value":true}（是否可在完整互斥分组内直接加总；非跨时期或跨维度）
可加性规则由程序报告自动提供，不需要生成 additive 声明；如确有必要，州订单量可加总，跨品类订单量不可加总，跨州独立用户数不可加总。只选择3—6条补充事实，不能复述全报告。数值可四舍五入至2位小数；百分率为百分数而非小数。不要声称因果。所有字符串仅能使用给定ID、字段、指标、分组值或枚举。'''

def num(v):
    if isinstance(v,bool) or not isinstance(v,(int,float,Decimal)): raise ValueError('必须是数字')
    n=float(v)
    if not math.isfinite(n): raise ValueError('非有限数值')
    return n

def index(evidence): return {e['id']:e for e in evidence}
def require(ok,msg):
    if not ok: raise ValueError(msg)
def keys(c,allowed): require(set(c)==set(allowed),'字段不符合结构')
def row_for(e,c):
    d=e['data']; t=e['tool']
    if t=='compare_metrics':
        require('metric' in c,'缺少metric'); return next(r for r in d['metrics'] if r['metric']==c['metric'])
    require(t=='drilldown' and 'group' in c,'缺少有效group')
    return next(r for r in d['all_rows'] if r['dimension_value']==c['group'])
def fmt(v): return '无有效值' if v is None else f'{float(v):,.2f}'
def unit(m,field):
    if field in ('base_n','current_n'): return ''
    if field=='relative_pct': return '%'
    if m in RATES: return '个百分点' if field=='delta' else '%'
    return ' BRL' if m in ('sales_amount','average_order_value') else ''
def title(e,c):
    d=e['data']; m=c.get('metric',d.get('metric')); return (DIMS[d['dimension']]+' '+GROUP.get(c['group'],c['group'])+' · ' if 'group' in c else '')+METRICS.get(m,m or '销售额拆解')

def check_claim(c,ev):
    require(isinstance(c,dict),'声明须为对象'); t=c.get('type')
    if t=='additive':
        keys(c,['type','dimension','metric','value']); dim,m=c['dimension'],c['metric']; require(dim in ADD and m in METRICS and type(c['value']) is bool,'非法维度、指标或布尔值')
        # require evidence for this dimension+metric (or actual calculated dimension for this case).
        refs=[e['id'] for e in ev.values() if e['tool']=='drilldown' and e['data']['dimension']==dim and e['data']['metric']==m]
        require(refs,'未取得相应维度指标证据'); require(c['value']==(m in ADD[dim]),'指标可加性错误')
        return f'{DIMS[dim]}的{METRICS[m]}在该期完整分组中'+('可直接加总' if c['value'] else '不可直接加总')+f'[{refs[0]}]。'
    if t=='intersection':
        keys(c,['type','evidences','group','condition']); ids=c['evidences']; require(isinstance(ids,list) and 2<=len(ids)<=3 and len(set(ids))==len(ids),'证据列表必须含2—3个不同ID')
        es=[ev[i] for i in ids]; require(all(e['tool']=='drilldown' for e in es),'交集只支持下钻证据'); require(len({e['data']['dimension'] for e in es})==1 and len({e['data']['metric'] for e in es})==len(es),'交集必须同维度且不同指标')
        cond=c['condition']; require(cond in ('top_adverse','down'),'非法交集条件')
        for e in es:
            r=row_for(e,c)
            require((c['group'] in [x['dimension_value'] for x in e['data']['top_adverse']]) if cond=='top_adverse' else (r['delta'] is not None and num(r['delta'])<0),'交集声明不受证据支持')
        return f"{GROUP.get(c['group'],c['group'])}在{'、'.join(METRICS[e['data']['metric']] for e in es)}上均{'进入不利前五' if cond=='top_adverse' else '下降'}"+''.join(f'[{i}]' for i in ids)+'。'
    e=ev[c['evidence']]; d=e['data']; selector=['metric'] if e['tool']=='compare_metrics' else ['group'] if e['tool']=='drilldown' else []
    prefix=title(e,c); ref=f"[{e['id']}]"
    if t=='value':
        keys(c,['type','evidence','field','value',*selector]); field=c['field']; require(field in (DECOMP if not selector else FIELDS),'不支持的数值字段')
        r=row_for(e,c) if selector else d; expected=r[field]; require(expected is not None,'证据值缺失')
        require(abs(num(c['value'])-num(expected))<=0.005001,'数值与证据不符（允许两位小数舍入）')
        m=r.get('metric'); label={'base':'基期','current':'本期','delta':'变化量','relative_pct':'相对变化','base_n':'基期参考样本','current_n':'本期参考样本','order_effect':'订单量效应','aov_effect':'客单价效应','aov_base':'基期客单价','aov_current':'本期客单价','residual':'残差','change_pct':'相对变化'}[field]
        return f'{prefix}：{label} {fmt(expected)}{unit(m,field) if selector else ("%" if field=="change_pct" else " BRL")}{ref}。'
    if t=='direction':
        require(bool(selector),'方向仅支持指标行'); keys(c,['type','evidence','direction',*selector]); r=row_for(e,c); v=r['delta']; require(v is not None,'方向未知'); actual='up' if v>0 else 'down' if v<0 else 'flat'; require(c['direction']==actual,'变化方向错误')
        return f'{prefix}{dict(up="上升",down="下降",flat="持平")[actual]}（变化 {fmt(v)}{unit(r["metric"],"delta")}）{ref}。'
    if t=='rank':
        if e['tool']=='compare_metrics':
            keys(c,['type','evidence','metric','rank']); rank=c['rank']; priority=d['priority_issues']
            require(type(rank) is int and 1<=rank<=len(priority),'指标优先级排名超出范围')
            require(priority[rank-1]['metric']==c['metric'],'指标优先级排名与证据不符')
            return f'{prefix}位于关注优先级第{rank}名{ref}。'
        require(e['tool']=='drilldown','排名只支持指标优先级或下钻'); keys(c,['type','evidence','group','rank']); rank=c['rank']; require(type(rank) is int and 1<=rank<=len(d['top_adverse']),'排名超出范围'); require(d['top_adverse'][rank-1]['dimension_value']==c['group'],'排名与证据不符')
        return f'{prefix}位于不利变化第{rank}名{ref}。'
    raise ValueError('未知声明类型')

def verify(payload,evidence):
    shape={}
    try:
        obj=json.loads(payload,parse_constant=lambda x: (_ for _ in ()).throw(ValueError("非法JSON数值"))) if isinstance(payload,str) else payload
        require(isinstance(obj,dict) and set(obj)=={'claims'},'必须是仅含claims的JSON对象')
        claims=obj['claims']; shape={'claims_type':type(claims).__name__,'submitted_count':len(claims) if isinstance(claims,list) else None}; require(isinstance(claims,list) and 1<=len(claims)<=12,'声明数量须为1—12')
    except (ValueError,TypeError,KeyError) as e: return {'passed':False,'errors':[str(e)],'claims':[],'rendered':[],'n':0,'passed_n':0,**shape}
    errors=[]; rendered=[]
    for i,c in enumerate(claims):
        try: rendered.append(check_claim(c,index(evidence)))
        except (ValueError,TypeError,KeyError,StopIteration,OverflowError) as e: errors.append(f'声明{i+1}: '+(str(e) if isinstance(e,ValueError) else '证据ID、字段或组无效'))
    return {'passed':not errors,'errors':errors,'claims':claims,'rendered':rendered if not errors else [],'n':len(claims),'passed_n':len(rendered)}

def recover_claims(payload,evidence,max_input=32,max_output=12):
    """Bounded salvage: never render an unchecked statement. Strict verify remains unchanged."""
    out={'submitted_count':None,'checked_n':0,'passed_n':0,'selected_n':0,'selected_indices':[],'errors':[],'rendered':[]}
    try:
        require(not isinstance(payload,str) or len(payload)<=100000,'恢复输入超出字符预算')
        obj=json.loads(payload,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('非法JSON数值'))) if isinstance(payload,str) else payload
        require(isinstance(obj,dict) and set(obj)=={'claims'},'必须是仅含claims的JSON对象')
        claims=obj['claims']; require(isinstance(claims,list),'claims须为数组')
        out['submitted_count']=len(claims)
        require(1<=len(claims)<=max_input,'恢复声明数量超出预算或为空')
    except (ValueError,TypeError,KeyError,RecursionError) as e:
        out['errors'].append(str(e)); return out
    ev=index(evidence); seen=set()
    for i,c in enumerate(claims,1):
        out['checked_n']+=1
        try:
            line=check_claim(c,ev); out['passed_n']+=1
            if line not in seen and len(out['rendered'])<max_output:
                seen.add(line); out['rendered'].append(line); out['selected_indices'].append(i)
        except (ValueError,TypeError,KeyError,StopIteration,OverflowError) as e:
            out['errors'].append(f'声明{i}: '+(str(e) if isinstance(e,ValueError) else '证据ID、字段或组无效'))
    out['selected_n']=len(out['rendered'])
    return out

def canonical_report(evidence,verified=()):
    compare=next((e for e in evidence if e['tool']=='compare_metrics'),None)
    if not compare: return ''
    d=compare['data']; eid=compare['id']; lines=['## 经营诊断 · 证据报告',f'基期 {d["periods"][0][0]}—{d["periods"][0][1]}；本期 {d["periods"][1][0]}—{d["periods"][1][1]} [{eid}]。','### 一、核心指标','| 指标 | 基期 | 本期 | 相对变化 |','|---|---:|---:|---:|']
    for r in d['metrics']:
        m=r['metric']; lines.append(f'| {METRICS[m]} | {fmt(r["base"])}{unit(m,"base")} | {fmt(r["current"])}{unit(m,"current")} | {fmt(r["relative_pct"])}% |')
    lines.extend([f'口径：{d["note"]} [{eid}]。','### 二、重点关注与下钻',d['priority_rule']])
    for r in d['priority_issues']:
        m=r['metric']; lines.append(f'**{METRICS[m]}**：变化 {fmt(r["delta"])}{unit(m,"delta")}，相对变化 {fmt(r["relative_pct"])}% [{eid}]。')
        for dim in DIMS:
            e=next((e for e in evidence if e['tool']=='drilldown' and e['data']['metric']==m and e['data']['dimension']==dim),None)
            if not e: lines.append(f'- {DIMS[dim]}：尚未取得证据。'); continue
            v=e['data']; text='；'.join(f'{GROUP.get(x["dimension_value"],x["dimension_value"])} {fmt(x["delta"])}{unit(m,"delta")}（样本 {x["base_n"]}→{x["current_n"]}）' for x in v['top_adverse']) or '没有符合排名条件的不利变化组'
            lines.append(f'- {DIMS[dim]}：{text} [{e["id"]}]。')
    if not d['priority_issues']: lines.append('按当前规则未发现不利相对变化；不强行补足三个问题。')
    dec=next((e for e in evidence if e['tool']=='decompose_sales'),None)
    if dec:
        v=dec['data']; lines.extend(['### 三、销售额拆解',f'有商品明细的已送达订单量效应 {fmt(v["order_effect"])} BRL；客单价效应 {fmt(v["aov_effect"])} BRL；销售额变化 {fmt(v["delta"])} BRL；残差 {fmt(v["residual"])} BRL [{dec["id"]}]。算术拆解，不代表因果。'])
    lines.append('### 交叉核验及口径')
    for dim in DIMS:
        es=[e for e in evidence if e['tool']=='drilldown' and e['data']['dimension']==dim and e['data']['metric'] in [r['metric'] for r in d['priority_issues']]]
        if len(es)>=2:
            shared=set.intersection(*[{r['dimension_value'] for r in e['data']['top_adverse']} for e in es]); refs=''.join(f'[{e["id"]}]' for e in es)
            lines.append(f'- {DIMS[dim]}：上述{len(es)}项指标不利前五的交集为 '+('、'.join(GROUP.get(s,s) for s in sorted(shared)) or '空集')+f' {refs}。')
    lines.append('州订单量、完整品类商品销售额可分别加总；跨品类订单与跨州独立用户不可直接相加；各组比率及均值不可直接加总。用户分层为每期动态划分，并非固定队列。')
    if verified: lines.extend(['### 模型提出且通过结构化校验的补充事实',*['- '+s for s in verified]])
    lines.append('### 待验证假设与经营建议（非已证实原因）')
    for r in d['priority_issues']:
        m=r['metric']; e=next((e for e in evidence if e['tool']=='drilldown' and e['data']['metric']==m and e['data']['top_adverse']),None)
        target='' if not e else f'优先核查 {GROUP.get(e["data"]["top_adverse"][0]["dimension_value"],e["data"]["top_adverse"][0]["dimension_value"])} [{e["id"]}]；'
        tip={'repeat_rate':'建立固定队列、同等观察窗的复购监测，验证二次购买激励。','total_orders':'核查曝光、转化、供给及活动变化，先补充缺失数据。','purchasing_users':'区分新客与历史购买者，验证获客及留存变化。','sales_amount':'复核订单量与客单价拆解及地区品类变化。','average_order_value':'核查价格、件数和品类结构。','late_delivery_rate':'核查承运商、地区及有效配送样本。','average_review_score':'核查评价覆盖及订单构成，结合评论做进一步验证。'}[m]
        lines.append(f'- {METRICS[m]}：{target}{tip}')
    lines.append('本数据缺少完整库存、流量、营销及成本数据，不能据此证明因果关系。')
    return ''.join(line + ('\n' if line.startswith('|') and i+1<len(lines) and lines[i+1].startswith('|') else '\n\n') for i,line in enumerate(lines)).strip()
