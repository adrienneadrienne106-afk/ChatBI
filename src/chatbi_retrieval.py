"""Local lexical retrieval over the existing metric and SQL catalogs (no embeddings)."""
import copy
import re

ALIASES = {
 'total_orders': ['订单量','订单数','订单数量','多少笔订单','多少订单','下单量'],
 'delivered_orders':['已送达订单','送达订单数','已完成订单','成交订单'],
 'sales_amount':['商品销售额','销售额','商品金额','销售金额','GMV','成交金额'],
 'payment_amount':['支付金额','支付总额','付款金额','实付','支付额'],
 'average_order_value':['客单价','订单均价','每单金额','每单消费'],
 'average_item_price':['件单价','商品均价','平均商品价格','每件金额'],
 'ordering_users':['下单用户','下单人数','下单消费者'],
 'purchasing_users':['购买用户','购买人数','购买消费者','成交用户','买家数','客户数','用户数','消费者数'],
 'repeat_users':['复购用户','复购人数','重复购买用户'],
 'repeat_rate':['复购率','重复购买比例','再次购买比例'],
 'spend_per_user':['人均消费','人均购买金额','每位买家消费'],
 'items_sold':['商品销量','销量','售出件数','销售件数'],
 'sold_products':['成交商品数','成交商品种类','售出商品种类','成交SKU'],
 'category_sales_share':['品类销售额占比','品类销售占比','品类贡献','品类占比'],
 'active_sellers':['活跃商家','成交商家数','卖家数'],
 'seller_sales':['商家销售额','卖家销售额','商家销售排名'],
 'seller_orders':['商家订单量','商家订单数','卖家订单量'],
 'delivery_rate':['订单送达率','送达率','履约完成率'],
 'cancellation_rate':['取消率','订单取消比例'],
 'unavailable_rate':['无法履约率','不可用率'],
 'average_fulfillment_days':['平均履约时长','履约时长','配送时长','送达耗时','平均配送时间','下单至送达'],
 'late_delivery_rate':['配送超时率','超时率','延迟送达率','晚到比例','配送延迟'],
 'average_review_score':['评价平均分','平均评分','平均评价','评分','满意度'],
 'negative_review_rate':['差评率','差评比例','低分率'],
 'review_coverage':['评价覆盖率','有评价的比例','评价率'],
}
DEPS={
 'average_order_value':('sales_amount','delivered_orders','total_orders'),
 'spend_per_user':('sales_amount','purchasing_users'),
 'repeat_rate':('repeat_users','purchasing_users'),
 'repeat_users':('purchasing_users',), 'average_item_price':('sales_amount','items_sold'),
 'category_sales_share':('sales_amount',), 'seller_sales':('sales_amount',),
 'seller_orders':('delivered_orders','total_orders'), 'purchasing_users':('ordering_users',),
 'ordering_users':('purchasing_users',), 'delivered_orders':('total_orders',),
 'delivery_rate':('delivered_orders','total_orders'), 'cancellation_rate':('total_orders',),
 'unavailable_rate':('total_orders',), 'late_delivery_rate':('average_fulfillment_days',),
 'negative_review_rate':('average_review_score',), 'review_coverage':('total_orders',),
}
FOLLOW = re.compile(r'^(那[么就]?|再|接着|继续|改成|换成|只看|仅看|同比|环比|其中|它|这些|上述|刚才|上面|同样|分别|如果|这次|前\d+|前[一二三四五六七八九十]+)|[呢]$')
REF = re.compile(r'(那个|这个|该|上述|刚才的|上一个|前一个|它的|它们的|这些|那些)(州|地区|商品|品类|商家|订单|用户|指标|数据|结果|销售额)')
# A reference inside an output-format instruction is not an unresolved business entity.
OUTPUT_REFERENCE = re.compile(r'(?:仅|只)(?:需|需要)?(?:返回|输出|展示|显示|给出)(?:该|这个|上述)(?:指标|数据|结果)(?:的)?(?:数值|值|数字|结果)?')

def named_metrics(question, metrics):
    """Find explicitly named metrics without counting aliases inside longer names."""
    terms = {}
    for metric in metrics:
        mid = metric['metric_id']
        for term in [mid, metric.get('label_zh'), *metric.get('aliases', []), *ALIASES.get(mid, [])]:
            if term:
                terms.setdefault(term.lower(), mid)
    if not terms:
        return []
    pattern = '|'.join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    found=[]
    for match in re.finditer(pattern, question.lower()):
        term=match.group()
        qualifier = re.match(r'(?:的|中|内|子集)',question[match.end():]) or re.search(r'仅限|只看|仅统计',question[max(0,match.start()-4):match.start()])
        if qualifier and term.endswith(('订单','用户','商家','消费者')):
            continue
        found.append(terms[term])
    return list(dict.fromkeys(found))


def has_business_reference(question):
    return bool(REF.search(OUTPUT_REFERENCE.sub('', question)))

# Review-count requests may be ad-hoc metrics outside the catalog. Do not
# narrow them to total_orders merely because they mention order counts.
REVIEW_COUNT = re.compile(r'(?:评价|评论|评分|review).{0,18}(?:记录数|条数|数量|ID数|id数|订单数|订单量|多少条|多少笔)|(?:多少条|多少个|多少笔).{0,8}(?:评价|评论|评分)', re.I)

BROAD = re.compile(r'^(?:请|麻烦)?(?:帮我|给我)?(?:统计|分析|看看|查看|查询|汇总|了解)(?:一下)?(?:平台|整体|历史|全站)?(?:的)?(?:销售情况|经营情况|业务情况|数据情况|销售数据|经营数据|数据|销售)[。？！?！. ]*$')


def context_for(question, history):
    """Only use prior query/clarification for explicit continuations. No DB rows sent."""
    if not history or history[-1].get('status') not in ('success','clarify'): return []
    last=history[-1]
    if last.get('status')=='clarify' or FOLLOW.search(question.strip('。？? ')) or has_business_reference(question):
        return [{'question':h['question'][:800], 'status':h['status'], 'interpretation':h.get('interpretation','')[:1000], 'sql':h.get('sql','')[:2500], 'returned_row_count':len(h.get('rows',[]))} for h in history[-3:] if h.get('status') in ('success','clarify')]
    return []


def clarification(question, context):
    q=question.strip()
    if has_business_reference(q) and not context:
        return '请明确所指的州、商品、商家或其他对象名称；当前没有可用于确定指代的上下文。'
    if BROAD.fullmatch(q) and not context:
        return '您想分析哪些指标（销售额、订单量、客单价等）、时间范围或业务维度？也可以明确要求整体经营概览。'
    return None


def select_knowledge(full, question, context=(), mode='retrieval', *, focus=()):
    """Keep technical schema and safety-critical rules intact; retrieve metric definitions + up to 3 examples."""
    if mode=='exact':
        from .chatbi_hybrid import expand
        metrics=full['metrics']['metrics'];allowed={m['metric_id'] for m in metrics}
        if not focus or not set(focus)<=allowed:raise ValueError('exact retrieval requires valid metric IDs')
        seeds=list(dict.fromkeys(focus));ids=expand(seeds,DEPS,allowed)
        out={k:copy.deepcopy(full[k]) for k in ('schema','tables','fields','relationships','data_quality','metrics')}
        out['metrics']['metrics']=[m for m in out['metrics']['metrics'] if m['metric_id'] in ids]
        for m in out['metrics']['metrics']:m.pop('sql',None);m.pop('example_question',None)
        examples=[]
        for mid in seeds:
            matches=[e for e in full['sql_examples']['examples'] if e['metric_id']==mid]
            if matches:examples.append(copy.deepcopy(matches[0]))
        examples=examples[:3]
        if examples:out['sql_examples']={'examples':examples,'note':'参考示例，按实际条件改写。'}
        return out,{'mode':'exact','effective_mode':'exact','fallback':False,'matched_metrics':seeds,'injected_metrics':ids,'dependency_metrics':[m for m in ids if m not in seeds],'example_count':len(examples)}
    if mode=='hybrid':
        from .chatbi_hybrid import choose
        all_metrics=full['metrics']['metrics']
        # Current question wins; context supplied by callers is already scoped.
        q=question+' '+ ' '.join(x.get('question','')+' '+x.get('interpretation','') for x in context)
        pins=named_metrics(question,all_metrics) or named_metrics(q,all_metrics)
        broad=bool(re.search(r'全部指标|所有指标|经营概览|综合分析|经营概况',question)) or bool(REVIEW_COUNT.search(q))
        ids,trace=choose(all_metrics,ALIASES,DEPS,q,pins,broad)
        out={k:copy.deepcopy(full[k]) for k in ('schema','tables','fields','relationships','data_quality','metrics')}
        out['metrics']['metrics']=[m for m in out['metrics']['metrics'] if m['metric_id'] in ids]
        for m in out['metrics']['metrics']:
            m.pop('sql',None); m.pop('example_question',None)
        examples=[]
        if not trace['fallback']:
            priority=trace['matched_metrics']+trace['seed_metrics']
            for mid in dict.fromkeys(priority):
                candidates=[e for e in full['sql_examples']['examples'] if e['metric_id']==mid]
                candidates.sort(key=lambda e:int('月' in question and '月' in e['question']),reverse=True)
                if candidates: examples.append(copy.deepcopy(candidates[0]))
                if len(examples)>=3: break
        if examples: out['sql_examples']={'examples':examples,'note':'参考示例，不是用户问题的标准答案；必须按实际条件改写。'}
        trace['example_count']=len(examples)
        return out,trace
    if mode not in ('full','retrieval'): raise ValueError('unknown mode')
    out={k:copy.deepcopy(full[k]) for k in ('schema','tables','fields','relationships','data_quality','metrics')}
    all_metrics=out['metrics']['metrics']; q=question.lower()+' '+ ' '.join(x['question'].lower()+' '+x.get('interpretation','').lower() for x in context)
    scored={}
    for m in all_metrics:
        mid=m['metric_id']; terms=set(ALIASES.get(mid,[])+m.get('aliases',[])+[m['label_zh'],mid])
        hits=[len(t) for t in terms if t and t.lower() in q]
        if hits: scored[mid]=max(hits)
    chosen=set(scored)
    for mid in list(chosen): chosen.update(DEPS.get(mid,()))
    # Always fall back to complete definitions for unrecognized / broad requests.
    fallback=not chosen or len(chosen)>12 or bool(re.search(r'全部指标|所有指标|经营概览|综合分析|经营概况',question)) or bool(REVIEW_COUNT.search(q))
    if mode=='retrieval' and not fallback:
        out['metrics']['metrics']=[m for m in all_metrics if m['metric_id'] in chosen]
    for m in out['metrics']['metrics']:
        m.pop('sql',None); m.pop('example_question',None)
    examples=[]
    if mode=='retrieval' and not fallback:
        candidates=[e for e in full['sql_examples']['examples'] if e['metric_id'] in scored]
        candidates.sort(key=lambda e:(scored[e['metric_id']], int('月' in question and '月' in e['question'])),reverse=True)
        examples=copy.deepcopy(candidates[:3])
        if examples: out['sql_examples']={'examples':examples,'note':'参考示例，不是用户问题的标准答案；必须按实际条件改写。'}
    trace={'mode':mode,'fallback':bool(fallback and mode=='retrieval'),'matched_metrics':sorted(scored),'injected_metrics':[m['metric_id'] for m in out['metrics']['metrics']], 'example_count':len(examples)}
    return out,trace
