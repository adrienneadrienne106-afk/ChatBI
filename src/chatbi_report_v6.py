"""Evidence-reference report compiler: model chooses facts, program computes and formats them."""
from decimal import Decimal, InvalidOperation
import json,re
from datetime import date
ACTIONS={'sample':'核查样本规模与分母，避免把小样本波动直接当作业务问题。','delivery':'进一步按地区、配送时长及履约状态核查；承运商或运营原因需外部证据。','payment':'核查支付方式、分期及订单结构差异。','retention':'按可观测历史购买行为分层复核；不能直接认定用户流失。','pricing':'核查订单结构与商品价格变化；量价拆解不代表因果。','quality':'核查缺失、异常值及关联粒度。','external':'需要补充活动、流量、库存、成本等外部资料才能验证原因。','segment':'继续按相关维度下钻，结合分母与影响规模判断优先级。','delivery_review':'按地区及有效配送时长区间比较差评率，检查两者是否同步变化；这不是因果证据。','review_coverage':'对比两期有效评价数量、评价覆盖率与订单状态构成，排查样本结构变化。'}
RULES='''最终只返回 JSON 对象：{"sections":[{"evidence":"E01","claims":[{"type":"value","row":1,"column":"sales_amount"},{"type":"difference","row":2,"other_row":1,"column":"sales_amount"},{"type":"relative_change","row":2,"other_row":1,"column":"sales_amount"},{"type":"rank_desc","row":1,"column":"sales_amount"}]}],"actions":[{"evidence":"E01","action":"segment"}],"clarification":""}。行号从1开始，仅使用工具返回的实际行和数值列。不要填写数值，程序从证据计算。rank_desc仅表示返回行内降序排名。difference/relative_change仅在同一指标、可比的两行之间选择，不跨不同指标/单位/粒度。可动态决定小节、重点事实和建议。没有数据且需澄清时 sections/actions为空数组，clarification写具体问题；不要编造数据。action仅允许 sample/delivery/payment/retention/pricing/quality/external/segment。跨证据比较使用 difference 或 relative_change，额外填写 other_evidence，例 {"type":"difference","row":1,"other_row":1,"column":"negative_review_rate","other_evidence":"E03"}（所在小节证据为E04）。仅使用提供的 comparable_pairs 中列出的同口径基期和本期；本期减基期。同一证据中可比两行优先直接比较。若用户要求变化，必须提供差值或相对变化而非仅原始值。建议可选 delivery_review/review_coverage；不要重复建议。不要输出其他字段或自由文本事实。'''
def number(x):
    if isinstance(x,bool) or x is None: raise ValueError('无有效数值')
    try: n=Decimal(str(x))
    except (InvalidOperation,ValueError): raise ValueError('无有效数值')
    if not n.is_finite(): raise ValueError('无有效数值')
    return n

def fmt(n): return f'{n:,.2f}' if n!=n.to_integral_value() else f'{n:,.0f}'

def fact(c,e):
    if not isinstance(c,dict): raise ValueError('声明结构错误')
    kind=c.get('type'); needed={'type','row','column'}|({'other_row'} if kind in ('difference','relative_change') else set())
    if set(c)!=needed or kind not in ('value','difference','relative_change','rank_desc'): raise ValueError('声明类型或字段错误')
    col=c['column']; cols=e['columns']; rows=e['rows']; idx=c['row']
    if col not in e['numeric'] or type(idx) is not int or not 1<=idx<=min(len(rows),20): raise ValueError('无有效行列证据')
    ci=cols.index(col); x=number(rows[idx-1][ci]); unit=e.get('units',{}).get(col,''); label=e.get('labels',{}).get(col,col)
    if e.get('mixed_metrics') and 'unit' in cols:
        row_unit=rows[idx-1][cols.index('unit')]; unit='%' if col=='relative_pct' else ('个百分点' if row_unit=='%' else row_unit) if col=='delta' else '' if col.endswith('_n') else row_unit
    def rowlabel(i):
        dims=[str(rows[i-1][j]) for j,k in enumerate(cols) if k not in e['numeric'] and rows[i-1][j] is not None]
        return ' / '.join(dims) if dims else f'第{i}行'
    ref=f'[{e["id"]}]'; pre=f'{rowlabel(idx)} · {label}'
    if kind=='value': return f'{pre}：{fmt(x)} {unit} {ref}'
    if kind=='rank_desc':
        # Rank only over rows sent to model, never claim full population rank.
        if e.get('mixed_metrics'): raise ValueError('混合指标不能排名')
        values=[number(r[ci]) for r in rows[:20] if r[ci] is not None]
        return f'{pre}在展示的{len(values)}个有效返回值中降序排名第{1+sum(y>x for y in values)}（并列同名次）{ref}'
    j=c['other_row']
    if type(j) is not int or not 1<=j<=min(len(rows),20) or j==idx or e.get('mixed_metrics'): raise ValueError('不可比较的行')
    y=number(rows[j-1][ci]); diff=x-y
    if kind=='relative_change':
        if y==0: raise ValueError('基准值为零')
        return f'{pre}相对{rowlabel(j)}：{fmt(diff/y*100)}% {ref}'
    return f'{pre}减去{rowlabel(j)}：{fmt(diff)} {"个百分点" if unit=="%" else unit} {ref}'


# Conservative scalar comparison: identical SQL shape except two explicit purchase-time bounds.
# This is a narrow compatibility check, NOT a proof of SQL semantic correctness.
_DATE_PRED=re.compile(r"(?P<field>(?:[a-zA-Z_]\w*\.)?order_purchase_timestamp)\s*(?P<op>>=|<)\s*'(?P<day>\d{4}-\d{2}-\d{2})(?: 00:00:00)?'",re.I)
def scalar_signature(e):
    if e.get('tool')!='query_data' or e.get('truncated') or len(e.get('rows',[]))!=1 or len(e.get('columns',[]))!=1 or e['columns']!=e.get('numeric'): return None
    col=e['columns'][0]; unit=e.get('units',{}).get(col); label=e.get('labels',{}).get(col)
    if not unit or not label: return None
    sql=e.get('sql','').strip().rstrip(';')
    # Only simple SELECT with explicit conjunctive WHERE; never generalize to CTE/OR/UNION/subqueries.
    if not re.match(r'^SELECT\s',sql,re.I) or len(re.findall(r'\bSELECT\b',sql,re.I))!=1 or re.search(r'\b(?:OR|UNION|HAVING|GROUP\s+BY|OVER|OFFSET|NOT\s+BETWEEN)\b|--|/\*|;',sql,re.I): return None
    m=re.fullmatch(r'(.*?\bWHERE\s+)(.*?)(?:\s+LIMIT\s+\d+)?',sql,re.I|re.S)
    if not m:return None
    # No escaped literals or boolean-like tokens inside quoted strings.
    if any(not re.fullmatch(r'[a-zA-Z0-9_ :.-]+',v) or re.search(r'\b(?:AND|OR|WHERE)\b',v,re.I) for v in re.findall(r"'([^']*)'",sql)) or '\\' in sql or '"' in sql:return None
    body=m[2]; found=list(_DATE_PRED.finditer(body))
    if len(found)!=2 or {v['op'] for v in found}!={'>=','<'} or len({v['field'].lower() for v in found})!=1:return None
    # Date predicates must be top-level bare conjuncts. Reject parentheses around them.
    for v in found:
        prefix=re.sub(r"'[^']*'",'',body[:v.start()])
        if prefix.count('(')!=prefix.count(')'):return None
        if body[:v.start()].strip() and not re.search(r'\bAND\s*$',body[:v.start()],re.I):return None
        if body[v.end():].strip() and not re.match(r'\s*AND\b',body[v.end():],re.I):return None
    try:
        ds={v['op']:date.fromisoformat(v['day']) for v in found}
        if ds['>=']>=ds['<']:return None
    except ValueError:return None
    # Remove dates as complete conjuncts, keeping all other filters/joins/expressions identical.
    b=_DATE_PRED.sub(' __DATE_BOUND__ ',body)
    b=re.sub(r'\b__DATE_BOUND__\s+AND\s+','',b,flags=re.I)
    b=re.sub(r'\s+AND\s+__DATE_BOUND__\b','',b,flags=re.I)
    b=b.replace('__DATE_BOUND__','').strip()
    # A conjunctive date range already excludes NULL on that exact field.
    f=re.escape(found[0]['field'])
    b=re.sub(r'(?i)(?:^|\s+AND\s+)(?:NOT\s+'+f+r'\s+IS\s+NULL|'+f+r'\s+IS\s+NOT\s+NULL)(?=\s+AND\s+|$)', '',b).strip()
    b=re.sub(r'^AND\s+','',b,flags=re.I)
    if '__DATE_BOUND__' in b:return None
    projection=re.sub(r'\s+',' ',m[1]).strip()
    # Narrow equivalence: valid-review-only rows make the CASE denominator equal COUNT(*).
    # Match the entire projection/join and remaining WHERE, not just a substring.
    if col=='negative_review_rate' and re.fullmatch(r'r\.review_score BETWEEN 1 AND 5',b,re.I):
        exact=r'SELECT ROUND\(100\.0 \* SUM\(CASE WHEN r\.review_score IN \(1, 2\) THEN 1 ELSE 0 END\) / NULLIF\((?:COUNT\(\*\)|SUM\(CASE WHEN r\.review_score BETWEEN 1 AND 5 THEN 1 ELSE 0 END\)), 0\), 2\) AS negative_review_rate FROM orders AS o JOIN order_reviews AS r ON o\.order_id = r\.order_id WHERE'
        if re.fullmatch(exact,projection,re.I):
            projection=re.sub(r'SUM\(CASE WHEN r\.review_score BETWEEN 1 AND 5 THEN 1 ELSE 0 END\)', 'COUNT(*)', projection,flags=re.I)
    sig=(projection,re.sub(r'\s+',' ',b).strip(),found[0]['field'].lower(),col,unit,label)
    return sig,ds['>='],ds['<']

def comparison_pairs(evidence):
    valid=[]
    for e in evidence:
        s=scalar_signature(e)
        if s:valid.append((e,s))
    out=[]
    for current,(sig,start,end) in valid:
        for base,(bs,bstart,bend) in valid:
            if sig==bs and bend<=start:
                out.append({'evidence':current['id'],'other_evidence':base['id'],'column':sig[3],'base_period':f'{bstart}—{bend}（不含）','current_period':f'{start}—{end}（不含）'})
    return out

def cross_fact(c,e,other,pairs):
    if set(c)!={'type','row','other_row','column','other_evidence'} or c['type'] not in ('difference','relative_change') or type(c['row']) is not int or type(c['other_row']) is not int or c['row']!=1 or c['other_row']!=1: raise ValueError('跨证据声明结构错误')
    match=next((p for p in pairs if p['evidence']==e['id'] and p['other_evidence']==other['id'] and p['column']==c['column']),None)
    if not match:raise ValueError('跨证据口径或时间不可确认')
    col=c['column'];x=number(e['rows'][0][0]);y=number(other['rows'][0][0]);d=x-y;u=e['units'][col];label=e['labels'][col]
    pre=f"{label}（{match['current_period']} 较 {match['base_period']}）"
    ref=f"[{other['id']}, {e['id']}]"
    if c['type']=='relative_change':
        if not y:raise ValueError('基准值为零')
        return f'{pre}相对变化：{fmt(d/y*100)}% {ref}'
    return f'{pre}变化：{fmt(d)} {"个百分点" if u=="%" else u} {ref}'

def compile_report(raw,evidence):
    ev={e['id']:e for e in evidence}; sections=[]; actions=[]; errors=[]; seen=set(); n=0; passed=0; clarification=''; pairs=comparison_pairs(evidence); verified_claims=[]; action_keys=set()
    try:
        o=json.loads(raw) if isinstance(raw,str) and len(raw)<=60000 else raw
        if not isinstance(o,dict) or set(o)!={'sections','actions','clarification'} or not isinstance(o['sections'],list) or not isinstance(o['actions'],list): raise ValueError('报告JSON结构无效')
        if len(o['sections'])>24 or len(o['actions'])>12: raise ValueError('报告超出预算')
        if isinstance(o['clarification'],str): clarification=o['clarification'][:500]
        for s in o['sections']:
            if not isinstance(s,dict) or set(s)!={'evidence','claims'} or not isinstance(s['claims'],list) or not isinstance(s['evidence'],str) or s['evidence'] not in ev:
                errors.append('小节证据无效'); continue
            e=ev[s['evidence']]; lines=[]
            if len(s['claims'])>32: errors.append('小节声明超预算')
            for c in s['claims'][:32]:
                if n>=64: errors.append('总声明预算已达'); break
                n+=1
                try:
                    if isinstance(c,dict) and 'other_evidence' in c:
                        other=ev.get(c['other_evidence'])
                        if other is None:raise ValueError('跨证据引用不存在')
                        text=cross_fact(c,e,other,pairs)
                    else:text=fact(c,e)
                    passed+=1; verified_claims.append({'evidence':e['id'],**c})
                    if text not in seen: lines.append(text); seen.add(text)
                except (ValueError,TypeError,KeyError,IndexError,ArithmeticError) as err: errors.append('声明无效：'+str(err)[:100])
            if lines: sections.append({'evidence':e['id'],'facts':lines})
        for act in o['actions']:
            if isinstance(act,dict) and set(act)=={'evidence','action'} and isinstance(act['evidence'],str) and isinstance(act['action'],str) and act['evidence'] in ev and act['action'] in ACTIONS:
                text=ACTIONS[act['action']]+f' [{act["evidence"]}]'
                if act['action'] not in action_keys: actions.append(text); action_keys.add(act['action'])
            else: errors.append('建议引用或类型无效')
    except (ValueError,TypeError,KeyError,RecursionError) as err: errors.append('报告结构错误：'+str(err)[:100])
    status='verified' if n and passed==n and not errors else 'partially_verified' if passed else 'evidence_only'
    return {'status':status,'sections':sections,'actions':actions,'errors':errors,'claims_n':n,'passed_n':passed,'clarification':clarification if not evidence else '', 'verified_claims':verified_claims, 'action_keys':sorted(action_keys)}


def recover_report(report,evidence,question,metric_labels=None):
    """Add deterministic facts for explicitly comparable data; do not count them as model claims."""
    r=report; r['recovered_n']=0; r['coverage_missing']=[]
    if not evidence:return r
    seen={t for s in r['sections'] for t in s['facts']}; byid={e['id']:e for e in evidence}
    comparisons=set(); comparison_requested=bool(re.search(r'变化|比较|对比|相比|环比|同比|增长|下降|上升|缩短|增加|减少',question))
    for c in r.get('verified_claims',[]):
        if c['type'] in ('difference','relative_change'):comparisons.add(c['column'])
    def add(e,text):
        if text in seen:return
        seen.add(text); r['recovered_n']+=1
        sec=next((s for s in r['sections'] if s['evidence']==e['id']),None)
        if sec is None:sec={'evidence':e['id'],'facts':[]};r['sections'].append(sec)
        sec['facts'].append(text)
    if comparison_requested:
        for pair in comparison_pairs(evidence):
            e=byid[pair['evidence']];other=byid[pair['other_evidence']];col=pair['column']
            for ee in (other,e):
                try:add(ee,fact({'type':'value','row':1,'column':col},ee))
                except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):pass
            for kind in ('difference','relative_change'):
                try:add(e,cross_fact({'type':kind,'row':1,'other_row':1,'column':col,'other_evidence':other['id']},e,other,[pair]));comparisons.add(col)
                except ValueError:pass
        for e in evidence:
            cols=e['columns']; rows=e['rows']
            if e.get('tool')=='compare_metrics':
                for i,row in enumerate(rows[:20],1):
                    for col in ('base','current','delta','relative_pct'):
                        try:add(e,fact({'type':'value','row':i,'column':col},e))
                        except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):pass
                    if row[cols.index('delta')] is not None:comparisons.add(row[cols.index('metric')])
            elif not e.get('mixed_metrics') and not e.get('truncated') and len(rows)==2:
                # Only two explicit chronological month/quarter labels, no other dimensions.
                dims=[c for c in cols if c not in e['numeric']]
                if len(dims)==1 and dims[0] in ('month','quarter','year','period'):
                    a,b=[str(row[cols.index(dims[0])]) for row in rows]
                    if re.fullmatch(r'20\d{2}(?:-Q[1-4]|-(?:0[1-9]|1[0-2]))?',a) and re.fullmatch(r'20\d{2}(?:-Q[1-4]|-(?:0[1-9]|1[0-2]))?',b) and len(a)==len(b) and a<b:
                        for col in e['numeric']:
                            if col not in e.get('units',{}):continue
                            for i in (1,2):
                                try:add(e,fact({'type':'value','row':i,'column':col},e))
                                except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):pass
                            for kind in ('difference','relative_change'):
                                try:add(e,fact({'type':kind,'row':2,'other_row':1,'column':col},e));comparisons.add(col)
                                except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):pass
        # Coverage is scoped to explicitly named supported labels, not general task completeness.
        named={col for e in evidence for col,label in e.get('labels',{}).items() if label and label in question}
        known=metric_labels or {'average_fulfillment_days':'平均履约时长','negative_review_rate':'差评率','sales_amount':'销售额'}
        named|={col for col,label in known.items() if label in question}
        r['coverage_missing']=sorted(named-comparisons)
    for e in evidence:
        if e['tool']=='decompose_sales' and (comparison_requested or '为什么' in question or '原因' in question):
            for col in ('delta','order_effect','aov_effect','residual'):
                try:add(e,fact({'type':'value','row':1,'column':col},e))
                except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):pass
    if not r['sections']:
        for e in evidence[:12]:
            for col in e['numeric'][:8]:
                for i in range(1,min(2,len(e['rows']))+1):
                    try:add(e,fact({'type':'value','row':i,'column':col},e))
                    except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):pass
    if '建议' in question and {'average_fulfillment_days','negative_review_rate'}<=comparisons:
        # Replace duplicated generic checks with evidence-backed follow-up actions (not factual conclusions).
        ids=[e['id'] for e in evidence if {'average_fulfillment_days','negative_review_rate'} & set(e['numeric'])]
        ref=' ['+', '.join(ids)+']'
        for key in ('delivery_review','review_coverage'):
            if key not in r.get('action_keys',[]):r['actions'].append(ACTIONS[key]+ref)
    if r['status']=='evidence_only' and r['sections']:r['status']='partially_verified'
    return r
