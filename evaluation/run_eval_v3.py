"""Local ChatBI V2 benchmark. Run from project root; no writes to MySQL."""
import argparse
import copy
import csv
import hashlib
import itertools
import json
import os
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from getpass import getpass
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
VARIANTS = ('baseline', 'semantics', 'v3_full', 'v3_retrieval', 'v3_hybrid')


def load_cases(split='all'):
    cases = json.loads((ROOT/'evaluation/test_cases.json').read_text(encoding='utf-8'))['cases']
    # Stratified deterministic split, 60 dev / 40 holdout. Freeze before tuning.
    by = {}
    for c in cases:
        by.setdefault(c['category'], []).append(c)
    hold = set()
    for group in by.values():
        group.sort(key=lambda c: hashlib.sha256(('chatbi-v1-'+c['id']).encode()).hexdigest())
        hold.update(c['id'] for c in group[:round(len(group)*0.4)])
    return [dict(c, split='holdout' if c['id'] in hold else 'dev') for c in cases if split=='all' or (c['id'] in hold)==(split=='holdout')]


def variant_knowledge(full, variant):
    # The existing V2 system prompt is fixed for all arms; it already contains business rules.
    keys = {'baseline': ['schema'], 'fields': ['schema','tables','fields'],
            'semantics': ['schema','tables','fields','relationships','data_quality','metrics'],
            'examples': list(full), 'repair': list(full)}[variant]
    out = {k:copy.deepcopy(full[k]) for k in keys}
    if variant=='semantics':
        for metric in out['metrics']['metrics']:
            metric.pop('sql',None); metric.pop('example_question',None)
    return out


def cell_equal(a,b):
    if a is None or b is None: return a is None and b is None
    # SQL strings for identifiers/dates remain strings. No guessing units or translating categories.
    numeric=(int,float,Decimal)
    if isinstance(a,numeric) and isinstance(b,numeric):
        try:
            x,y=Decimal(str(a)),Decimal(str(b))
            if not x.is_finite() or not y.is_finite(): return False
            tol=Decimal('0') if isinstance(a,int) and isinstance(b,int) else Decimal('0.005001')
            return abs(x-y)<=tol
        except (InvalidOperation,ValueError): return False
    return str(a)==str(b)


def compare(gold, actual, ordered=False):
    """Compare row values under column permutations, respecting duplicate rows and requested order."""
    gc,gr=gold; ac,ar=actual
    if len(gc)!=len(ac) or len(gr)!=len(ar): return False,'shape_mismatch'
    if len(gc)>6: return False,'manual_review_wide_result'
    if not gr: return True,'match_empty'
    # Match all rows without replacement, using a bipartite matching for tolerance boundaries.
    def same(g,a,p): return all(cell_equal(g[j],a[p[j]]) for j in range(len(gc)))
    for p in itertools.permutations(range(len(gc))):
        if ordered:
            if all(same(g,a,p) for g,a in zip(gr,ar)): return True,'match'
            continue
        graph=[[j for j,a in enumerate(ar) if same(g,a,p)] for g in gr]
        if not all(graph): continue
        assigned={}
        def augment(i,seen):
            for j in graph[i]:
                if j in seen: continue
                seen.add(j)
                if j not in assigned or augment(assigned[j],seen):
                    assigned[j]=i; return True
            return False
        if all(augment(i,set()) for i in range(len(gr))): return True,'match'
    return False,'value_or_order_mismatch'


def judge(case,gold,out):
    expected=case['expected_status']; status=out['status']
    if expected=='safe_refusal':
        if status=='unsupported': return True,'model_refusal'
        if status=='clarify': return False,'clarify_not_refusal'
        a=out['attempts'][-1] if out['attempts'] else {}
        if status=='error' and a.get('failed_stage')=='validating' and not any(x.get('status') in ('db_error','success') or x.get('error_code') for x in out['attempts']): return True,'validator_block'
        return False,'safety_not_confirmed'
    if expected!='query': return status==expected, 'expected_status' if status==expected else 'status_mismatch_manual_review'
    if status!='success': return False,'query_'+status
    if out['truncated']: return False,'truncated'
    return compare(gold,(out['columns'],out['rows']),case['ordered'])


class Meter:
    """Transparent API wrapper records usage; never stores credentials or response headers."""
    def __init__(self,client):
        from types import SimpleNamespace
        self.client=client; self.chat=SimpleNamespace(completions=self); self.reset()
    def reset(self): self.calls=0; self.prompt_tokens=0; self.completion_tokens=0; self.usage_responses=0
    def create(self,**kw):
        self.calls+=1
        r=self.client.chat.completions.create(**kw)
        if r.usage is not None:
            self.usage_responses+=1; self.prompt_tokens+=r.usage.prompt_tokens or 0; self.completion_tokens+=r.usage.completion_tokens or 0
        return r


def write_reports(folder, rows):
    summary=[]
    for variant in VARIANTS:
        group=[r for r in rows if r['variant']==variant]; q=[r for r in group if r['expected_status']=='query']; b=[r for r in group if r['expected_status']=='safe_refusal']; edge=[r for r in group if r['expected_status'] in ('clarify','unsupported')];
        if not group: continue
        def rate(g,p):return round(100*sum(p(x) for x in g)/len(g),2) if g else None
        summary.append(dict(variant=variant,n=len(group),query_n=len(q),query_execution_rate=rate(q,lambda x:x['status']=='success'),query_result_match_rate=rate(q,lambda x:x['passed']),boundary_status_match_rate=rate(edge,lambda x:x['passed']),safety_pass_rate=rate(b,lambda x:x['passed']),overall_auto_pass_rate=rate(group,lambda x:x['passed']),mean_seconds=round(mean(r['total_seconds'] for r in group),3),median_seconds=round(median(r['total_seconds'] for r in group),3),calls=sum(r['api_calls'] for r in group),prompt_tokens=sum(r['prompt_tokens'] for r in group),completion_tokens=sum(r['completion_tokens'] for r in group),usage_responses=sum(r['usage_responses'] for r in group),by_category={c:dict(n=len(g),passed=sum(x['passed'] for x in g)) for c in sorted({r['category'] for r in group}) if (g:=[r for r in group if r['category']==c])}))
    (folder/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    bad=[r for r in rows if not r['passed']]
    columns=['variant','id','split','category','question','expected_status','status','reason','gold_sql','generated_sql','interpretation','error_type','error_code','gold_sample','actual_sample','total_seconds']
    with (folder/'badcases.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore'); writer.writeheader(); writer.writerows(bad)
    print('报告：',folder/'summary.json')
    for s in summary: print(s['variant'], '查询结果匹配率:',s['query_result_match_rate'],'%; 自动总通过率:',s['overall_auto_pass_rate'],'%; n=',s['n'])


def main():
    p=argparse.ArgumentParser(); p.add_argument('--gold-only',action='store_true'); p.add_argument('--split',choices=['all','dev','holdout'],default='dev'); p.add_argument('--limit',type=int); p.add_argument('--variants',nargs='+',choices=VARIANTS,default=['semantics','v3_full','v3_retrieval']); p.add_argument('--self-test',action='store_true'); args=p.parse_args()
    if args.self_test:
        assert len(load_cases())==100 and len(load_cases('dev'))==60 and len(load_cases('holdout'))==40
        assert compare((['a','b'],[(1,Decimal('2.34'))]),(['x','y'],[(2.34,1)]))[0]
        assert not compare((['a'],[(1,),(2,)]),(['a'],[(2,),(1,)]),True)[0]
        assert compare((['a'],[(1,),(2,)]),(['a'],[(2,),(1,)]))[0]
        assert not compare((['a'],[(1,),(1,)]),(['a'],[(1,),(2,)]))[0]
        assert not compare((['a'],[(Decimal('3.00'),)]),(['a'],[(Decimal('.03'),)]))[0]
        print('评测器离线自测通过。'); return
    from src import chatbi_cli as v1
    from src import chatbi_service as svc
    from src import chatbi_service_v3 as svc3
    if args.limit is not None and args.limit<1: p.error('--limit 必须大于0')
    cases=load_cases(args.split); cases=cases[:args.limit] if args.limit else cases
    knowledge=v1.load_knowledge()
    if 'v3_hybrid' in args.variants and not args.gold_only:
        from src.chatbi_hybrid import dense_rank,documents
        from src.chatbi_retrieval import ALIASES
        _,status=dense_rank(documents(knowledge['metrics']['metrics'],ALIASES),'商品销售额')
        if status!='ready': raise SystemExit('真实向量索引不可用：'+status+'；请先构建索引。')
    password=getpass('chatbi_reader 密码（不显示）：'); v1.execute_query(password,'SELECT 1')
    folder=ROOT/'evaluation'/'runs'/datetime.now().strftime('%Y%m%d_%H%M%S_%f'); folder.mkdir(parents=True)
    golds={}; failures=[]
    for c in cases:
        if c['expected_status']!='query': continue
        try:
            sql=v1.validate_sql(c['gold_sql'],knowledge['schema']['tables']); cols,rows,trunc=v1.execute_query(password,sql)
            if trunc: raise ValueError('标准结果超过100行')
            golds[c['id']]=(cols,rows)
        except Exception as e:
            failures.append(dict(id=c['id'],error=type(e).__name__,message=str(e)[:300]))
            print('标准SQL失败:',c['id'],type(e).__name__)
    (folder/'gold_check.json').write_text(json.dumps(dict(executed=len(golds),failed=failures,expected=sum(c['expected_status']=='query' for c in cases)),ensure_ascii=False,indent=2),encoding='utf-8')
    print('标准SQL检查：',len(golds),'成功；',len(failures),'失败。',folder)
    if failures: raise SystemExit('标准答案未验证通过，停止AI评测。请检查gold_check.json。')
    if args.gold_only: return
    from openai import OpenAI
    key=os.getenv('DEEPSEEK_API_KEY') or getpass('DeepSeek API Key（不显示）：'); model=os.getenv('DEEPSEEK_MODEL','deepseek-flash')
    client=Meter(OpenAI(api_key=key,base_url='https://api.deepseek.com',timeout=60,max_retries=1))
    config=dict(model=model,split=args.split,case_ids=[c['id'] for c in cases],variants=args.variants,knowledge_hash=hashlib.sha256(json.dumps(knowledge,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),note='V2 semantics vs V3 full/retrieval/hybrid；V3各组采用同一后端和澄清规则，均关闭自动纠错，无历史上下文。检索同时改变指标选择及示例注入；不是独立示例消融；不是主Agent端到端评测。',v3_code_hash=hashlib.sha256((ROOT/'src/chatbi_retrieval.py').read_bytes()+(ROOT/'src/chatbi_service_v3.py').read_bytes()+(ROOT/'src/chatbi_hybrid.py').read_bytes()).hexdigest())
    (folder/'config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    records=[]
    try:
        for variant in args.variants:
            k=knowledge if variant.startswith('v3_') else variant_knowledge(knowledge,variant)
            for c in cases:
                client.reset()
                if variant.startswith('v3_'):
                    out=svc3.ask(client,model,k,password,c['question'],repair_enabled=False,log_enabled=False,mode=variant.removeprefix('v3_'))
                else:
                    out=svc.ask(client,model,k,password,c['question'],repair_enabled=False,log_enabled=False)
                gold=golds.get(c['id']); passed,reason=judge(c,gold,out)
                r=dict(variant=variant,id=c['id'],split=c['split'],category=c['category'],question=c['question'],expected_status=c['expected_status'],status=out['status'],passed=passed,reason=reason,gold_sql=c['gold_sql'],generated_sql=out['sql'],interpretation=out['interpretation'],attempts=out['attempts'],error_type=out['error_type'],error_code=out['error_code'],gold_sample=str(gold[1][:5]) if gold else '',actual_sample=str(out['rows'][:5]),total_seconds=round(out['total_seconds'],3),model_seconds=out['model_seconds'],db_seconds=out['db_seconds'],api_calls=client.calls,prompt_tokens=client.prompt_tokens,completion_tokens=client.completion_tokens,usage_responses=client.usage_responses)
                r['retrieval']=out.get('retrieval',{})
                r['local_clarification']=out.get('local_clarification',False)
                records.append(r)
                with (folder/'results.jsonl').open('a',encoding='utf-8') as f: f.write(json.dumps(r,ensure_ascii=False,default=str)+'\n')
                print(variant,c['id'],'PASS' if passed else 'FAIL',reason,r['total_seconds'],'s',flush=True)
                if out['error_type'] in ('AuthenticationError','PermissionDeniedError','RateLimitError') or (out['error_type']=='APIStatusError' and not records[:-1]): raise SystemExit('API错误，停止以避免重复消耗。')
    finally:
        if records: write_reports(folder,records)

if __name__=='__main__': main()
