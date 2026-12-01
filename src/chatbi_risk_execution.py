"""Bounded execution policy. Risk is a tool/evidence property, not user-intent parsing.
Reference agreement is snapshot result agreement, never proof of SQL equivalence.
"""
from dataclasses import dataclass, field
from decimal import Decimal

REVISION='risk-execution-1'
TRUSTED={'compiled_contract_and_safety_checked','bounded_business_contract_checked','reference_result_matched','aligned_compiler_evidence'}

class BudgetError(ValueError): pass

@dataclass
class Budget:
    max_model: int=15
    max_sql: int=8
    max_reference: int=2
    model: int=0
    sql: int=0
    reference: int=0
    denied: list=field(default_factory=list)
    def take(self,kind):
        # Reference consumes both a reference and SQL reservation atomically.
        if kind not in ('model','sql','reference'): raise ValueError('unknown budget type')
        if (kind=='model' and self.model>=self.max_model) or (kind in ('sql','reference') and self.sql>=self.max_sql) or (kind=='reference' and self.reference>=self.max_reference):
            self.denied.append(kind);raise BudgetError('本轮'+kind+'预算不足')
        if kind=='model':self.model+=1
        else:
            self.sql+=1
            if kind=='reference':self.reference+=1
    def wire(self):
        return {'revision':REVISION,'reserved':{'model':self.model,'sql':self.sql,'reference':self.reference},'limits':{'model':self.max_model,'sql':self.max_sql,'reference':self.max_reference},'denied':list(self.denied)}


def policy(verdict, spec=None):
    """Only explicit, standard, unfiltered single-metric contract qualifies for reference."""
    if verdict=='fail':return {'risk':'high','action':'reject_or_repair','reason':'明确语义错误'}
    if verdict=='pass':return {'risk':'medium','action':'execute','reason':'有限AST契约通过'}
    from .chatbi_sql_compiler import RULES
    if (spec is not None and spec.state=='ready' and len(spec.metrics)==1 and spec.metrics[0] in RULES
        and not spec.filters and spec.time_scope.get('state')=='confirmed'
        and spec.time_scope.get('time_field')=='orders.order_purchase_timestamp'
        and spec.grain in ('period','month','quarter','year')
        and tuple(spec.dimensions)==(() if spec.grain=='period' else (spec.grain,))
        and (spec.grain!='period' or len(spec.time_scope.get('periods',[]))==1)):
        return {'risk':'high','action':'reference_check','reason':'Unknown且存在同口径标准参考路径'}
    return {'risk':'high','action':'provisional','reason':'无完整同口径独立参考路径，不证明业务正确'}


def compare_results(candidate,reference,spec):
    """Compare complete keyed aggregates; counts exact, other values <= 0.005
    absolute units (not relative). No missing/duplicate keys, extra columns, nulls.
    """
    mid=spec.metrics[0];grain=spec.grain
    from .chatbi_sql_compiler import COUNT_METRICS
    tol=Decimal('0') if mid in COUNT_METRICS else Decimal('0.005')
    def keyed(r):
        cols=r['columns'];rows=r['rows']
        if r.get('truncated') or not rows or len(cols)!=len(set(cols)) or mid not in cols:raise ValueError('不完整结果')
        if grain=='period':
            if len(rows)!=1 or len(cols)>2 or set(cols)-{mid,'period','month','quarter','year'}:raise ValueError('期间结果形状不同')
            key=None
        else:
            if set(cols)!={grain,mid}:raise ValueError('维度不同')
            key=cols.index(grain)
        out={}
        for row in rows:
            if len(row)!=len(cols) or isinstance(row[cols.index(mid)],bool):raise ValueError('无效行')
            val=Decimal(str(row[cols.index(mid)]));k='ALL' if key is None else str(row[key]).upper().replace('-Q','Q')
            if not val.is_finite() or k in out:raise ValueError('重复或无效值')
            out[k]=val
        return out
    try:
        from .chatbi_query_spec import validate_standard_result
        for r in (candidate,reference):validate_standard_result(spec,r['columns'],r['rows'],r.get('truncated',False),(mid,))
        a,b=keyed(candidate),keyed(reference)
        if a.keys()!=b.keys():return {'status':'mismatch','reason':'分组键不一致','tolerance':str(tol)}
        delta=max(abs(a[k]-b[k]) for k in a)
        return {'status':'matched' if delta<=tol else 'mismatch','max_abs_error':str(delta),'tolerance':str(tol),'groups':len(a),'reason':'同一数据库快照的独立编译路径数值比较；不是通用SQL等价证明'}
    except (ValueError,KeyError,TypeError,ArithmeticError) as e:return {'status':'mismatch','reason':'结果形状或数值无法匹配','tolerance':str(tol)}


def reference_check(candidate,spec,knowledge,password,budget,events,reference_execute=None):
    from .chatbi_sql_compiler import compile_plans,execute_plan
    from .chatbi_service_v3 import measured
    if policy('unknown',spec)['action']!='reference_check':return {'status':'unavailable','reason':'无同口径参考路径'}
    with measured(events,'risk_reference') as event:
        try:
            plans=compile_plans(spec.metrics[0],spec.time_scope['periods'],spec.grain,knowledge)
            if len(plans)!=1:return {'status':'unavailable','reason':'参考路径需要多个期间，暂不支持'}
            budget.take('reference')
            r=(reference_execute or execute_plan)(plans[0],knowledge,password,spec)
            events.extend({**e,'purpose':'reference'} for e in r.get('events',[]))
            if r.get('status')!='success':result={'status':'unavailable','reason':'参考查询未完成','reference_error_stage':r.get('error_stage')}
            else:result=compare_results(candidate,r,spec)
        except (ValueError,KeyError,TypeError) as e:result={'status':'unavailable','reason':str(e)[:160]}
        except Exception as e:result={'status':'unavailable','reason':type(e).__name__}
        event['result']=result
        return result
