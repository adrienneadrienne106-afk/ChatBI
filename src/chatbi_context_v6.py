"""V6 conversation date provenance. Only user utterances authorize a period.

Recognizes explicit full months/quarters/years and simple contiguous month ranges.
Complex/relative/day-level expressions are deliberately left to the existing NL2SQL
path, not silently replaced with the preceding full-month scope.
"""
import re
from datetime import datetime, timedelta
from .chatbi_retrieval import FOLLOW, has_business_reference

_CONT = re.compile(r'^(为什么|为啥|有没有|进一步|和|与|跟|相比|只分析|只看|仅看|按这个|改为|换为)')
_COMPARE = re.compile(r'相比|对比|比较|环比|同比|同期')
_OVERRIDE = re.compile(r'改成|换成|改为|换为|只看|仅看|只分析|重新|改看')
_ALL = re.compile(r'全(?:部|量|历史)(?:时间|时期|期间|月份|年份|历史|数据)|全历史|不限(?:制)?(?:时间|日期|时期|年份|月份)|整个历史|历史全量|所有月份|(?:改成|换成|改为|换为)全量')
_REL = re.compile(r'同期|本月|本季度|上(?:个)?月|下(?:个)?月|上(?:个)?季度|下(?:个)?季度|去年|今年|前年|明年|最近|过去\s*\d+|近\s*\d+|截至|至今|上半年|下半年')
_DAY = re.compile(r'20\d{2}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}\s*月\s*\d{1,2}\s*[日号]')
# Year token precedes quarter/month token, including 2018Q1 and YYYY-MM.
_TOKEN = re.compile(r'(?P<iso>20\d{2}[-/]\d{1,2})(?!\d)|(?P<year>20\d{2})(?:\s*年|(?=\s*(?:Q[1-4]|第[一二三四1234]季度)))|第\s*(?P<cq>[一二三四1234])\s*季度|Q\s*(?P<q>[1-4])(?!\d)|(?P<m>\d{1,2})\s*月', re.I)
_CN = dict(zip('一二三四1234', [1,2,3,4,1,2,3,4]))
_OTHER_TIME = re.compile(r'(?:按|以|基于|按照)(?:订单)?(?:送达|实际送达|评价创建|评价|支付|发货|承诺送达)(?:时间|日期|月份)')


# Full-match only: a bare period is a slot replacement, not a new topic.
_PERIOD = r'(?:20\d{2}(?:\s*年)?\s*(?:第\s*[一二三四1234]\s*季度|Q\s*[1-4]|\d{1,2}\s*月)?|20\d{2}[-/]\d{1,2}|第\s*[一二三四1234]\s*季度|Q\s*[1-4]|\d{1,2}\s*月)'
_DATE_ONLY = re.compile(rf'^(?:那(?:么|就)?\s*|改成|改为|换成|换为|只看|仅看)?\s*{_PERIOD}\s*(?:呢|怎么样|如何|是多少)?[。？?！!\s]*$',re.I)
_DATE_COMPARE = re.compile(rf'^(?:那(?:么|就)?\s*)?(?:(?:和|与|跟)\s*{_PERIOD}\s*(?:相比|比较|对比|比)|(?:相比|比较|对比)\s*{_PERIOD})(?:\s*(?:呢|怎么样|如何|差多少|差了多少|增长了多少|下降了多少))?[。？?！!\s]*$',re.I)


def period_followup(q):
    if _DATE_COMPARE.fullmatch(q.strip()): return 'compare'
    if _DATE_ONLY.fullmatch(q.strip()): return 'replace'
    return None


# Relative ranking references a prior period, not a new entity.
_RELATIVE_RANK = re.compile(r'^(?:那(?:么)?|它|该季度|这个季度|这(?:一)?季度)?\s*(?:在)?(?:当年|该年|这一年|同年|全年|那一年)(?:内|中)?(?:的)?(?:排(?:名)?第几|排名多少|排名如何|位列第几|排名)[。？?！!\s]*$')

def relative_rank(q):
    return bool(_RELATIVE_RANK.fullmatch(q.strip()))


def continuation(q, history):
    q=q.strip('。？? ')
    return bool(history and (period_followup(q) or relative_rank(q) or FOLLOW.search(q) or has_business_reference(q)
                or (re.search('为什么|为啥',q) and not re.search(r'20\d{2}',q))
                or history[-1].get('status')=='clarify' or _CONT.match(q)))


def next_month(m):
    y,n=map(int,m.split('-')); return f'{y+(n==12):04d}-{n%12+1:02d}'


def _parse(q, prior=()):
    """Return (state, periods); periods contain inclusive start/end month pairs."""
    # JSON persistence uses lists; normalize once before comparisons and set deduplication.
    prior=tuple(tuple(pair) for pair in prior)
    if _ALL.search(q): return 'all', ()
    if period_followup(q):
        # A standalone four-digit year is an explicit full-year period.
        q=re.sub(r'(?<![\d/-])(20\d{2})(?![\d/年-])(?=\s*(?:(?:相比|比较|对比|比)\s*)?(?:呢|怎么样|如何|是多少|差多少|差了多少|增长了多少|下降了多少)?[。？?！!\s]*$)',r'\1年',q)
    if _DAY.search(q) or _REL.search(q) or _OTHER_TIME.search(q): return 'unparsed', ()
    years={v[:4] for p in prior for v in p}
    year=next(iter(years)) if len(years)==1 else None
    # Expand a compact month range without widening a single explicit month.
    q=re.sub(r'(?<![\d/-])(\d{1,2})\s*(?:[-—~～至到])\s*(\d{1,2})\s*月',r'\1月至\2月',q)
    q=re.sub(r'(\d{1,2}月)\s*-\s*(?=\d{1,2}月)',r'\1至',q)
    if re.search(r'20\d{2}\s*[-—~～至到]\s*20\d{2}',q): return 'unparsed', ()
    # Expand compact month lists (e.g. 2018年5、6月) without inferring a year.
    q=re.sub(r'(?<!\d)(\d{1,2})(?=\s*[、,，和及与]\s*(?:\d{1,2}\s*[、,，和及与]\s*)*\d{1,2}\s*月)',r'\1月',q)
    found=[]; spans=[]; pending=None; pending_span=None
    for t in _TOKEN.finditer(q):
        if t.group('year'):
            if pending is not None:
                found.append((pending+'-01',pending+'-12')); spans.append(pending_span)
            year=t.group('year'); pending=year; pending_span=t.span(); continue
        if t.group('iso'):
            y,m=map(int,re.split('[-/]',t.group('iso'))); year=str(y)
            if not 1<=m<=12: return 'unparsed', ()
            pair=(f'{y}-{m:02d}',)*2
        elif t.group('cq') or t.group('q'):
            if year is None: return 'unparsed', ()
            n=_CN[t.group('cq') or t.group('q')]; pair=(f'{year}-{n*3-2:02d}',f'{year}-{n*3:02d}')
        else:
            if year is None: return 'unparsed', ()
            m=int(t.group('m'))
            if not 1<=m<=12: return 'unparsed', ()
            pair=(f'{year}-{m:02d}',)*2
        spans.append((pending_span[0] if pending_span else t.start(),t.end()))
        pending=None; pending_span=None; found.append(pair)
    if pending:
        found.append((pending+'-01',pending+'-12')); spans.append(pending_span)
    if not found: return ('unparsed', ()) if re.search(r'\b20\d{2}\b',q) else ('none', ())
    # Inspect only connectors BETWEEN period mentions, not metric text after them.
    combined=[found[0]]
    for i,pair in enumerate(found[1:],1):
        connector=q[spans[i-1][1]:spans[i][0]].strip()
        if re.fullmatch(r'(?:至|到|—|~|～|-)',connector):
            if combined[-1][0]>pair[1]: return 'unparsed', ()
            combined[-1]=(combined[-1][0],pair[1])
        else: combined.append(pair)
    found=combined
    if len(found)==1 and len(prior)==1 and (_COMPARE.search(q) or period_followup(q)=='compare') and not _OVERRIDE.search(q):
        # A direct follow-up comparison adds the second period; explicit replacement does not.
        if found[0]!=prior[0]: found=list(prior)+found
    return 'confirmed',tuple(sorted(set(found)))


def resolve_scope(question, history=()):
    """Rebuild only the current contiguous topic, independent of prompt truncation.

    Returns JSON-compatible state with provenance; old sessions need no migration.
    Never reads model SQL, interpretation, tool arguments or results as authorization.
    """
    periods=(); state='none'; sources=[]; prefix=[]
    turns=[h.get('question','') for h in history]+[question]
    for q in turns:
        follow=continuation(q,prefix)
        if not follow: periods=(); state='none'; sources=[]
        parsed,new=_parse(q,periods if follow else ())
        if parsed!='none':
            if parsed=='confirmed':
                retained=bool(set(periods)&set(new)) and follow
                sources=(sources if retained else [])+[q]
            else: sources=[q]
            state=parsed; periods=new
        elif follow and _OVERRIDE.search(q) and re.search(r'时间|日期|时期|月份|年份',q):
            state='unparsed'; periods=(); sources=[q]
        prefix.append({'question':q,'status':history[len(prefix)].get('status') if len(prefix)<len(history) else 'success'})
    return {'state':state,'periods':[list(p) for p in periods], 'time_field':'orders.order_purchase_timestamp' if state=='confirmed' else None,
            'source_questions':sources[-4:], 'inherited':bool(state=='confirmed' and sources and sources[-1]!=question)}


def scope_instruction(scope):
    if not scope or scope.get('state')!='confirmed': return ''
    intervals=[f'{a}-01 <= 下单时间 < {next_month(b)}-01' for a,b in scope['periods']]
    return '用户已确认的时间范围（源自用户原话，不得因子问题扩大或改动）：'+'；'.join(intervals)+'。比较/分组须保留对应期间；可按需要在其内下钻。'


def _intervals(scope):
    return [(datetime.fromisoformat(a+'-01'),datetime.fromisoformat(next_month(b)+'-01')) for a,b in scope['periods']]


def merge_ranges(ranges):
    out=[]
    for lo,hi in sorted(ranges):
        if lo>=hi: continue
        if out and lo<=out[-1][1]: out[-1]=(out[-1][0],max(hi,out[-1][1]))
        else: out.append((lo,hi))
    return out


def intersect_ranges(left,right):
    return merge_ranges((max(a,c),min(b,d)) for a,b in left for c,d in right)


class ScopeError(ValueError):
    """Confirmed full-month scope cannot be proved for the generated query."""


def check_sql_scope(sql, scope, *, require_full=False):
    """Narrow AST check: every base orders source must be bounded by user scope.

    Handles literal half-open timestamp predicates and AND/OR combinations in
    WHERE. Unknown expressions are treated as unconstrained, not as proof.
    Deliberately not a general SQL semantic verifier (V6.1). A valid but
    unrecognized date expression can be repaired to canonical bounds.
    """
    if not scope or scope.get('state')!='confirmed': return
    from sqlglot import exp, parse_one
    from sqlglot.optimizer.scope import traverse_scope
    allowed=merge_ranges(_intervals(scope))
    universe=[(datetime.min,datetime.max)]
    checked=0; observed=[]
    for node in traverse_scope(parse_one(sql,read='mysql')):
        sources=node.selected_sources
        for alias,(_,source) in sources.items():
            if not isinstance(source,exp.Table) or source.name.lower()!='orders': continue
            checked+=1
            def is_field(e):
                return isinstance(e,exp.Column) and e.name.lower()=='order_purchase_timestamp' and (e.table.lower()==alias.lower() if e.table else len(sources)==1)
            def literal(e):
                if not isinstance(e,exp.Literal) or not e.is_string: return None
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?)?',e.this): return None
                try: return datetime.fromisoformat(e.this)
                except ValueError: return None
            def ranges(e):
                if isinstance(e,exp.Paren): return ranges(e.this)
                if isinstance(e,exp.And): return intersect_ranges(ranges(e.this),ranges(e.expression))
                if isinstance(e,exp.Or): return merge_ranges(ranges(e.this)+ranges(e.expression))
                if isinstance(e,(exp.GTE,exp.GT,exp.LT,exp.LTE,exp.EQ)):
                    op=type(e); a,b=e.this,e.expression
                    if is_field(b):
                        a,b=b,a; op={exp.GTE:exp.LTE,exp.GT:exp.LT,exp.LT:exp.GT,exp.LTE:exp.GTE,exp.EQ:exp.EQ}[op]
                    if not is_field(a) or (v:=literal(b)) is None: return universe
                    after=v+timedelta(microseconds=1)
                    return {exp.GTE:[(v,datetime.max)],exp.GT:[(after,datetime.max)],exp.LT:[(datetime.min,v)],exp.LTE:[(datetime.min,after)],exp.EQ:[(v,after)]}[op]
                if isinstance(e,exp.Between) and is_field(e.this):
                    a,b=literal(e.args.get('low')),literal(e.args.get('high'))
                    if a is not None and b is not None: return merge_ranges([(a,b+timedelta(microseconds=1))])
                return universe
            where=node.expression.args.get('where')
            actual=ranges(where.this) if where else universe
            if not actual or intersect_ranges(actual,allowed)!=actual:
                raise ScopeError('无法确认SQL限定在用户已确认时间范围；请使用明确的下单时间 >= 起始日 AND 下单时间 < 结束日条件。')
            observed.extend(actual)
    if not checked: raise ScopeError('无法确认SQL使用订单下单时间；请核查订单关联及时间口径。')
    if require_full and merge_ranges(observed)!=allowed:
        raise ScopeError('SQL未覆盖所有已确认期间；请按原问题返回完整时间范围。')


def check_tool_scope(question, confirmed_scope):
    """Reject an explicitly widened child request before spending an NL2SQL call."""
    if confirmed_scope.get('state')!='confirmed': return
    child=resolve_scope(question)
    if child['state']=='all': raise ScopeError('子查询不得扩大为全历史')
    if child['state']=='confirmed':
        actual=merge_ranges(_intervals(child)); allowed=merge_ranges(_intervals(confirmed_scope))
        if intersect_ranges(actual,allowed)!=actual:
            raise ScopeError('子查询时间超出用户已确认范围；请使用本次会话的 confirmed_time_scope')


def snapshot_outside(scope, knowledge):
    """Only wholly disjoint dates, using the documented snapshot, not fixed-tool limits."""
    if scope.get('state')!='confirmed': return None
    snap=knowledge.get('data_quality',{}).get('snapshot',{})
    try:
        lo=datetime.fromisoformat(snap['order_purchase_min']); hi=datetime.fromisoformat(snap['order_purchase_max'])
    except (ValueError,KeyError,TypeError): return None
    if all(b<=lo or a>hi for a,b in _intervals(scope)):
        return f'本次指定期间超出当前知识库记录的历史订单数据范围（{lo.date()} 至 {hi.date()}），无法提供该期间指标；不代表真实销售额为零。可改查有数据的年份。'
    return None


def period_lookup_instruction(intent):
    if not intent: return ''
    periods=intent['periods']; mid=intent['metric']
    labels=[a+'~'+b for a,b in periods]
    return ('本次为用户已确认的单指标纯时间追问，继承指标 '+mid+'，按指标标准口径。'
            '每个指定期间整体聚合一次，不得擅自按月、日、商品等细分；'
            '若为单个期间则仅返回该期间整体指标值；若为两个期间则返回 period 和 '+mid+
            ' 两列，每个期间一行，period 精确使用以下标签：'+ '、'.join(labels)+
            '。保留未舍入数值；不通过简单平均或求和月度非可加指标计算季度/年度值。')


def _period_labels(pair):
    a,b=pair; y,m=map(int,a.split('-')); y2,m2=map(int,b.split('-'))
    labels={a+'~'+b,a+'至'+b,a+'—'+b}
    if a==b: labels.add(a)
    if y==y2 and m==1 and m2==12: labels.update((str(y),f'{y}年'))
    if y==y2 and m in (1,4,7,10) and m2==m+2:
        n=(m-1)//3+1
        labels.update((f'{y}Q{n}',f'{y}-Q{n}',f'{y}年第{n}季度',f'{y}年第{"一二三四"[n-1]}季度'))
    return labels


def validate_period_result(intent, columns, rows, truncated):
    """Check returned shape/period labels, not general SQL business semantics."""
    if not intent: return
    mid=intent['metric']; periods=intent['periods']
    if truncated or len(rows)!=len(periods) or mid not in columns or len(set(columns))!=len(columns):
        raise ScopeError('结果粒度不符合要求：每个完整指定期间应有一行标准指标值，不应返回逐月明细。')
    if len(periods)==1 and list(columns)==[mid]: return
    keys=[c for c in columns if c!=mid]
    if len(keys)!=1 or keys[0] not in ('period','quarter','year','month'):
        raise ScopeError('请返回 period 与标准指标两列，不要附加未请求的分组维度。')
    pos=columns.index(keys[0]); labels=[str(r[pos]).upper() for r in rows]
    if not all(sum(v in {s.upper() for s in _period_labels(p)} for v in labels)==1 for p in periods):
        raise ScopeError('返回期间标签无法与已确认期间一一对应，请使用 YYYY-MM~YYYY-MM 标签。')


def period_comparison(intent, columns, rows):
    from decimal import Decimal, InvalidOperation
    if not intent or intent['operation']!='compare' or len(rows)!=2: return None
    mid=intent['metric']; pos=columns.index(mid); key=1-pos
    ordered=[]
    for p in intent['periods']:
        labels={v.upper() for v in _period_labels(p)}
        r=next(r for r in rows if str(r[key]).upper() in labels)
        try: v=Decimal(str(r[pos]))
        except (InvalidOperation,TypeError,ValueError): return None
        if not v.is_finite(): return None
        ordered.append(v)
    base,current=ordered; delta=current-base
    return {'metric':mid,'periods':intent['periods'],'base':str(base),'current':str(current),'delta':str(delta),'relative_pct':str(delta/base*100) if base else None}
