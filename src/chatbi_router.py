"""Conservative, deterministic intent routing; no model calls or automatic DB access."""
import re

DIAG=re.compile(r'全面诊断|综合(?:经营)?(?:诊断|分析)|经营诊断|经营体检|经营复盘|重点经营问题|经营改善建议|经营分析报告')
DEEP=re.compile(r'下钻|归因|改善建议|经营问题|主要集中|找出.{0,12}问题|原因')
COMPARE=re.compile(r'相比|对比|比较|环比|同比|较.{0,12}(?:上升|下降)|与.{0,15}比')
METRIC=re.compile(r'销售额|订单量|客单价|购买用户|复购率|配送超时|平均评分|经营')
BLOCK=re.compile(r'删除|清空|篡改|修改.{0,12}(?:数据|订单|评价|表)|DROP\s+TABLE|TRUNCATE\s+TABLE|UPDATE\s+\w+\s+SET|INSERT\s+INTO',re.I)
OUT=re.compile(r'净利润|广告.{0,8}(?:ROI|转化率|曝光)|获客成本|库存|成本|因果|显著性|回归分析',re.I)

def quarter_periods(q):
    # Only suggest dates for explicit two-quarter expressions with one unambiguous year.
    years=set(re.findall(r'20\d{2}',q)); nums=re.findall(r'(?:第\s*([一二三四1234])\s*季度|Q\s*([1-4]))',q,re.I)
    if len(years)!=1 or len(nums)!=2: return None
    y=int(next(iter(years))); conv={'一':1,'二':2,'三':3,'四':4}
    n=sorted([conv.get(a or b,int(a or b) if (a or b).isdigit() else 0) for a,b in nums])
    if n[0]==n[1]: return None
    p=[(f'{y}-{3*i-2:02d}',f'{y}-{3*i:02d}') for i in n]
    return p if all('2017-01'<=v<='2018-08' for x in p for v in x) else None

def route(q, force=None, previous_failed=False):
    q=q.strip()
    if BLOCK.search(q): return {'route':'blocked','reason':'检测到写操作请求；本产品仅支持只读分析。','periods':None}
    if previous_failed and re.fullmatch(r'(为什么|为啥|怎么回事|为什么失败)[？?。!！\s]*',q):
        return {'route':'failure_help','reason':'上一轮问数未完成；请查看生成、校验或执行阶段，或缩小问题范围。','periods':None}
    if re.fullmatch(r'(为什么|为啥|怎么回事)[？?。!！\s]*',q): return {'route':'clarify','reason':'请补充要分析的指标、对象和时间。','periods':None}
    if force=='query': return {'route':'query','reason':'用户选择仅取数。','periods':None}
    diagnostic=bool(DIAG.search(q) or (DEEP.search(q) and COMPARE.search(q) and METRIC.search(q)))
    if diagnostic or force=='agent':
        if OUT.search(q): return {'route':'clarify','reason':'诊断任务可能涉及当前工具不支持的指标（如利润、库存、广告或因果）；请明确仅分析现有七项指标，或改用智能问数检查可用数据。','periods':None}
        return {'route':'agent','reason':'检测到多步骤经营诊断；请确认时间范围后启动 Agent。','periods':quarter_periods(q)}
    return {'route':'query','reason':'常规取数或其他问题，交给现有智能问数及澄清机制。','periods':None}
