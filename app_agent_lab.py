"""ChatBI enterprise workspace. Run: python -m streamlit run app_agent_lab.py --server.port 8507"""
import os
from pathlib import Path
import streamlit as st
from dotenv import load_dotenv
from openai import OpenAI
from src.chatbi_cli import load_knowledge
from src.chatbi_sessions_v6 import Store,dump
from src.chatbi_main_agent import MainAgent,REVISION
from src.chatbi_enterprise_ui import apply_style,render_header,render_result

ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/'.env',override=False)
st.set_page_config(page_title='ChatBI | 数据分析工作台',page_icon='📊',layout='wide',initial_sidebar_state='expanded')
apply_style(st)
store=Store(ROOT/'data'/'chatbi_main_agent_lab.sqlite3')
with st.sidebar:
    st.title('ChatBI')
    st.caption('企业数据分析工作台 · V6.5.4')
    if st.button('＋ 新建分析',type='primary',use_container_width=True):
        st.session_state.lab_sid=store.new();st.rerun()
    sessions=store.list(); ids=[r['id'] for r in sessions]
    if st.session_state.get('lab_sid') not in ids:st.session_state.lab_sid=ids[0] if ids else store.new()
    sid=st.session_state.lab_sid
    st.markdown('**历史分析**')
    search=st.text_input('搜索历史分析',placeholder='按标题或问题搜索',label_visibility='collapsed')
    for r in store.list(search):
        if st.button(('●  ' if r['id']==sid else '')+(r['title'][:20]+'…' if len(r['title'])>20 else r['title']),help=r['title'],key='session_'+r['id'],use_container_width=True):
            st.session_state.lab_sid=r['id'];st.rerun()
    if search and not store.list(search):st.caption('没有匹配的历史会话。')
    st.divider()
    with st.expander('连接与高级配置',expanded=False):
        api=st.text_input('DeepSeek API Key',type='password') or os.getenv('DEEPSEEK_API_KEY','')
        password=st.text_input('只读数据库密码',type='password') or os.getenv('CHATBI_DB_PASSWORD','')
        model=st.text_input('模型',os.getenv('DEEPSEEK_MODEL','deepseek-flash'))
        context_mode=st.selectbox('指标知识检索',['top5','adaptive','full'],format_func=lambda v:{'adaptive':'自适应候选＋自主检索','full':'完整目录（对照）','top5':'固定 Top-5（推荐）'}[v])
        enable_conclusion=st.checkbox('结构化结论核验',value=True,help='仅发布通过核验的结构化事实；关闭为自由文本对照。')
        enable_answer_contract=st.checkbox('分析任务完整性与自动补全',value=True,disabled=not enable_conclusion,help='仅检查模型声明的任务契约，不等同于用户意图认证。')
        enable_fact_report=st.checkbox('Fact-ID 确定性报告',value=True,disabled=not enable_conclusion,help='引用可信事实全表，不逐条复述数字。')
        enable_plan_review=st.checkbox('分析需求补充检查',value=True,disabled=not(enable_conclusion and enable_answer_contract and enable_fact_report),help='对已获取可信证据的任务最多增加一次模型复核，包括已存在派生事实的任务；不会额外查库。')
        retrieval_mode=st.selectbox('SQL详细知识获取',['unified','hybrid','retrieval','full'],format_func=lambda v:{'unified':'统一知识获取（推荐）','hybrid':'旧版二次混合RAG','retrieval':'旧版别名检索','full':'全量知识'}[v])
        st.caption(REVISION+' · 每轮最多4次逻辑查询、15次模型请求、8次SQL预算（含参考复核）。')
    st.caption('API 已配置' if api else '尚未配置 API Key（展开连接与高级配置）')
    st.caption('Olist 历史快照 · 只读查询 · 本地单用户会话')
    st.download_button('导出当前会话',dump(store.turns(sid)),file_name='chatbi_'+sid[:8]+'.json',mime='application/json',use_container_width=True)
    st.caption('问题、最近对话及有限聚合证据会发送至 DeepSeek，请勿输入敏感数据。')

render_header(st,subtitle='智能问数与可信统计分析')
st.caption('Olist 电商历史数据库 · 业务口径可追溯 · 非实时数据')
knowledge=load_knowledge()
turns=store.turns(sid)
if not turns:
    st.markdown('### 从一个业务问题开始')
    st.write('查询指标、比较趋势、分析贡献，或沿着上一条结果继续追问。')
    cols=st.columns(2)
    examples=[('经营概览','2018年第二季度的商品销售额和总订单量是多少？'),('区域表现','2018年4月销售额最高的5个客户州是哪些？'),('趋势分析','2018年4月至6月每月订单量及占比是多少？请给出分母。'),('履约分析','2018年5月和6月的平均履约时长分别是多少？')]
    selected=None
    for i,(title,question) in enumerate(examples):
        with cols[i%2]:
            st.markdown('**'+title+'**')
            if st.button(question,key='example_'+str(i),use_container_width=True):selected=question
else:selected=None

def display(r,key):
    if not r:st.warning('本轮尚未完成');return
    render_result(st,r,key_prefix='turn_'+key)

for t in turns:
    with st.chat_message('user'):st.markdown(t['question'])
    with st.chat_message('assistant'):display(t['result'],t['id'])
q=st.chat_input('输入业务问题，或继续追问…') or selected
if q:
    if len(q)>4000:st.warning('问题过长，请缩小范围。')
    elif not api:st.warning('请先在左侧「连接与高级配置」中配置 API Key。')
    else:
        tid=store.begin(sid,q)
        with st.chat_message('user'):st.markdown(q)
        with st.chat_message('assistant'):
            with st.spinner('正在理解问题、查询数据与核验结果…'):
                try:
                    with OpenAI(api_key=api,base_url='https://api.deepseek.com',timeout=60,max_retries=0) as client:
                        r=MainAgent(client,model,knowledge,password,retrieval_mode=retrieval_mode,context_mode=context_mode,enable_conclusion=enable_conclusion,enable_answer_contract=enable_answer_contract,enable_fact_report=enable_fact_report,enable_plan_review=enable_plan_review).run(q,[t['result'] for t in turns if t['result']])
                except Exception as exc:
                    # No credentials or full exception data are published or persisted.
                    r={'revision':REVISION,'question':q,'status':'error','answer':'本轮未能完成。请检查连接或配置后重新提问。','conclusion_verification':{'status':'incomplete'},'trace':[],'evidence':[],'views':[],'events':[],'error_type':type(exc).__name__}
                store.finish(sid,tid,r)
            st.rerun()  # refresh saved turns, sidebar titles and download payload
