"""Offline preview, NOT the live Agent entry point."""
import json
from pathlib import Path
import streamlit as st
from src.chatbi_enterprise_ui import apply_style, render_header, render_result

st.set_page_config(page_title='ChatBI | 企业级界面预览',page_icon='📊',layout='wide')
apply_style(st)
examples=json.loads((Path(__file__).parent/'evaluation'/'enterprise_preview_cases.json').read_text(encoding='utf-8'))
with st.sidebar:
    st.title('ChatBI')
    st.caption('企业数据分析 · UI 离线预览')
    st.markdown('---')
    selection=st.radio('选择真实历史案例',list(examples))
    st.markdown('---')
    st.caption('固定Top-5 · 编译优先 · Fact-ID')
    st.info('仅回放实验结果，不连接数据库或调用 API。')
render_header(st,subtitle='企业级界面预览 · 历史实验回放')
result=examples[selection]
with st.chat_message('user'):
    st.markdown(result['question'])
with st.chat_message('assistant'):
    render_result(st,result,key_prefix='preview')
