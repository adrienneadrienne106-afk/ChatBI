"""Exact calendar-month equivalence; never aggregates or averages measures."""
import re

MONTH = re.compile(r'20\d{2}-(?:0[1-9]|1[0-2])')

def month_scope(periods):
    if not isinstance(periods,(list,tuple)) or not periods:return None
    out=set()
    for p in periods:
        if not isinstance(p,(list,tuple)) or len(p)!=2 or not all(isinstance(m,str) and MONTH.fullmatch(m) for m in p) or p[0]>p[1]:return None
        a,b=p
        start=int(a[:4])*12+int(a[5:])-1;end=int(b[:4])*12+int(b[5:])-1
        for i in range(start,end+1):
            m=f'{i//12:04d}-{i%12+1:02d}'
            if m in out:return None
            out.add(m)
    return out

def singleton_months(periods):
    scope=month_scope(periods)
    return scope if scope is not None and all(p[0]==p[1] for p in periods) else None

def month_rows_equivalent(requested, evidence_periods):
    """A month row is an entire requested period iff each target is one month."""
    target=singleton_months(requested);actual=month_scope(evidence_periods)
    return bool(target and actual and actual<=target)

GRAIN_PROMPT='''\n【时间统计粒度契约】时间范围和分组粒度是不同参数。连续时间范围的单值查询（从某月到某月、某季度、某年）默认对整个范围聚合，grain=period；除非用户要求各月/逐月/趋势/每期分别等分组输出。比较两段时间，分别对每个期间整体聚合；若每段恰好一个自然月，按月结果也可等价，但不得把多月期间的月度指标当作整体指标或取平均。多个指标“分别是多少”不等于时间按月分组。历史追问保留已确定粒度，用户明确要求改变时才改变。存在影响结果且无法合理默认的粒度冲突时澄清；不要为了避免歧义而普遍多问。'''
