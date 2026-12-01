"""Bounded, provenance-carrying deterministic analysis over aggregate evidence.
This is not independent proof of source accuracy or natural-language claims.
No database/model calls, no imputation, no arbitrary arithmetic expressions.
"""
import hashlib,json,re
from decimal import Decimal,localcontext
from datetime import date
from .chatbi_sql_compiler import (RULES,CONTRACT_HASHES,COUNT_METRICS,STATES,
    canonical_periods,months,label,next_month,fingerprint)
from .chatbi_risk_execution import TRUSTED
from .chatbi_delivery_analysis import BINS

REVISION='fact-bank-1'
ADDITIVE={'total_orders','delivered_orders','sales_amount','payment_amount','items_sold'}
LIMIT='仅基于所列证据及历史数据；不同查询不保证同一事务快照。时间覆盖不证明数据完整性；描述性计算不识别因果。'

def dec(v):
    try:
        if v is None or isinstance(v,bool):raise ValueError()
        n=Decimal(str(v))
        if not n.is_finite():raise ValueError()
        return n
    except (ValueError,TypeError,ArithmeticError):raise ValueError('缺失或非有限数值，不得推导') from None

def wire(x):return str(x) if isinstance(x,Decimal) else x

def ident(kind,*args):
    return kind+'-'+hashlib.sha256(json.dumps(args,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:24]

def period_label(p):return '~'.join(p)

def duration(p):return len(list(months(*p)))

def fully_covered(p,k):
    s=k.get('data_quality',{}).get('snapshot',{})
    try:return date.fromisoformat(s['order_purchase_min'][:10])<date.fromisoformat(p[0]+'-01') and date.fromisoformat(s['order_purchase_max'][:10])>=date.fromisoformat(next_month(p[1]))
    except (KeyError,TypeError,ValueError):return False

def bucket(g,grain):
    if grain=='month' and re.fullmatch(r'20\d{2}-(0[1-9]|1[0-2])',g):return (g,g)
    if grain=='quarter' and re.fullmatch(r'20\d{2}Q[1-4]',g):
        y=g[:4];n=int(g[-1]);return (f'{y}-{3*n-2:02d}',f'{y}-{3*n:02d}')
    if grain=='year' and re.fullmatch(r'20\d{2}',g):return (g+'-01',g+'-12')
    raise ValueError('时间分组标签不合法')

def basic(e):
    if not isinstance(e,dict) or not isinstance(e.get('id'),str) or not e['id'] or e.get('status')!='success' or e.get('truncated') or e.get('sql_verification') not in TRUSTED:raise ValueError('仅接受完整、已通过现有业务验证的证据')
    if not isinstance(e.get('rows'),list) or not 0<len(e['rows'])<=100:raise ValueError('证据行数无效')
    ps=canonical_periods(e.get('periods'));state=e.get('customer_state')
    if state is not None and state not in STATES:raise ValueError('区域口径无效')
    return ps,state

class FactBank:
    def __init__(self,registry,knowledge):
        self.registry=registry;self.k=knowledge;self.raw={};self.derived={};self.excluded={}
        self.catalog={m['metric_id']:m for m in knowledge['metrics']['metrics']}
    def source(self,eid,mid):
        if not isinstance(eid,str) or eid not in self.registry:raise ValueError('证据不存在')
        e=self.registry[eid]
        if e.get('execution_path') in ('deterministic_evidence_alignment','benchmark_evidence_alignment'):
            basic(e);src=e.get('source_evidence_ids',{}).get(mid)
            if not isinstance(src,str) or src==eid or src not in self.registry:raise ValueError('对齐证据的源指标缺失')
            child=self.registry[src]
            if child.get('execution_path') not in ('deterministic_compiler','benchmark_llm_standard'):raise ValueError('对齐证据来源不合法')
            if any(e.get(key)!=child.get(key) for key in ('periods','grain','dimension','customer_state')):raise ValueError('对齐证据与来源范围不一致')
            return self.source(src,mid)
        ps,state=basic(e);dim=e.get('dimension');grain=e.get('grain')
        if e.get('execution_path') not in ('deterministic_compiler','benchmark_llm_standard') or e.get('metric')!=mid or mid not in RULES:raise ValueError('仅支持标准契约证据；灵活查询不可自动提升为可信事实')
        if e.get('execution_path')=='benchmark_llm_standard' and (state or dim):raise ValueError('LLM自定义范围尚未独立确认')
        contract=e.get('metric_contract');current=self.catalog.get(mid)
        if not isinstance(contract,dict) or not current or fingerprint(contract)!=CONTRACT_HASHES[mid] or fingerprint(current)!=CONTRACT_HASHES[mid]:raise ValueError('当前指标契约不匹配')
        if grain not in ('period','month','quarter','year') or dim not in (None,'state','category') or dim and (grain!='period' or len(ps)!=1) or dim=='category' and mid!='sales_amount':raise ValueError('证据分组契约不匹配')
        key=dim or (grain if grain!='period' else 'period' if len(ps)==2 else None)
        cols=([key] if key else [])+[mid]
        if e.get('columns')!=cols or e.get('numeric')!=[mid]:raise ValueError('标准证据字段不符')
        allowed=({label(m,grain) for a,b in ps for m in months(a,b)} if grain!='period' else {period_label(p) for p in ps} if key=='period' else None)
        data={};cells={};group_periods={}
        for row in e['rows']:
            if not isinstance(row,(list,tuple)) or len(row)!=len(cols):raise ValueError('无效证据行')
            g=str(row[0]) if key else 'ALL';n=dec(row[-1]);rule=RULES[mid]
            if g in data or allowed is not None and g not in allowed or dim=='state' and g not in STATES|{'unknown'} or dim=='category' and not re.fullmatch(r'[\w .:/+%()~\-]{1,64}',g):raise ValueError('分组重复或非法')
            if n<0 or mid in COUNT_METRICS and n!=n.to_integral_value() or rule.range_max is not None and n>rule.range_max or mid=='average_review_score' and n<1:raise ValueError('指标超出值域')
            p=tuple(g.split('~')) if key=='period' else bucket(g,grain) if grain!='period' else ps[0]
            full=fully_covered(p,self.k) and any(a<=p[0] and p[1]<=b for a,b in ps)
            fid=ident('F',eid,mid,g)
            cells[g]={'fact_id':fid,'kind':'value','metric':mid,'label':current['label_zh'],'unit':contract['unit'],'value':str(n),'group':g,'group_key':key,'period':list(p),'customer_state':state,'dimension':dim,'complete_time_coverage':full,'source_evidence_id':eid,'source_column':mid,'contract_hash':CONTRACT_HASHES[mid],'source_verification':e['sql_verification']}
            group_periods[g]=p;data[g]=n
        if key is None and len(data)!=1 or key=='period' and set(data)!=allowed:raise ValueError('整体期间结果不完整')
        self.raw.update({c['fact_id']:c for c in cells.values()})
        return {'eid':eid,'metric':mid,'unit':contract['unit'],'key':key,'periods':ps,'grain':grain,'dimension':dim,'state':state,'data':data,'cells':cells,'group_periods':group_periods,'expected':allowed}
    def ingest(self,eid):
        e=self.registry[eid]
        if e.get('execution_path')=='deterministic_delivery_analysis':
            try:self.delivery(eid)
            except (ValueError,TypeError,KeyError,ArithmeticError) as exc:self.excluded[eid]=str(exc)
            return
        mids=list(e.get('source_evidence_ids',{})) if e.get('source_evidence_ids') else [e.get('metric')]
        for mid in mids:
            try:self.source(eid,mid)
            except (ValueError,TypeError,KeyError,ArithmeticError) as exc:self.excluded[eid]=str(exc)
    def delivery(self,eid):
        e=self.registry.get(eid);ps,state=basic(e)
        if e.get('execution_path')!='deterministic_delivery_analysis' or e.get('sql_verification')!='compiled_contract_and_safety_checked' or e.get('dimension')!='group_name' or len(ps)!=1:raise ValueError('需要确定性配送分桶证据')
        grain=e.get('grain');offset=int(grain=='month');cols=(['month'] if offset else [])+['group_name','delivered_orders','review_count','negative_count','negative_review_rate']
        if grain not in ('month','period') or e.get('columns')!=cols or e.get('numeric')!=cols[offset+1:]:raise ValueError('配送证据形状不匹配')
        data={};cells={}
        for row in e['rows']:
            if len(row)!=len(cols):raise ValueError('配送证据行无效')
            g=str(row[0]) if offset else 'ALL';bin_=row[offset];p=(g,g) if offset else ps[0]
            if bin_ not in BINS or offset and g not in set(months(*ps[0])) or (g,bin_) in data:raise ValueError('配送分组非法或重复')
            orders,reviews,bad=map(dec,row[offset+1:offset+4]);rate=row[-1]
            if any(v<0 or v!=v.to_integral_value() for v in (orders,reviews,bad)) or orders<=0 or bad>reviews or (reviews==0 and rate is not None) or (reviews>0 and (rate is None or abs(dec(rate)-bad*100/reviews)>Decimal('0.005'))):raise ValueError('配送计数或条件差评率不一致')
            data[g,bin_]=(orders,reviews,bad);ids=[]
            for col,val,unit in [('eligible_delivered_orders',orders,'笔'),('valid_review_records',reviews,'条'),('negative_review_records',bad,'条'),('conditional_negative_review_rate',bad*100/reviews if reviews else None,'%')]:
                fid=ident('F',eid,col,g,bin_);ids.append(fid)
                cells[fid]={'fact_id':fid,'kind':'value','metric':col,'unit':unit,'value':str(val) if val is not None else None,'group':g,'delivery_bin':bin_,'period':list(p),'customer_state':state,'complete_time_coverage':fully_covered(p,self.k),'source_evidence_id':eid,'source_verification':e['sql_verification'],'source_columns':{'eligible_delivered_orders':['delivered_orders'],'valid_review_records':['review_count'],'negative_review_records':['negative_count'],'conditional_negative_review_rate':['review_count','negative_count']}[col],'population':'有效已送达订单的有效评价子总体；非全状态差评率'}
        self.raw.update(cells);return {'data':data,'cells':cells,'state':state,'periods':ps,'grain':grain,'eid':eid}
    def analyze(self,operation,evidence_id,metric,*,base_evidence_id=None,base_group=None,current_group=None,top_k=None,order=None):
        if not isinstance(operation,str) or not isinstance(metric,str) or any(v is not None and not isinstance(v,str) for v in (evidence_id,base_evidence_id,base_group,current_group,order)):
            raise ValueError('分析参数类型非法')
        if operation=='delivery_decomposition':
            if metric!='conditional_negative_review_rate' or not isinstance(base_group,str) or not isinstance(current_group,str) or top_k is not None or order is not None:raise ValueError('配送结构分解需条件差评率及两个明确期间标签')
            return self.decompose_delivery(evidence_id,base_evidence_id or evidence_id,base_group,current_group)
        x=self.source(evidence_id,metric);d=x['data'];unit=x['unit'];rows=[];sources=[x];note=LIMIT
        if operation=='compare':
            if top_k is not None or order is not None:raise ValueError('比较不接受排名参数')
            y=self.source(base_evidence_id or evidence_id,metric);sources.append(y)
            if x['dimension'] or y['dimension'] or x['state']!=y['state'] or x['grain']!=y['grain']:raise ValueError('比较需要同区域、同粒度的时间证据')
            a=base_group if base_group is not None else 'ALL';b=current_group if current_group is not None else 'ALL'
            if a not in y['data'] or b not in d:raise ValueError('指定时间分组不存在')
            bp,cp=y['group_periods'][a],x['group_periods'][b]
            if bp[1]>=cp[0] or duration(bp)!=duration(cp) or not y['cells'][a]['complete_time_coverage'] or not x['cells'][b]['complete_time_coverage']:raise ValueError('期间须先后不重叠、等月数且覆盖完整')
            old=y['data'][a];new=d[b];delta=new-old
            rows=[{'base_period':period_label(bp),'current_period':period_label(cp),'base':str(old),'current':str(new),'delta':str(delta),'delta_unit':'百分点' if unit=='%' else unit,'relative_pct':str(delta*100/old) if old else None,'direction':'increase' if delta>0 else 'decrease' if delta<0 else 'unchanged'}]
            refs=[y['cells'][a]['fact_id'],x['cells'][b]['fact_id']];note+=' 基期为0时相对变化未定义。等月数不等于等天数。'
        elif operation in ('rank','share','describe','extrema'):
            if base_evidence_id is not None or base_group is not None or current_group is not None:raise ValueError('单表算子不接受跨期参数')
            if operation!='rank' and (top_k is not None or order is not None):raise ValueError('非排名算子不接受排名参数')
            if x['expected'] is not None and set(d)!=x['expected']:raise ValueError('请求的时间分组缺失，不自动补齐')
            if not all(c['complete_time_coverage'] for c in x['cells'].values()):raise ValueError('存在不完整时间分组，不能确认可比排名或分布')
            if len(d)<2:raise ValueError('需要至少两个可比分组')
            if operation in ('rank','describe','extrema') and x['key']=='period' and len({duration(p) for p in x['group_periods'].values()})!=1:raise ValueError('期间长度不一致，不能比较排名或分布')
            refs=[c['fact_id'] for c in x['cells'].values()];note+=' 范围仅为已返回分组。'
            if operation=='rank':
                if type(top_k) is not int or not 1<=top_k<=100 or order not in ('asc','desc'):raise ValueError('指定排名方向与1至100名')
                for g,n in sorted(d.items(),key=lambda z:((-z[1] if order=='desc' else z[1]),z[0])):
                    rank=1+sum((v>n if order=='desc' else v<n) for v in d.values())
                    if rank<=top_k:rows.append({'group':g,'value':str(n),'rank':rank,'ties':sum(v==n for v in d.values())})
                note+=' 排名方向：'+('降序' if order=='desc' else '升序')+'；请求Top-'+str(top_k)+'；同值并列竞赛排名，边界并列全部保留。'
            elif operation=='extrema':
                low,high=min(d.values()),max(d.values());delta=high-low
                rows=[{'min_groups':sorted(g for g,v in d.items() if v==low),'max_groups':sorted(g for g,v in d.items() if v==high),'min':str(low),'max':str(high),'range':str(delta),'relative_pct':str(delta*100/low) if low else None}]
                note+=' 极值保留全部并列分组；相对差异以最小值为分母，最小值为零时未定义；百分比指标极差为百分点。'
            elif operation=='share':
                if metric not in ADDITIVE or x['key'] not in ('state','category','month','quarter','year','period'):raise ValueError('非可加指标或无互斥分组，禁止求占比')
                total=sum(d.values(),Decimal(0))
                if not total:raise ValueError('合计为零，占比未定义')
                rows=[{'group':g,'value':str(v),'observed_total':str(total),'share_pct':str(v*100/total)} for g,v in sorted(d.items())];note+=' 分母为返回分组之和，不声称是全站总量。'
            else:
                vs=sorted(d.values());n=len(vs)
                rows=[{'group_count':n,'min':str(vs[0]),'max':str(vs[-1]),'range':str(vs[-1]-vs[0]),'median':str((vs[(n-1)//2]+vs[n//2])/2),'unweighted_group_mean':str(sum(vs,Decimal(0))/n)}];note+=' 分组等权均值不是总体加权均值。'
        elif operation=='contribution':
            if not base_evidence_id or base_group is not None or current_group is not None or top_k is not None or order is not None:raise ValueError('贡献分析需要两份分组证据')
            y=self.source(base_evidence_id,metric);sources.append(y)
            if metric not in ADDITIVE or x['dimension'] not in ('state','category') or x['dimension']!=y['dimension'] or x['state']!=y['state'] or set(d)!=set(y['data']):raise ValueError('贡献分析需要可加指标、相同区域口径和完全相同分组，不自动填零')
            bp,cp=y['periods'][0],x['periods'][0]
            if bp[1]>=cp[0] or duration(bp)!=duration(cp) or not all(c['complete_time_coverage'] for s in sources for c in s['cells'].values()):raise ValueError('需完整且等长的不重叠期间')
            total=sum((d[g]-y['data'][g] for g in d),Decimal(0))
            rows=[{'group':g,'base_period':period_label(bp),'current_period':period_label(cp),'base':str(y['data'][g]),'current':str(d[g]),'delta':str(d[g]-y['data'][g]),'total_delta':str(total),'contribution_pct':str((d[g]-y['data'][g])*100/total) if total else None} for g in sorted(d)]
            refs=[c['fact_id'] for s in sources for c in s['cells'].values()];note+=' 贡献为分组净变化/返回集净变化；可能为负或超过100%，总净变化为0时未定义，不代表因果贡献。'
        else:raise ValueError('不支持的分析算子')
        return self.save(operation,metric,unit,rows,refs,[s['eid'] for s in sources],note)
    def decompose_delivery(self,eid,base_id,a,b):
        x=self.delivery(eid);y=self.delivery(base_id)
        if x['state']!=y['state'] or x['grain']!=y['grain']:raise ValueError('分解需要相同区域与粒度')
        bp=(a,a) if y['grain']=='month' else y['periods'][0];cp=(b,b) if x['grain']=='month' else x['periods'][0]
        if bp[1]>=cp[0] or duration(bp)!=duration(cp) or not fully_covered(bp,self.k) or not fully_covered(cp,self.k):raise ValueError('分解需要先后等长完整期间')
        if any((a,g) not in y['data'] or (b,g) not in x['data'] for g in BINS):raise ValueError('分桶不完整，不填零')
        r0=sum(y['data'][a,g][1] for g in BINS);r1=sum(x['data'][b,g][1] for g in BINS)
        if not r0 or not r1 or any(y['data'][a,g][1]<=0 or x['data'][b,g][1]<=0 for g in BINS):raise ValueError('某期或分桶无有效评价，不能分解')
        with localcontext() as ctx:
            ctx.prec=40;rows=[];within=Decimal(0);structure=Decimal(0)
            for g in BINS:
                _,n0,b0=y['data'][a,g];_,n1,b1=x['data'][b,g];w0=n0/r0;w1=n1/r1;p0=b0*100/n0;p1=b1*100/n1
                wi=(w0+w1)*(p1-p0)/2;st=(p0+p1)*(w1-w0)/2;within+=wi;structure+=st
                rows.append({'group':g,'base_review_weight_pct':str(w0*100),'current_review_weight_pct':str(w1*100),'base_rate_pct':str(p0),'current_rate_pct':str(p1),'within_pp':str(wi),'structure_pp':str(st)})
            v0=sum(y['data'][a,g][2] for g in BINS)*100/r0;v1=sum(x['data'][b,g][2] for g in BINS)*100/r1
            if abs(v1-v0-within-structure)>Decimal('1e-30'):raise ValueError('分解恒等式校验失败')
            rows.append({'group':'TOTAL','base_period':period_label(bp),'current_period':period_label(cp),'base_rate_pct':str(v0),'current_rate_pct':str(v1),'delta_pp':str(v1-v0),'within_pp':str(within),'structure_pp':str(structure)})
        refs=[i for s,g in ((y,a),(x,b)) for i,c in s['cells'].items() if c['group']==g]
        return self.save('delivery_decomposition','conditional_negative_review_rate','百分点',rows,refs,[base_id,eid],LIMIT+' 以有效评价记录数为权重，采用对称中点分解；条件差评率非全状态标准差评率，结构与组内效应不是因果效应。')
    def save(self,op,mid,unit,rows,refs,eids,note):
        fid=ident('D',op,mid,rows,refs)
        result={'fact_id':fid,'kind':op,'metric':mid,'unit':unit,'rows':rows,'source_fact_ids':list(dict.fromkeys(refs)),'source_evidence_ids':list(dict.fromkeys(eids)),'source_scopes':[{**{'evidence_id':i},**{k:self.registry[i].get(k) for k in ('periods','grain','dimension','customer_state')}} for i in dict.fromkeys(eids)],'verification':'deterministic_derivation_from_checked_evidence','note':note}
        self.derived[fid]=result;return result
    def export(self):return {'revision':REVISION,'raw_facts':list(self.raw.values()),'derived_facts':list(self.derived.values()),'excluded_evidence':self.excluded,'prose_verified':False}
