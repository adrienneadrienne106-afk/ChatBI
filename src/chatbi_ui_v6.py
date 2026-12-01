"""Streamlit single conversation workspace. All analysis stays on the same page."""
import os,json
from contextlib import ExitStack
from pathlib import Path
from decimal import Decimal
import pandas as pd
import plotly.express as px
import streamlit as st
from openai import OpenAI
from . import chatbi_cli as v1
from .chatbi_service_v3 import ask,split_result
from .chatbi_sessions_v6 import Store,dump
from .chatbi_agent_v6 import Agent,decision,context,continuation
from .chatbi_dialogue_v6 import plan_turn,finalize,REVISION
from .chatbi_retrieval import named_metrics
from .chatbi_report_v6 import fmt, number
from .chatbi_query_v6 import check_population, metric_contracts, CHART_REQUEST
from .chatbi_analytics import mysql_reader
from .chatbi_analysis_v6 import comparison_table,category_label,comparison_chart_series

ROOT=Path(__file__).resolve().parents[1]

def render():
    st.title('ChatBI · 智能分析工作台')
    st.caption('同一窗口完成问数、分析、追问。历史Olist数据 · BRL · 只读。')
    store=Store(ROOT/'data'/'chatbi_sessions_v6.sqlite3')
    with st.sidebar:
        if st.button('＋ 新建对话',use_container_width=True,key='v6_new'):
            st.session_state.v6_sid=store.new(); st.rerun()
        all_sessions=store.list(); ids=[r['id'] for r in all_sessions]
        if st.session_state.get('v6_sid') not in ids:
            st.session_state.v6_sid=ids[0] if ids else store.new()
        sid=st.session_state.v6_sid
        st.caption('V6.1.1 · '+REVISION)
        st.caption('历史对话')
        search=st.text_input('搜索历史',key='v6_search',placeholder='标题或问题')
        for row in store.list(search):
            if st.button(('● ' if row['id']==sid else '')+row['title'],key='v6_session_'+row['id'],use_container_width=True):
                st.session_state.v6_sid=row['id']; st.rerun()
        with st.expander('管理当前会话'):
            title=next((r['title'] for r in store.list() if r['id']==sid),'新建对话')
            new=st.text_input('重命名',value=title,key='v6_title_'+sid)
            if st.button('保存名称',key='v6_rename') and new.strip(): store.rename(sid,new); st.rerun()
            confirm=st.checkbox('确认删除当前会话',key='v6_confirm_'+sid)
            if st.button('删除会话',disabled=not confirm,key='v6_delete'):
                store.delete(sid); st.session_state.pop('v6_sid',None); st.rerun()
            st.download_button('导出当前会话 JSON',dump(store.turns(sid)),file_name='chatbi_'+sid[:8]+'.json',mime='application/json',key='v6_export')
        with st.expander('连接与设置',expanded=False):
            api=st.text_input('DeepSeek API Key',type='password',key='v6_api') or os.getenv('DEEPSEEK_API_KEY','')
            password=st.text_input('chatbi_reader 密码',type='password',key='v6_password') or os.getenv('CHATBI_DB_PASSWORD','')
            model=st.text_input('模型',os.getenv('DEEPSEEK_MODEL','deepseek-flash'),key='v6_model')
            mode=st.radio('知识检索',['retrieval','full'],format_func=lambda x:'按需检索' if x=='retrieval' else '完整知识',key='v6_rag')
            force=st.radio('分析方式',['auto','query','agent'],format_func=lambda x:{'auto':'自动选择','query':'仅取数','agent':'深度分析'}[x],key='v6_route')
            depth=st.radio('分析深度',['balanced','brief','deep'],format_func=lambda x:{'balanced':'均衡（诊断时补充核查）','brief':'简洁','deep':'深入（主动补充核查）'}[x],key='v604_depth')
            if st.button('测试数据库连接',key='v6_testdb'):
                try: v1.execute_query(password,'SELECT 1 AS ok'); st.success('数据库连接成功')
                except Exception as e: st.error('连接失败：'+type(e).__name__)
        st.caption('单用户本地版；会话、结果和SQL保存到 data/chatbi_sessions_v6.sqlite3。密钥不写入会话库。Agent仅发送有限聚合结果，问题及相关上下文会发送给DeepSeek。请勿输入秘密或部署到公网。')
    try: knowledge=v1.load_knowledge()
    except Exception as e: st.error('知识库加载失败：'+type(e).__name__); return
    metric_info={m['metric_id']:m for m in knowledge['metrics']['metrics']}
    def frame(cols,rows,numeric,key):
        if not cols: return
        df=pd.DataFrame(rows,columns=cols)
        if df.empty: st.info('无匹配记录'); return
        if df.columns.duplicated().any(): st.warning('字段名重复，暂不绘图'); st.dataframe(df,hide_index=True); return
        for c in numeric:
            if c in df: df[c]=pd.to_numeric(df[c],errors='coerce')
        st.dataframe(df,use_container_width=True,hide_index=True)
        st.download_button('下载CSV',df.to_csv(index=False).encode('utf-8-sig'),file_name=key+'.csv',mime='text/csv',key=key+'_csv')
        dims=[c for c in df if c not in numeric and df[c].nunique(dropna=False)>1 and not df[c].duplicated().any()]
        nums=[c for c in numeric if c in df and df[c].notna().any()]
        if len(df)>1 and dims and nums and 'metric' not in dims:
            with st.expander('可视化',expanded=False):
                x=st.selectbox('横轴',dims,key=key+'_x'); y=st.selectbox('指标',nums,key=key+'_y')
                chart=df[[x,y]].head(30); label=metric_info.get(y,{}).get('label_zh',y)
                f=px.line(chart.sort_values(x),x=x,y=y,markers=True,labels={y:label}) if x in ('month','date','day','year','quarter','period') else px.bar(chart,x=x,y=y,labels={y:label})
                st.plotly_chart(f,use_container_width=True,key=key+'_plot')
                if len(df)>30: st.caption('图表仅展示前30条返回记录。')
    def display(result,key):
        if result is None: st.warning('这轮任务未完成（可能被中断），可重新提问。'); return
        kind=result.get('kind','query')
        if kind=='memory':
            st.caption('历史证据复用 · 未重新查库 · '+str(result.get('source_turn','')))
            st.write(result.get('interpretation',''))
            for i,t in enumerate(result.get('reused_tables',[])):
                st.write(t['title'])
                frame(t['columns'],t['rows'],t['numeric'],key+'_memory_'+str(i))
                if result.get('chart') and t['rows']:
                    df=pd.DataFrame(t['rows'],columns=t['columns'])
                    dims=[c for c in t['columns'] if c not in t['numeric']]
                    for m in t['numeric']:
                        df[m]=pd.to_numeric(df[m],errors='coerce')
                        if dims: fig=px.bar(df,x=dims[0],y=m)
                        else: fig=px.bar(df.assign(metric=metric_info.get(m,{}).get('label_zh',m)),x='metric',y=m)
                        st.plotly_chart(fig,use_container_width=True,key=key+'_reuse_'+str(i)+'_'+m)
            return
        if kind=='notice':
            st.info(result.get('interpretation',''))
            if result.get('query_spec'):
                with st.expander('结构化查询请求'): st.json(result['query_spec'])
            if result.get('semantic_intent') or result.get('intent_error'):
                with st.expander('语义路由详情'): st.json({k:result.get(k) for k in ('route','semantic_intent','semantic_anchor','semantic_events','intent_error','intent_error_stage','intent_error_detail','intent_model_calls','sql_executions')})
            return
        if kind=='query':
            st.caption('智能问数 · SQL安全及执行检查（业务语义未独立核验）')
            if result.get('interpretation'): st.write(result['interpretation'])
            if result.get('status')=='success':
                cols=result['columns']; rows=result['rows']; numeric=[c for i,c in enumerate(cols) if any(r[i] is not None for r in rows) and all(r[i] is None or isinstance(r[i],(int,float,Decimal)) or (c in metric_info and isinstance(r[i],str)) for r in rows)]
                rank=result.get('period_rank')
                if rank:
                    label=metric_info.get(rank['metric'],{}).get('label_zh',rank['metric'])
                    if rank['ascending'] is not None:
                        st.write(f"{rank['target']} 的{label}在 {len(rank['comparable_quarters'])} 个可比季度中，按数值从低到高排第 {rank['ascending']}，从高到低排第 {rank['descending']}。")
                    else: st.warning('目标季度或可比季度覆盖不足，不能确认完整季度排名。')
                    if rank['partial_or_unconfirmed_quarters']: st.caption('未纳入排名的边界或覆盖未确认季度：'+'、'.join(rank['partial_or_unconfirmed_quarters']))
                    st.caption(rank['coverage_note'])
                comparison=result.get('period_comparison')
                if comparison:
                    mid=comparison['metric']; unit=metric_info.get(mid,{}).get('unit','')
                    delta=Decimal(comparison['delta']); pct=comparison['relative_pct']
                    change=f'{delta:+,.2f} '+('个百分点' if unit=='%' else unit)
                    if pct is not None: change+=f'（相对变化 {Decimal(pct):+.2f}%）'
                    st.write('后一期相对前一期：'+change)
                frame(cols,rows,numeric,key)
                if result.get('truncated'): st.warning('结果只保留前100行。')
            elif result.get('error_message'): st.error(result['error_message'])
            with st.expander('SQL与检索追溯'):
                if result.get('sql'): st.code(result['sql'],language='sql')
                st.json({k:result.get(k) for k in ('attempts','retrieval','error_type','context_turns','confirmed_time_scope','period_intent','period_comparison','period_rank','query_spec','route','context_revision','total_seconds','events','model_calls','sql_executions','semantic_intent','semantic_anchor','semantic_events','intent_model_calls')})
            return
        report=result['report']; ev={e['id']:e for e in result['evidence']}
        st.caption('Data Agent · '+report['status']+' · '+result['status']+' · '+str(result['seconds'])+' 秒')
        if result['status']!='success':
            st.warning('分析尚未完全确认。'+(' 待核查：'+'、'.join(report['coverage_missing']) if report.get('coverage_missing') else ''))
            if result.get('error'): st.caption(str(result['error']))
        if report.get('clarification'): st.write(report['clarification'])
        insights=report.get('insights')
        if insights:
            facts=insights['facts']
            ids=report.get('core_facts')
            if ids is None:
                requested=named_metrics(result.get('question',''),metric_info.values())
                ids=[f['id'] for f in facts if not requested or f['metric'] in requested]
            core=[f for f in facts if f['id'] in ids]
            comparisons=[]
            for f in core:
                if 'base' in f:
                    comparisons.append({'指标':f['label'],'区间':f['period'],'基期':fmt(number(f['base'])),
                        '本期':fmt(number(f['current'])),'单位':f['unit'],'变化量':fmt(number(f['delta']))+' '+f['delta_unit'],
                        '相对变化':fmt(number(f['relative_pct']))+'%' if f['relative_pct'] is not None else '基期为零',
                        '证据':', '.join(f['evidence']),'口径':f.get('scope') or '见证据范围',
                        '单位来源':{'catalog':'指标词典','sql_generation_unverified':'查询生成说明，待核对'}.get(f.get('metadata_source'),'工具或证据')})
                elif f['kind']=='comparison' or not f.get('samples'):
                    st.write(f['text'])
                else:
                    samples=f['samples']
                    st.caption(f.get('label',f['metric'])+' · '+(f.get('unit') or '单位未确认')+' · '+', '.join(f['evidence']))
                    if len(samples)==1 and samples[0]['value'] is not None:
                        st.metric(f.get('label',f['metric']), str(samples[0]['value']))
                    else:
                        records=[dict(zip(f['dimensions'],s['group']))|{'数值':s['value']} for s in samples]
                        st.dataframe(pd.DataFrame(records),hide_index=True,use_container_width=True)
                        if len(samples)>2 and f['dimensions'] in (['month'],['quarter'],['year'],['date']):
                            plot=pd.DataFrame(records).sort_values(f['dimensions'][0]); plot['数值']=pd.to_numeric(plot['数值'],errors='coerce')
                            st.line_chart(plot,x=f['dimensions'][0],y='数值')
            if comparisons:
                st.dataframe(pd.DataFrame(comparisons),hide_index=True,use_container_width=True)
            if CHART_REQUEST.search(result.get('question','')):
                for series in comparison_chart_series(core):
                    label=series['label']+'（'+series['unit']+'）'
                    chart=pd.DataFrame(series['rows'],columns=['期间',label])
                    if '折线图' in result.get('question',''):
                        fig=px.line(chart,x='期间',y=label,title=label,markers=True)
                    else:
                        fig=px.bar(chart,x='期间',y=label,title=label,text=label)
                        fig.update_traces(texttemplate='%{text:.2f}')
                    fig.update_yaxes(rangemode='tozero')
                    st.plotly_chart(fig,use_container_width=True,key=key+'_comparison_'+series['id'])
                    st.caption('证据：'+', '.join(series['evidence'])+'；仅展示已查询数值。')
            aligned=report.get('aligned')
            if aligned and not comparisons:
                st.dataframe(pd.DataFrame(aligned['rows'],columns=aligned['dimensions']+aligned['metrics']),hide_index=True,use_container_width=True)
            for item in report.get('optional_failures',[]):
                st.caption('补充分析未完成：'+str(item.get('args',{}).get('question',item['tool']))+' · '+str(item.get('message') or item['status']))
        if insights and insights['blocks']:
            st.caption('证据数值由程序计算。' if result.get('execution_path')=='light' else '证据数值由程序计算；模型业务解读和假设未独立验证。')
            byid={f['id']:f for f in insights['facts']}; displayed=set()
            comparisons=[e for e in ev.values() if e['tool']=='compare_metrics']
            if comparisons and not any('base' in f for f in core):
                e=comparisons[0]; labels={m:v.get('label_zh',m) for m,v in metric_info.items()}
                records=comparison_table(e,labels)
                if records:
                    st.caption(e['title'].split(' · ')[0])
                    cs=st.columns(min(3,len(records)))
                    for i,r in enumerate(records[:3]):
                        cs[i].metric(r['指标'],r['本期']+' '+r['单位'],r['相对变化'],delta_color='off')
                    st.dataframe(pd.DataFrame(records),hide_index=True,use_container_width=True)
            for e in ev.values():
                if e['tool']=='drilldown' and e.get('metric')=='sales_amount' and e.get('dimension')=='category' and not e.get('truncated'):
                    df=pd.DataFrame(e['rows'],columns=e['columns']); df['delta']=pd.to_numeric(df['delta'],errors='coerce'); df=df.dropna(subset=['delta'])
                    pos=df[df.delta>0].nlargest(3,'delta'); neg=df[df.delta<0].nsmallest(3,'delta'); chart=pd.concat([neg,pos]).sort_values('delta')
                    if not chart.empty:
                        chart=chart.copy(); chart['品类']=chart['dimension_value'].map(category_label)
                        fig=px.bar(chart,x='delta',y='品类',orientation='h',labels={'delta':'销售额变化 (BRL)'},title='品类销售额变化 · 正负各前三')
                        fig.update_layout(height=300,margin=dict(l=8,r=8,t=40,b=8))
                        st.plotly_chart(fig,use_container_width=True,key=key+'_drivers_'+e['id'])
                    break
            for block in insights['blocks']:
                st.markdown('#### '+block['heading'])
                if block['kind'] in ('hypothesis','action') and not block.get('boundary'): st.caption({'hypothesis':'待验证假设','action':'核查建议'}[block['kind']])
                if block['text']: st.write(block['text'])
                if block.get('review_flags'): st.warning('推断风险：'+'；'.join(block['review_flags']))
                fresh=[x for x in block['facts'] if x not in displayed]
                eids=sorted({eid for x in block['facts'] for eid in byid[x]['evidence']})
                if fresh:
                    with st.expander('依据 · '+', '.join(eids),expanded=block['kind']=='evidence'):
                        for x in fresh: st.write(byid[x]['text'])
                elif eids: st.caption('依据：'+', '.join(eids))
                displayed.update(block['facts'])
            if insights.get('exploration_note'):st.caption(insights['exploration_note'])
        if not (insights and insights['blocks']) and report['sections']:
            st.markdown('#### 关键发现（程序从证据计算）')
            for sec in report['sections']:
                st.text(ev[sec['evidence']]['title'])
                for line in sec['facts']: st.write('• '+line)
        if not (insights and insights['blocks']) and report['actions']:
            st.markdown('#### 后续核查建议（并非已证实原因）')
            for action in report['actions']: st.write('• '+action)
        for eid,e in ev.items():
            with st.expander(eid+' · '+e['title'],expanded=len(ev)==1):
                st.caption({'fixed_tool':'固定计算工具','metadata':'指标知识库定义'}.get(e.get('sql_verification'),'通用SQL：安全及聚合门检查，尚未独立核验业务语义'))
                if e.get('interpretation'): st.write(e['interpretation'])
                if e.get('truncated'): st.warning('查询已截断，仅显示返回记录。')
                frame(e['columns'],e['rows'],e['numeric'],key+eid)
                if e.get('sql'): st.code(e['sql'],language='sql')
        with st.expander('分析过程与校验详情'):
            if insights:
                st.write(f"证据事实池 {len(insights['facts'])} 条；补充 {insights['recovered_n']} 条；引用核验不等于自由文本正确率。")
                st.json({'insight_status':insights['status'],'insight_errors':insights['errors'],'prose_verification':insights['prose_verification']})
            else: st.write(f"已通过 {report['passed_n']}/{report['claims_n']} 条引用声明；程序补充 {report.get('recovered_n',0)} 条证据事实；不等于整个任务正确率。")
            if report.get('coverage_missing'): st.warning('尚未确认所需比较：'+', '.join(report['coverage_missing']))
            st.json({'execution_path':result.get('execution_path'),'semantic_intent':result.get('semantic_intent'),'semantic_anchor':result.get('semantic_anchor'),'semantic_events':result.get('semantic_events'),'intent_model_calls':result.get('intent_model_calls'),'query_spec':result.get('query_spec'),'confirmed_time_scope':result.get('confirmed_time_scope'),'counters':result.get('counters'),'events':result.get('events',[]),'exploration':result.get('exploration',[]),'analysis_depth':result.get('analysis_depth'),'trace':result['trace'],'errors':report['errors'],'error':result['error'],'planner_usage':result['planner_usage'],'fixed_sql_trace':result['fixed_sql_trace'],'query_trace':result.get('query_trace',[])})
            st.caption('planner_usage 仅统计外层Agent调用，不含通用NL2SQL子调用。')
    turns=store.turns(sid)
    if not turns: st.info('可以直接问数，也可以要求复杂经营分析。例如：分析2018年第二季度配送时长与差评率的关系。')
    for t in turns:
        with st.chat_message('user'): st.write(t['question'])
        with st.chat_message('assistant'): display(t['result'],t['id'])
    q=st.chat_input('请输入业务问题或继续追问…',key='v6_input')
    if not q or not q.strip(): return
    if len(q)>4000: st.warning('问题过长，请缩小范围。'); return
    history=[{**t['result'],'question':t['question']} for t in turns if t['result'] is not None]
    tid=store.begin(sid,q)
    with st.chat_message('user'): st.write(q)
    with st.chat_message('assistant'):
        progress=st.empty(); progress.caption('正在理解问题及历史状态…')
        plan=None
        try:
            # Non-database intents do not require a DB password. Write blocking needs no API.
            from .chatbi_router import BLOCK
            if BLOCK.search(q):
                plan=plan_turn(None,model,q,history,knowledge,force,depth); result=plan['result']
            elif not api or not model:
                result={'kind':'notice','status':'error','interpretation':'请先配置API Key和模型。','sql_executions':0}
            else:
                with OpenAI(api_key=api,base_url='https://api.deepseek.com',timeout=60,max_retries=0) as client:
                    plan=plan_turn(client,model,q,history,knowledge,force,depth)
                    spec=plan['spec']; route=plan['route']; result=plan['result']
                    if result is None:
                        if not password:
                            result={'kind':'notice','status':'error','interpretation':'本轮需要数据库查询，请配置只读账户密码。','sql_executions':0}
                        else:
                            progress.caption('正在执行已解析的业务需求…')
                            # Keep original user utterance, semantic resolution and state as separate data.
                            execution_question=q
                            if plan['proposal'] and spec.state=='delegated':
                                execution_question+='\n语义理解（暂定，不得覆盖用户原话与已确认约束）：'+plan['proposal']['standalone']
                            if route in ('agent','light'):
                                with ExitStack() as resources:
                                    reader=None
                                    def read(sql,params):
                                        nonlocal reader
                                        if reader is None:
                                            reader=resources.enter_context(mysql_reader(password))
                                        return reader(sql,params)
                                    result=Agent(client,model,knowledge,password,read,progress=progress.caption,insight_mode=True,depth=depth,max_rounds={'brief':5,'balanced':8,'deep':10}[depth],max_calls={'brief':6,'balanced':12,'deep':16}[depth],deadline={'brief':90,'balanced':150,'deep':210}[depth]).run(execution_question,history,mode,light=route=='light',query_spec=spec,context_override=plan['context'])
                            else:
                                result=ask(client,model,knowledge,password,execution_question,True,False,history=history,mode=mode,population_check=check_population,contracts_fn=metric_contracts,confirmed_scope=spec.time_scope,context_override=plan['context'],period_intent=spec.period_intent(),query_spec=spec); result['kind']='query'
        except Exception as e:
            result={'kind':'notice','status':'error','interpretation':'分析未完成：'+type(e).__name__+'。请查看连接或配置。'}
        if plan is not None: result=finalize(result,plan)
        else: result['context_revision']=REVISION
        result['question']=q
        progress.empty()
        store.finish(sid,tid,result)
    st.rerun()
