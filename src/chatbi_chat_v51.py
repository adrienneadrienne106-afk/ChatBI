"""Run from ChatBI root: python -m streamlit run app_v3.py"""
import os
from decimal import Decimal
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
from openai import OpenAI
from src import chatbi_cli as v1
from src.chatbi_service_v3 import ask, split_result
from .chatbi_router import route


def render():
    ROOT=Path(__file__).resolve().parents[1]
    load_dotenv(ROOT/'.env',override=False)
    st.title('智能问数 · V5.1 统一入口')
    st.caption('自动路由：常规取数沿用V3.1；复杂经营诊断转Agent并确认日期。')
    st.caption('Olist 历史电商数据 · 2016—2018 · 金额 BRL · 只读查询')
    try:
        knowledge=v1.load_knowledge()
    except Exception as e:
        st.error('知识库加载失败：'+type(e).__name__+'。请检查 knowledge 文件夹的7个JSON文件。'); st.stop()
    metric_info={m['metric_id']:m for m in knowledge['metrics']['metrics']}
    labels={k:m['label_zh'] for k,m in metric_info.items()}
    labels.update(order_count='订单量（见口径）',category='商品品类',state='客户州',customer_state='客户州',month='月份',dimension_value='维度值')

    def metric_label(col):
        label=labels.get(col,col)
        unit=metric_info.get(col,{}).get('unit')
        return f'{label}（{unit}）' if unit else label

    with st.sidebar:
        st.header('连接与设置')
        api_key=st.text_input('DeepSeek API Key',value='',type='password',placeholder='已配置环境变量时可留空') or os.getenv('DEEPSEEK_API_KEY','')
        password=st.text_input('chatbi_reader 密码',value='',type='password',placeholder='已配置环境变量时可留空') or os.getenv('CHATBI_DB_PASSWORD','')
        model=st.text_input('模型',value=os.getenv('DEEPSEEK_MODEL','deepseek-flash'))
        mode=st.radio('业务知识模式',['retrieval','full'],format_func=lambda x: {'retrieval':'按需检索（V3.1）','full':'完整业务语义'}[x])
        routing=st.radio('问数模式',['auto','query','agent'],format_func=lambda v:{'auto':'自动路由','query':'仅取数','agent':'经营诊断'}[v],key='v51_routing')
        multi=st.checkbox('启用多轮追问',value=True)
        repair=st.checkbox('SQL失败后自动纠错一次',value=True)
        log=st.checkbox('保存本地问数日志',value=True)
        st.caption('日志保存问题、SQL、状态及耗时，不保存密钥和查询结果。不要在问题中输入秘密信息。')
        if st.button('测试数据库连接'):
            try:
                v1.execute_query(password,'SELECT 1 AS connection_ok'); st.success('只读账户连接成功')
            except Exception as e: st.error('连接失败：'+type(e).__name__)
        st.divider()
        st.metric('业务指标',len(metric_info)); st.metric('数据表',len(knowledge['schema']['tables']))
        if st.button('清空页面历史'):
            st.session_state['history_v3']=[]
        st.caption('多轮模式仅在识别为追问或澄清补充时使用最近3轮的问题、口径及SQL。问题、检索知识、相关历史和可修复SQL错误会发送给DeepSeek；不发送结果行。')

    if 'history_v3' not in st.session_state: st.session_state.history_v3=[]
    with st.expander('试试这些业务问题',expanded=not st.session_state.history_v3):
        samples=['2018年1月至8月各月商品销售额是多少？','销售额最高的5个商品品类是什么？','各州商品销售额、总订单量和客单价分别是多少？','平台购买用户的复购率是多少？']
        for i,q in enumerate(samples):
            if st.button(q,key=f'sample_{i}',use_container_width=True): st.session_state['pending_question_v3']=q
    with st.expander('业务指标词典'):
        st.dataframe(pd.DataFrame([{'指标':m['label_zh'],'定义':m['definition'],'单位':m['unit'],'口径':m['filters']} for m in metric_info.values()]),hide_index=True,use_container_width=True)

    question=st.chat_input('请输入业务问题，例如：2018年各月商品销售额是多少？')
    question=question or st.session_state.pop('pending_question_v3',None)
    if question:
        prev=st.session_state.history_v3[-1] if st.session_state.history_v3 else {}
        decision=route(question,force=None if routing=='auto' else routing,previous_failed=prev.get('status')=='error')
        st.session_state['v51_last_route']=decision
        if decision['route']=='agent':
            st.session_state['v51_agent_prefill']={'question':question,'periods':decision['periods']}
            st.session_state['v51_nav_pending']='Data Agent 经营诊断'; st.rerun()
        if decision['route'] in ('blocked','clarify','failure_help'):
            st.warning(decision['reason'])
            if decision['route']=='failure_help':
                st.write('上一轮错误类型：',prev.get('error_type','未知'))
                st.write('上一轮失败阶段：',[a.get('failed_stage') for a in prev.get('attempts',[])])
        elif not api_key or not password or not model:
            st.warning('请先在左侧配置 API Key、只读账户密码及模型，再重新提问。')
        else:
            with st.spinner('正在理解业务口径、生成SQL并查询数据库…'):
                client=OpenAI(api_key=api_key,base_url='https://api.deepseek.com',timeout=60,max_retries=1)
                try: result=ask(client,model,knowledge,password,question,repair,log,history=st.session_state.history_v3 if multi else [],mode=mode)
                finally: client.close()
                st.session_state.history_v3.append(result)

    if st.session_state.get('v51_last_route'):
        st.caption('最近路由：'+st.session_state['v51_last_route']['route']+' · '+st.session_state['v51_last_route']['reason'])

    def display_frame(df, tag, key):
        st.markdown('**'+{'category':'商品品类','state':'客户州'}.get(tag,tag)+'**')
        if df.empty:
            st.info('没有匹配记录'); return
        # Keep Decimal in result table; convert to floats only for visualization.
        if len(df)==1 and all(pd.api.types.is_number(x) or isinstance(x,Decimal) or x is None for x in df.iloc[0]):
            cols=st.columns(min(len(df.columns),4))
            for i,c in enumerate(df.columns):
                val=df.iloc[0][c]
                cols[i%len(cols)].metric(metric_label(c),'无有效值' if pd.isna(val) else f'{val:,}')
        shown=df.rename(columns={c:metric_label(c) for c in df.columns})
        st.dataframe(shown,hide_index=True,use_container_width=True)
        st.download_button('下载本组CSV',shown.to_csv(index=False).encode('utf-8-sig'),file_name='chatbi_result.csv',mime='text/csv',key=key+'_csv')
        if len(df)<2 or df.columns.duplicated().any(): return
        numeric=[c for c in df.columns if df[c].notna().any() and all(pd.api.types.is_number(x) or isinstance(x,Decimal) for x in df[c].dropna())]
        dims=[c for c in df.columns if c not in numeric and df[c].nunique(dropna=False)>1]
        if not numeric or not dims: return
        dimension=st.selectbox('图表维度',dims,format_func=metric_label,key=key+'_x')
        metric=st.selectbox('图表指标',numeric,format_func=metric_label,key=key+'_y')
        # Avoid misleading charts when the selected dimension is not the row grain.
        if df[dimension].duplicated().any():
            st.caption('该维度有重复值，可能需要多维分析；为避免错误聚合，仅展示数据表。'); return
        chart=df[[dimension,metric]].copy(); chart[metric]=pd.to_numeric(chart[metric],errors='coerce')
        time_like=(dimension.lower() in ('month','date','day','week','year','月份','日期') or all(str(x)[:7].count('-')==1 and str(x)[:4].isdigit() for x in chart[dimension]))
        if time_like:
            chart=chart.sort_values(dimension); fig=px.line(chart,x=dimension,y=metric,markers=True,labels={dimension:metric_label(dimension),metric:metric_label(metric)})
        else:
            if len(chart)>20: st.caption('图表展示查询结果中的前20行，完整已返回记录见表格。')
            chart=chart.head(20); fig=px.bar(chart,x=dimension,y=metric,labels={dimension:metric_label(dimension),metric:metric_label(metric)})
        st.plotly_chart(fig,use_container_width=True,key=key+'_plot')

    for result in st.session_state.history_v3:
        with st.chat_message('user'): st.write(result['question'])
        with st.chat_message('assistant'):
            if result['interpretation']: st.write(result['interpretation'])
            status=result['status']
            if status=='success':
                if len(result['attempts'])>1: st.info('首次SQL执行失败，已自动纠错一次并成功执行。')
                frame=pd.DataFrame(result['rows'],columns=result['columns'])
                if frame.columns.duplicated().any(): st.warning('返回字段别名重复，建议重新提问并指定唯一列名。')
                else:
                    for i,(tag,group) in enumerate(split_result(frame)): display_frame(group,tag,result['id']+str(i))
                if result['truncated']: st.warning('结果超过100行，仅显示前100行；图表也仅基于已返回记录。')
            elif status in ('clarify','unsupported'): st.info('需要补充问题条件' if status=='clarify' else '超出当前数据能力')
            else: st.error(result['error_message'] or '问数失败')
            if result['log_error']: st.warning('本次日志未能写入本地文件。')
            with st.expander('SQL追溯与执行详情',expanded=status=='error'):
                st.caption(f"总耗时 {result['total_seconds']:.2f}s | 模型 {result['model_seconds']:.2f}s | 校验 {result['validation_seconds']:.2f}s | 数据库 {result['db_seconds']:.2f}s")
                st.write('引用历史轮数：',result.get('context_turns',0))
                if result.get('local_clarification'): st.caption('本地澄清规则命中；未调用模型、未执行SQL。')
                trace=result.get('retrieval',{})
                if trace:
                    st.write('检索模式：',trace['mode'],'；指标数量：',len(trace['injected_metrics']),'；SQL示例：',trace['example_count'])
                    st.write('注入指标：',', '.join(trace['injected_metrics']))
                    if trace['fallback']: st.caption('未明确匹配或需求宽泛，回退到完整指标词典。')
                for attempt in result['attempts']:
                    st.write(f"第 {attempt['attempt']} 次：{attempt['status']}")
                    if attempt.get('sql'): st.code(attempt['sql'],language='sql')
                    if attempt.get('error_code'): st.write('MySQL错误码：',attempt['error_code'])
                    if attempt.get('failed_stage'): st.write('失败阶段：',attempt['failed_stage'])
                if result['error_type']: st.write('错误类型：',result['error_type'])
