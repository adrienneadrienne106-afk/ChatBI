"""Bounded deterministic analysis of returned evidence; no SQL or arbitrary code."""
from decimal import Decimal
from .chatbi_report_v6 import number,fmt

CATEGORIES={'watches_gifts':'手表与礼品','housewares':'家居用品','health_beauty':'健康美容','computers_accessories':'计算机配件','sports_leisure':'运动休闲','unknown':'未知品类','no_item':'无商品明细','bed_bath_table':'床浴用品','furniture_decor':'家具装饰','telephony':'通信设备','stationery':'文具','cool_stuff':'创意用品','auto':'汽车用品','baby':'母婴用品','toys':'玩具','electronics':'电子产品','pet_shop':'宠物用品'}
def category_label(x):
    return CATEGORIES.get(str(x),str(x))

def analyze(evidence, eid, column, operation):
    e=next((x for x in evidence if x['id']==eid),None)
    if not e or column not in e.get('numeric',[]) or e.get('mixed_metrics') or e.get('truncated'):
        raise ValueError('仅支持完整返回的同口径单指标数值列')
    if operation not in ('range','top_bottom','distribution'):raise ValueError('不支持的计算')
    cols=e['columns']; j=cols.index(column); dims=[i for i,c in enumerate(cols) if c not in e['numeric']]
    vals=[]
    for i,r in enumerate(e['rows']):
        try:
            if e['tool']=='drilldown' and e.get('units',{}).get('delta') in ('个百分点','分','BRL/笔','天') and min(number(r[cols.index('base_n')]),number(r[cols.index('current_n')]))<30:continue
            vals.append((' / '.join(str(r[k]) for k in dims) or f'行{i+1}',number(r[j])))
        except (ValueError,ArithmeticError,TypeError):continue
    if not vals:raise ValueError('无有效值')
    ordered=sorted(vals,key=lambda p:p[1]); unit=e.get('units',{}).get(column,'单位未确认'); n=len(vals)
    if operation=='top_bottom':
        detail='较高：'+'、'.join(f'{g} {fmt(v)} {unit}' for g,v in ordered[-3:][::-1])+'；较低：'+'、'.join(f'{g} {fmt(v)} {unit}' for g,v in ordered[:3])
    elif operation=='range':detail=f'最小 {fmt(ordered[0][1])} {unit}，最大 {fmt(ordered[-1][1])} {unit}，极差 {fmt(ordered[-1][1]-ordered[0][1])} {unit}'
    else:
        med=(ordered[(n-1)//2][1]+ordered[n//2][1])/2
        detail=f'分组值中位数 {fmt(med)} {unit}；分组等权均值 {fmt(sum((v for g,v in vals),Decimal(0))/n)} {unit}（不是订单级总体均值）'
    return f'{e["title"]} · {column}：返回集 {n} 个有效值；{detail}。仅描述返回集，不推断全量或因果。'

# Conservative terminology lint, not a semantic proof. Only explicit high-risk wording.
import re
RISK_PATTERNS=[(r'涨价品类|提价成功|增长完全靠价格|增长主要来自价格','客单价/件单价不等于同款商品涨价'),(r'需求收缩|需求流失|需求萎缩','交易规模下降不能直接识别需求变化'),(r'天然低复购|天然高复购','品类复购特征需要数据验证'),(r'则.{0,12}(?:成立|属供给|属结构问题|而非服务问题)','条件关联不足以识别机制'),(r'断货导致|下架导致|营销投入导致','现有数据缺少库存及营销投入等直接证据')]
def risk_flags(text):
    return [msg for pattern,msg in RISK_PATTERNS if re.search(pattern,text)]

def comparison_table(e,labels):
    if e.get('tool')!='compare_metrics':return []
    out=[]
    for r in e['rows']:
        try:
            m,u,a,b,d,p,*_=r
            out.append({'指标':labels.get(m,m),'单位':u,'基期':fmt(number(a)),'本期':fmt(number(b)),'变化':fmt(number(d))+(' 个百分点' if u=='%' else ' '+u),'相对变化':fmt(number(p))+'%' if p is not None else '—'})
        except (ValueError,ArithmeticError,TypeError):continue
    return out


def comparison_chart_series(facts):
    """Single-metric two-period charts from actual evidence samples only.

    No implicit aggregation, imputation or combining heterogeneous units.
    """
    result=[]
    for f in facts:
        if (f.get('kind')!='comparison' or not f.get('unit') or f.get('truncated')
                or f.get('dimensions') not in (['month'],['quarter'],['year'],['period'],['date'])):
            continue
        samples=f.get('samples',[])
        if len(samples)!=2:
            continue
        try:
            rows=sorted([(str(x['group'][0]),number(x['value'])) for x in samples if len(x['group'])==1 and x['group'][0] is not None])
            if len(rows)!=2 or rows[0][0]==rows[1][0] or not all(v.is_finite() for _,v in rows):
                continue
            result.append({'id':f['id'],'label':f['label'],'unit':f['unit'],
                           'evidence':f['evidence'],'rows':[[k,float(v)] for k,v in rows]})
        except (ValueError,TypeError,KeyError,IndexError,ArithmeticError):
            continue
    return result
