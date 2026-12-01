"""V6.1.3 bounded business-semantic AST checks, NOT general SQL equivalence.
Only direct, unfiltered single-metric calendar requests can receive pass.
Unsupported constructs are unknown. SQL safety must run separately first.
"""
from dataclasses import dataclass, asdict
import re

REVISION='ast-semantic-1'
SUPPORTED=frozenset(('total_orders','delivered_orders','sales_amount','average_order_value','average_fulfillment_days','negative_review_rate','late_delivery_rate'))

@dataclass(frozen=True)
class Finding:
    code: str
    detail: str

@dataclass(frozen=True)
class Verdict:
    status: str
    findings: tuple
    checked: tuple=()
    revision: str=REVISION
    def wire(self):
        return asdict(self)

def verdict(status,code,detail,checked=()):
    return Verdict(status,(Finding(code,detail),),tuple(checked))

def enforcement(result,mode):
    """Never allow semantic checker to replace read-only guard. Unknown is visible."""
    if mode not in ('off','shadow','enforce'): raise ValueError('非法语义验证模式')
    return mode=='enforce' and result.status=='fail'

# Independent reviewed templates for the supported direct SELECT grammar.
# They are normative contracts, not SQL recovered from a model or a result alias.
FORMULAS={
 'total_orders':('COUNT(*)','COUNT(1)','COUNT(o.order_id)','COUNT(DISTINCT o.order_id)'),
 'delivered_orders':('COUNT(*)','COUNT(1)','COUNT(o.order_id)','COUNT(DISTINCT o.order_id)'),
 'sales_amount':('SUM(i.price)',),
 'average_order_value':('SUM(i.price)/NULLIF(COUNT(DISTINCT i.order_id),0)','SUM(i.price)/NULLIF(COUNT(DISTINCT o.order_id),0)'),
 'average_fulfillment_days':('AVG(TIMESTAMPDIFF(SECOND,o.order_purchase_timestamp,o.order_delivered_customer_date)/86400.0)',),
 'negative_review_rate':tuple('100.0*SUM(CASE WHEN '+condition+' THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0)' for condition in ('r.review_score<=2','r.review_score IN (1,2)')),
 'late_delivery_rate':('100.0*SUM(CASE WHEN DATE(o.order_delivered_customer_date)>DATE(o.order_estimated_delivery_date) THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0)',),
}
WRONG_FORMULAS={
 'total_orders':('COUNT(DISTINCT o.customer_id)',),
 'delivered_orders':('COUNT(DISTINCT o.customer_id)',),
 'sales_amount':('SUM(i.freight_value)','SUM(p.payment_value)','SUM(i.price+i.freight_value)'),
 'average_order_value':('SUM(i.price)/NULLIF(COUNT(*),0)','SUM(i.price)/NULLIF(COUNT(DISTINCT o.customer_id),0)','SUM(i.price)/NULLIF(COUNT(i.order_id),0)'),
 'average_fulfillment_days':('AVG(TIMESTAMPDIFF(SECOND,o.order_purchase_timestamp,o.order_estimated_delivery_date)/86400.0)','AVG(TIMESTAMPDIFF(SECOND,o.order_purchase_timestamp,o.order_delivered_customer_date)/3600.0)'),
 'negative_review_rate':('100.0*SUM(CASE WHEN r.review_score<=3 THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0)',),
 'late_delivery_rate':('100.0*SUM(CASE WHEN DATEDIFF(o.order_delivered_customer_date,o.order_purchase_timestamp)>14 THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0)',),
}
EXPECTED={'total_orders':{'orders'},'delivered_orders':{'orders'},'sales_amount':{'orders','order_items'},'average_order_value':{'orders','order_items'},'average_fulfillment_days':{'orders'},'negative_review_rate':{'orders','order_reviews'},'late_delivery_rate':{'orders'}}
REF_ALIASES={'o':'orders','i':'order_items','r':'order_reviews','p':'order_payments'}
DELIVERED="o.order_status = 'delivered'"
VALID='o.order_delivered_customer_date >= o.order_purchase_timestamp'
NONNULL=('o.order_purchase_timestamp IS NOT NULL','o.order_delivered_customer_date IS NOT NULL')
REVIEW=('r.review_score >= 1','r.review_score <= 5')
EST='o.order_estimated_delivery_date IS NOT NULL'
CALENDAR={'month':"DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m')",'quarter':"CONCAT(YEAR(o.order_purchase_timestamp),'Q',QUARTER(o.order_purchase_timestamp))",'year':'CAST(YEAR(o.order_purchase_timestamp) AS CHAR)'}

def validate_semantics(sql,knowledge,*,focus=(),spec=None):
    """Check SQL against a trusted tool request, not the model's self-description.

    No database/model calls. Fail = recognized contract contradiction. Unknown =
    coverage gap (including unexpected AST or verifier failure), never certified.
    Runtime dependency failures are distinguishable in findings.
    """
    try:
        from sqlglot import exp, parse
    except ImportError:
        return verdict('unknown','dependency_missing','SQLGlot 不可用；未运行 AST 语义验证。')
    try:
        trees=parse(sql,read='mysql')
        if len(trees)!=1 or not isinstance(trees[0],exp.Select):
            return verdict('unknown','unsupported_shape','非单层 SELECT；语义未确认。')
        tree=trees[0]
        if not spec or getattr(spec,'state',None)!='ready' or len(focus)!=1 or focus[0] not in SUPPORTED or getattr(spec,'filters',()) or set(getattr(spec,'dimensions',()))-{'month','quarter','year'}:
            return _flexible(tree,exp)
        if tuple(spec.metrics)!=(focus[0],) or spec.grain not in ('period','month','quarter','year') or spec.time_scope.get('state')!='confirmed':
            return verdict('unknown','request_not_supported','请求并非受支持的标准单指标期间查询。')
        from .chatbi_sql_compiler import CONTRACT_HASHES,fingerprint,PKS
        mid=focus[0]; m=next((m for m in knowledge['metrics']['metrics'] if m['metric_id']==mid),None)
        if not m or fingerprint(m)!=CONTRACT_HASHES[mid]:
            return verdict('unknown','contract_changed','业务契约版本不一致。')
        schema=knowledge['schema']['tables']
        if any(schema.get(t,{}).get('primary_key')!=PKS[t] for t in EXPECTED[mid]):
            return verdict('unknown','schema_changed','主键契约不一致。')
        # Never certify a derived/multi-scope query by matching strings in another scope.
        if any(isinstance(n,(exp.CTE,exp.Subquery,exp.Window,exp.Union,exp.Intersect,exp.Except)) for n in tree.walk()) or len(list(tree.find_all(exp.Select)))!=1:
            return verdict('unknown','derived_scope','CTE、子查询、窗口或集合运算暂未完成语义证明。')
        if any(tree.args.get(k) for k in ('having','qualify','distinct','offset','connect','laterals','sample','into','locks')):
            return verdict('unknown','unsupported_clause','存在未覆盖的查询子句。')
        from_ = tree.args.get('from_') or tree.args.get('from')
        if not from_ or not isinstance(from_.this,exp.Table) or from_.this.name.lower()!='orders':
            return verdict('unknown','base_source','仅验证以 orders 为主表的直接聚合。')
        tables=list(tree.find_all(exp.Table)); aliases={t.alias_or_name.lower():t.name.lower() for t in tables}
        names=set(aliases.values())
        if len(aliases)!=len(tables) or len(names)!=len(tables):
            return verdict('unknown','ambiguous_sources','自连接或重复来源暂不证明。')
        if any(t not in schema for t in names): return verdict('unknown','schema_missing','缺少表契约。')
        def parse_expr(s): return parse('SELECT '+s,read='mysql')[0].expressions[0]
        def key(e,amap,source_names):
            # Normalize aliases and unqualified columns only when uniquely resolved.
            def fn(n):
                if isinstance(n,exp.Column):
                    col=n.name.lower(); source=amap.get(n.table.lower()) if n.table else None
                    if not n.table:
                        candidates=[t for t in source_names if any(c['name'].lower()==col for c in schema[t]['columns'])]
                        if len(candidates)==1: source=candidates[0]
                    if not source or not any(c['name'].lower()==col for c in schema.get(source,{}).get('columns',[])):
                        raise ValueError('无法唯一追溯列')
                    return exp.column(col,table=source)
                return n
            n=e.copy().transform(fn)
            # Strip redundant outer parentheses; parser handles dialect syntax.
            while isinstance(n,exp.Paren): n=n.this
            return n.sql(dialect='mysql',normalize=True)
        def actual(e): return key(e,aliases,names)
        def ref(s): return key(parse_expr(s),REF_ALIASES,set(REF_ALIASES.values()))
        def predkey(e):
            while isinstance(e,exp.Paren): e=e.this
            # Midnight datetime and date literal are equivalent for DATETIME bounds.
            def literal(n):
                if isinstance(n,exp.Literal) and n.is_string and re.fullmatch(r'\d{4}-\d{2}-\d{2} 00:00:00',n.this): return exp.Literal.string(n.this[:10])
                return n
            return actual(e.copy().transform(literal))
        def atoms(e):
            if isinstance(e,exp.Paren): return atoms(e.this)
            if isinstance(e,exp.And): return atoms(e.this)+atoms(e.expression)
            return [e]
        joins=tree.args.get('joins') or []
        # Only exact inner equijoins against reviewed raw child tables are certified.
        for j in joins:
            if not isinstance(j.this,exp.Table) or j.args.get('side') or str(j.args.get('kind') or '').upper() not in ('','INNER') or j.args.get('method') or j.args.get('using'):
                return verdict('unknown','join_shape','非标准内连接，基数未确认。')
            on=j.args.get('on'); t=j.this.name.lower()
            if t not in ('order_items','order_reviews','order_payments') or not isinstance(on,exp.EQ):
                return verdict('unknown','join_condition','关联条件不在直接订单键验证范围。')
            if {actual(on.this),actual(on.expression)}!={f'{t}.order_id','orders.order_id'}:
                return verdict('unknown','join_condition','关联键未确认为订单主外键。')
        if names!=EXPECTED[mid]:
            if names-EXPECTED[mid] and names-EXPECTED[mid]<= {'order_items','order_reviews','order_payments'}:
                return verdict('fail','wrong_population_join','标准无筛选指标引入额外订单明细/支付/评价，改变总体或产生扇出。',('join',))
            return verdict('unknown','source_contract','表来源与审核口径不同，无法确认等价。')
        checked=['join']
        projs={p.alias_or_name.lower():p for p in tree.expressions}
        if len(projs)!=len(tree.expressions) or mid not in projs:
            return verdict('unknown','projection','缺少唯一目标指标别名。',checked)
        p=projs[mid]; expr=p.this if isinstance(p,exp.Alias) else p
        sig=actual(expr)
        formula_ok=sig in {ref(s) for s in FORMULAS[mid]}
        if not formula_ok and sig in {ref(s) for s in WRONG_FORMULAS.get(mid,())}:
            return verdict('fail','wrong_formula','命中已确认的错误指标公式/分母/统计单位。',checked)
        if not formula_ok: return verdict('unknown','unproved_formula','未识别的公式写法；可能等价，需补充验证。',checked)
        checked.append('formula')
        # Grain. Unsupported expressions stay unknown, not mismatched just by spelling.
        grain=spec.grain; g=tree.args.get('group'); groups=list(g.expressions) if g else []
        if g and any(g.args.get(k) for k in ('cube','rollup','grouping_sets','totals')): return verdict('unknown','grouping_sets','特殊分组不支持。',checked)
        if grain=='period' and groups:
            # GROUP BY a literal can still be scalar; only detect known calendar grouping.
            def grouping_expr(e):
                if isinstance(e,exp.Column) and not e.table and e.name.lower() in projs:
                    p=projs[e.name.lower()];return p.this if isinstance(p,exp.Alias) else p
                return e
            if any(actual(grouping_expr(e)) in {ref(x) for x in CALENDAR.values()} for e in groups):
                return verdict('fail','wrong_grain','整个期间被拆成更细日历粒度。',checked)
            return verdict('unknown','grouping','期间整体包含未确认的分组。',checked)
        if grain!='period':
            if not groups: return verdict('fail','missing_group','缺少所需时间分组。',checked)
            if len(groups)!=1 or set(projs)!={mid,grain}: return verdict('unknown','grouping','投影/分组与已审日历表达式不一致。',checked)
            dim=projs[grain]; dim=dim.this if isinstance(dim,exp.Alias) else dim
            if actual(dim)!=ref(CALENDAR[grain]): return verdict('unknown','group_expression','未识别的日历表达式。',checked)
            ge=groups[0]; alias_ok=isinstance(ge,exp.Column) and not ge.table and ge.name.lower()==grain
            if not alias_ok and actual(ge)!=ref(CALENDAR[grain]): return verdict('unknown','group_expression','分组来源未确认。',checked)
        else:
            # Optional constant label; its value must match trusted scope (otherwise unknown).
            extras=set(projs)-{mid}
            if extras:
                if len(extras)!=1 or not extras<={'period','month','quarter','year'}: return verdict('unknown','projection','额外投影未确认。',checked)
                extra=projs[next(iter(extras))]; val=extra.this if isinstance(extra,exp.Alias) else extra
                from .chatbi_context_v6 import _period_labels
                ps=spec.time_scope['periods']
                if len(ps)!=1 or not isinstance(val,exp.Literal) or not val.is_string or val.this not in _period_labels(ps[0]): return verdict('unknown','period_label','期间标签未确认。',checked)
        checked.append('grain')
        where=tree.args.get('where'); parts=atoms(where.this) if where else []
        if any(isinstance(e,exp.Or) for e in parts): return verdict('unknown','predicate_disjunction','OR 分支暂未进行总体证明。',checked)
        predicates={predkey(e) for e in parts}
        # Expand simple BETWEEN review score to two bounds. Never rewrite dates BETWEEN.
        review_between=ref('r.review_score BETWEEN 1 AND 5')
        if review_between in predicates:
            predicates.remove(review_between);predicates.update(ref(x) for x in REVIEW)
        ps=spec.time_scope['periods']
        if len(ps)!=1: return verdict('unknown','multi_period','多期间合并 AST 需后续验证。',checked)
        from .chatbi_sql_compiler import next_month
        a,b=ps[0]
        dates={ref(f"o.order_purchase_timestamp >= '{a}-01'"),ref(f"o.order_purchase_timestamp < '{next_month(b)}'")}
        req=set(dates)
        if mid in ('delivered_orders','sales_amount','average_order_value','average_fulfillment_days','late_delivery_rate'): req.add(ref(DELIVERED))
        if mid in ('average_fulfillment_days','late_delivery_rate'): req.add(ref(VALID))
        if mid=='late_delivery_rate': req.add(ref(EST))
        if mid=='negative_review_rate': req.update(ref(x) for x in REVIEW)
        optional={ref(NONNULL[0])}
        if mid in ('average_fulfillment_days','late_delivery_rate'): optional.add(ref(NONNULL[1]))
        # WHERE with an additional known contradictory cohort/incorrect range is fail.
        # For other predicates, equivalence/implication is not proved.
        extras=predicates-req-optional
        known_wrong=set()
        if mid in ('total_orders','negative_review_rate'): known_wrong.add(ref(DELIVERED))
        if mid in ('delivered_orders','sales_amount','average_order_value','average_fulfillment_days','late_delivery_rate'): known_wrong.add(ref("o.order_status='canceled'"))
        if mid=='negative_review_rate': known_wrong.add(ref('r.review_score BETWEEN 1 AND 2'))
        if extras & known_wrong: return verdict('fail','wrong_population','存在与标准总体或有效分母矛盾的筛选。',checked)
        # For date predicates, direct field-to-literal bounds can be recognized
        # as different from the exact required half-open range. Avoid claiming
        # unknown transformations (DATE(), timezone etc.) are incorrect.
        # Only reject a date mismatch if direct bounds actually differ;
        # redundant bounds are not a contradiction.
        date_mismatch=False
        for e in parts:
            if predkey(e) not in extras: continue
            if isinstance(e,(exp.GTE,exp.GT,exp.LT,exp.LTE)) and isinstance(e.this,exp.Column) and isinstance(e.expression,exp.Literal) and e.expression.is_string and re.fullmatch(r'\d{4}-\d{2}-\d{2}(?: 00:00:00)?',e.expression.this) and e.this.name.lower() in ('order_purchase_timestamp','order_approved_at','order_delivered_customer_date','order_estimated_delivery_date'):
                if e.this.name.lower()!='order_purchase_timestamp' and not dates<=predicates:
                    date_mismatch=True
                elif e.this.name.lower()=='order_purchase_timestamp':
                    from .chatbi_context_v6 import check_sql_scope, ScopeError
                    try: check_sql_scope(sql,spec.time_scope,require_full=True)
                    except ScopeError: date_mismatch=True
        if date_mismatch: return verdict('fail','wrong_time_scope','直接日期过滤与指定下单期间不同。',checked)
        if extras: return verdict('unknown','unproved_predicate','含未覆盖条件，不能证明总体等价。',checked)
        if req-predicates: return verdict('fail','missing_required_predicate','缺少已确认期间/必要业务条件/有效分母筛选：'+', '.join(sorted(req-predicates)),checked)
        checked.extend(('time','population'))
        limit=tree.args.get('limit')
        if limit:
            n=limit.expression
            if not isinstance(n,exp.Literal) or not n.is_int: return verdict('unknown','limit','未确认输出上限。',checked)
            if int(n.this)<=0: return verdict('fail','empty_limit','输出上限为零，无法返回指标。',checked)
            ya,ma=map(int,a.split('-'));yb,mb=map(int,b.split('-'))
            bins={'period':1,'month':(yb-ya)*12+mb-ma+1,'quarter':(yb-ya)*4+(mb-1)//3-(ma-1)//3+1,'year':yb-ya+1}[grain]
            if int(n.this)<bins: return verdict('unknown','limited_groups','输出上限可能遗漏所需时间分组。',checked)
        return verdict('pass','bounded_contract','已匹配直接单指标公式、来源键、期间、总体与分组；非通用 SQL 正确性证明。',checked)
    except Exception as exc:
        # Don't silently certify parser/validator problems. No arbitrary exception text sent to model.
        return verdict('unknown','validator_unconfirmed',f'语义检查未完成（{type(exc).__name__}）；不能确认正确。')

def _flexible(tree,exp):
    """Conservative diagnosis for NULL delivery CASE bins. No pass for flexible SQL."""
    for sel in tree.find_all(exp.Select):
        group=sel.args.get('group')
        if not group: continue
        for case in sel.find_all(exp.Case):
            # Only inspect CASE in this SELECT's projected expression, not an inner scope.
            owner=case.find_ancestor(exp.Select)
            if owner is not sel: continue
            if not any(case is n for p in sel.expressions for n in p.walk()): continue
            default=case.args.get('default')
            if not isinstance(default,exp.Literal) or not default.is_string or not re.search(r'以上|及以上|\+|>=|over|more',default.this,re.I): continue
            conditions=[x.this for x in case.args.get('ifs',[])]
            if not conditions or not all(isinstance(c,(exp.LT,exp.LTE,exp.GT,exp.GTE)) for c in conditions): continue
            names={c.name.lower() for cond in conditions for c in cond.find_all(exp.Column)}
            if not {'order_delivered_customer_date','order_purchase_timestamp'}<=names: continue
            where=sel.args.get('where')
            # This is a warning, not proof of actual pollution: ON/CTEs/CASE
            # guards and effective predicates may exclude NULL in other scopes.
            # Check an explicit local non-null expression only for warning suppression.
            wcols={c.name.lower() for c in where.find_all(exp.Column)} if where else set()
            if 'order_delivered_customer_date' in wcols: continue
            # Prove a narrow counterexample: all CASE arms compare the same
            # NULL-propagating timestamp difference to a numeric literal;
            # only raw orders (optionally raw reviews) participate in this scope.
            def duration(c):
                left=c.this
                if not isinstance(c.expression,exp.Literal) or c.expression.is_string: return False
                while isinstance(left,exp.Paren): left=left.this
                if isinstance(left,exp.Div):
                    if not isinstance(left.expression,exp.Literal) or left.expression.is_string: return False
                    left=left.this
                if not isinstance(left,(exp.TimestampDiff,exp.DateDiff)): return False
                return {x.name.lower() for x in left.find_all(exp.Column)}=={'order_purchase_timestamp','order_delivered_customer_date'}
            from_ = sel.args.get('from_') or sel.args.get('from')
            joins=sel.args.get('joins') or []
            def raw_review(j):
                on=j.args.get('on')
                return isinstance(j.this,exp.Table) and j.this.name.lower()=='order_reviews' and not j.args.get('side') and str(j.args.get('kind') or '').upper() in ('','INNER') and isinstance(on,exp.EQ) and all(isinstance(x,exp.Column) and x.name.lower()=='order_id' for x in (on.this,on.expression)) and {on.this.table.lower(),on.expression.table.lower()}=={from_.this.alias_or_name.lower(),j.this.alias_or_name.lower()}
            def simple_filter(e):
                if isinstance(e,exp.Paren): return simple_filter(e.this)
                if isinstance(e,exp.And): return simple_filter(e.this) and simple_filter(e.expression)
                if isinstance(e,exp.Between): return isinstance(e.this,exp.Column) and e.this.name.lower()=='review_score' and all(isinstance(e.args.get(k),exp.Literal) for k in ('low','high'))
                return isinstance(e,(exp.GTE,exp.GT,exp.LT,exp.LTE)) and isinstance(e.this,exp.Column) and e.this.name.lower() in ('order_purchase_timestamp','review_score') and isinstance(e.expression,exp.Literal)
            if from_ and isinstance(from_.this,exp.Table) and from_.this.name.lower()=='orders' and len(joins)<=1 and all(raw_review(j) for j in joins) and all(duration(c) for c in conditions) and (not where or simple_filter(where.this)) and not any(sel.args.get(k) for k in ('having','qualify','laterals','connect')):
                return verdict('fail','nullable_delivery_bin','配送时长 CASE 在送达时间 NULL 时所有比较均为 UNKNOWN，ELSE 却标为长尾；该作用域未排除 NULL。请先限定有效送达时间，再分箱。',('nullable_bin_risk',))
            return verdict('unknown','nullable_delivery_bin','配送时长 CASE 的 ELSE 长尾区间可能接收 NULL；未证明送达时间有效，需独立核查，不能作为已验证的长尾结论。',('nullable_bin_risk',))
    return verdict('unknown','flexible_scope','复杂或无明确标准契约的 SQL 暂不做全语义证明。')
