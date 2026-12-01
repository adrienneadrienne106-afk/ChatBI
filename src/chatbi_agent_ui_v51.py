"""Streamlit UI for the bounded diagnosis agent."""
import os, json
import pandas as pd
import streamlit as st
from . import chatbi_analytics as a
from .chatbi_agent_tools import Analytics,METRICS,DIMS,sql_for,RATES
from .chatbi_agent_v51 import Agent,dumps
from .chatbi_router import route

DEFAULT='请对平台2018年第二季度的经营情况进行全面诊断，与第一季度相比，分析销售额、订单量、客单价、购买用户数、复购率、配送超时率和平均评分的变化，找出最值得关注的三个经营问题，并进一步分析这些问题主要集中在哪些地区、商品品类和用户群体，最后提出有数据依据的经营改善建议。'

def render():
    st.title('Data Agent · 综合经营诊断')
    st.caption('V5.1 受控分析智能体 · 任务规划 → 工具调用 → 观察 → 动态下钻 → 证据报告')
    with st.sidebar:
        password=st.text_input('chatbi_reader 密码',type='password',key='agent_password') or os.getenv('CHATBI_DB_PASSWORD','')
        api_key=st.text_input('DeepSeek API Key',type='password',key='agent_key') or os.getenv('DEEPSEEK_API_KEY','')
        model=st.text_input('模型',os.getenv('DEEPSEEK_MODEL','deepseek-flash'),key='agent_model').strip()
        st.caption('最多8轮模型请求、14次工具调用；仅执行预定义的只读SQL。')
    st.info('先确认分析范围。Agent不会自动从文字修改日期；当前仅支持等长、不重叠的完整月区间（2017-01—2018-08）。只发送问题及聚合结果给DeepSeek，不发送客户ID、评论原文或密码。')
    pre=st.session_state.pop('v51_agent_prefill',None)
    if pre:
        st.session_state['v51_agent_question']=pre['question']
        for k,v in zip(('b0','b1','c0','c1'),[x for pair in (pre['periods'] or [('2018-01','2018-03'),('2018-04','2018-06')]) for x in pair]): st.session_state['v51_'+k]=v
        st.session_state.pop('agent_v51_result',None)
        st.session_state['v51_agent_notice']='已由统一入口转入。'+('已预填明确季度。' if pre['periods'] else '未能可靠提取日期，以下为默认范围。')+'请人工确认后执行。'
    if st.session_state.get('v51_agent_notice'): st.info(st.session_state['v51_agent_notice'])
    with st.form('agent_v51_form'):
        c=st.columns(4)
        b0=c[0].selectbox('基准开始',a.MONTHS,index=a.MONTHS.index('2018-01'),key='v51_b0')
        b1=c[1].selectbox('基准结束',a.MONTHS,index=a.MONTHS.index('2018-03'),key='v51_b1')
        c0=c[2].selectbox('分析开始',a.MONTHS,index=a.MONTHS.index('2018-04'),key='v51_c0')
        c1=c[3].selectbox('分析结束',a.MONTHS,index=a.MONTHS.index('2018-06'),key='v51_c1')
        question=st.text_area('分析目标（勿输入秘密信息）',DEFAULT,height=130,max_chars=2000,key='v51_agent_question')
        launch=st.form_submit_button('开始 Agent 综合诊断',type='primary')
        local=st.form_submit_button('仅计算七项指标（不调用模型）')
    if launch or local:
        st.session_state.pop('agent_v51_result',None)
        if not password or (launch and not api_key): st.warning('请配置数据库密码及所需API Key。'); return
        if launch and (not question.strip() or not model): st.warning('请填写分析目标和模型。'); return
        if launch:
            decision=route(question,force='agent')
            if decision['route']!='agent': st.warning(decision['reason']); return
        try:
            status=st.empty(); traces=[]
            def read_wrapper(read):
                def wrapped(sql,params):
                    traces.append({'sql':sql,'params':list(params)})
                    return read(sql,params)
                return wrapped
            with a.mysql_reader(password) as read:
                engine=Analytics(read_wrapper(read),b0,b1,c0,c1)
                if local:
                    result={'status':'local','evidence':[{'id':'E01','tool':'compare_metrics','args':{},'data':engine.compare()}],'report':'','trace':[],'model_trace':[],'api_calls':0,'prompt_tokens':0,'completion_tokens':0,'usage_responses':0,'coverage_missing':[],'seconds':None,'error':None}
                else:
                    from openai import OpenAI
                    with OpenAI(api_key=api_key,base_url='https://api.deepseek.com',timeout=75,max_retries=0) as client:
                        result=Agent(engine,client,model,progress=status.info).run(question.strip())
            status.empty(); result['sql_trace']=traces; result['periods']=[[b0,b1],[c0,c1]]
            st.session_state['agent_v51_result']=result
        except ValueError as e:
            st.error('分析失败：请检查两个时期是否等长、顺序正确且有订单记录。'); return
        except Exception as e:
            st.error('运行失败：'+type(e).__name__+'。请检查数据库连接、依赖和权限。'); return
    x=st.session_state.get('agent_v51_result')
    if not x: return
    st.subheader('本次分析结果'); st.caption('已执行时期：'+str(x['periods']))
    if x['status']=='success': st.success('分析步骤已完成，结构化模型声明校验通过。')
    elif x.get('verification_status')=='partially_verified' and x['status']=='fallback': st.warning('证据完整；模型声明未整体通过，仅保留逐条核验成功的补充事实。')
    elif x['status']=='fallback': st.warning('证据完整，但模型声明未通过或未生成；已使用确定性报告。')
    elif x['status']=='local': st.info('仅执行确定性指标比较，未调用模型。')
    else: st.warning('未完整完成：'+str(x['error']))
    if x['coverage_missing']: st.write('尚缺少的分析维度：', [{METRICS[r['metric']]:DIMS[r['dimension']]} for r in x['coverage_missing']])
    cols=st.columns(4); cols[0].metric('API 请求',x['api_calls']); cols[1].metric('工具调用',len(x['trace'])); cols[2].metric('Token（已返回用量）',x['prompt_tokens']+x['completion_tokens']); cols[3].metric('总耗时 / s','—' if x['seconds'] is None else x['seconds'])
    if x['usage_responses']<x['api_calls']: st.caption('部分请求无用量记录，Token不是完整成本。')
    for e in x['evidence']:
        data=e['data']; name=e['tool']
        if name=='compare_metrics':
            st.subheader('七项核心指标比较 · '+e['id'])
            rows=[]
            for r in data['metrics']:
                fmt=lambda v:'—' if v is None else f'{v:,.2f}'
                rows.append({'指标':METRICS[r['metric']],'基准期':fmt(r['base']),'分析期':fmt(r['current']),'变化量（率为百分点）':fmt(r['delta']),'相对变化 (%)':fmt(r['relative_pct']),'基准分母/参考样本':r['base_n'],'分析分母/参考样本':r['current_n']})
            st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
            st.write('关注项：'+('、'.join(METRICS[r['metric']] for r in data['priority_issues']) or '无按规则判定的不利变化'))
            st.caption(data['priority_rule']+' '+data['note'])
        elif name=='drilldown':
            with st.expander(e['id']+' · '+METRICS[data['metric']]+' / '+DIMS[data['dimension']],expanded=False):
                st.caption(data['note']); st.write('不利变化排名（最多5组）')
                if data['top_adverse']: st.dataframe(pd.DataFrame(json.loads(dumps(data['top_adverse']))),hide_index=True,use_container_width=True)
                else: st.info('无符合条件的不利变化组。')
                st.write(f"参与排名候选：{data['eligible_groups']}组；排除：{data['excluded_groups']}组。")
                if data['sales_residual'] is not None: st.write('销售额对账残差：',str(data['sales_residual']))
                st.download_button('下载完整维度数据',pd.DataFrame(json.loads(dumps(data['all_rows']))).to_csv(index=False).encode('utf-8-sig'),e['id']+'.csv','text/csv',key='v5_'+e['id'])
        elif name=='decompose_sales':
            with st.expander(e['id']+' · 销售额拆解'): st.json(json.loads(dumps(data)))
    if x['report']:
        st.subheader('证据约束经营诊断报告'); st.markdown(x['report']); st.caption('报告主体为确定性渲染，补充事实经结构化校验；建议为待验证假设，不代表因果结论。')
    if x.get('verification_status'):
        with st.expander('Verifier · 声明校验与修正',expanded=True):
            st.write('校验状态：',x['verification_status'])
            for i,v in enumerate(x.get('verification_attempts',[]),1):
                st.write(f'第 {i} 次：{v["passed_n"]}/{v["n"]} 条通过')
                if v['errors']: st.write(v['errors'])
                st.json(json.loads(dumps(v['claims'])))
            for v in x.get('claim_recovery',[]):
                st.write(f"第 {v['round']} 轮声明恢复：检查 {v['checked_n']} 条，通过 {v['passed_n']} 条，保留 {v['selected_n']} 条")
                if v['errors']: st.write(v['errors'])
    with st.expander('执行追溯：模型与工具',expanded=x['status'] in ('partial','error')):
        st.write('模型结束状态'); st.dataframe(pd.DataFrame(x['model_trace']),hide_index=True)
        st.write('工具调用及证据'); st.dataframe(pd.DataFrame(x['trace']),hide_index=True)
        for i,q in enumerate(x['sql_trace'],1): st.caption(f'SQL {i}；参数 {q["params"]}'); st.code(q['sql'],language='sql')
    st.download_button('下载本次分析证据 JSON',dumps(x).encode('utf-8'),'agent_evidence_v51.json','application/json')
