import sys,json,copy,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.chatbi_enterprise_ui import format_period_text,prepare_answer,ordered_chart,render_result

class FakeStreamlit:
    def __init__(self): self.calls=[]
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def __getattr__(self,name):
        def call(*args,**kw):
            self.calls.append((name,args,kw))
            if name=='tabs': return [self for _ in args[0]]
            if name=='columns': return [self for _ in range(args[0])]
            return self
        return call

class UI(unittest.TestCase):
    def test_period(self):
        for x in ['2018-05~2018-05','2018-05~~2018-05','2018-052018-05','2018-05\\~2018-05','2018-05 至 2018-05']:
            self.assertEqual(format_period_text(x),'2018-05')
        self.assertEqual(format_period_text('2018-05~2018-06'),'2018-05~2018-06')
    def test_table_and_notes(self):
        r={'answer':'**商品销售额** [证据 E1]\n| 2018-05~2018-05 | 12.3 BRL |\n不证明因果关系。','evidence':[{'id':'E1'}],'conclusion_verification':{'revision':'fact-report-1'}}
        self.assertEqual(prepare_answer(r),'**商品销售额**\n| 2018-05 | 12.3 BRL |\n不证明因果关系。')
        r['conclusion_verification']['revision']='off';self.assertEqual(prepare_answer(r),r['answer'])
    def test_sort(self):
        v={'chart':True,'columns':['group_name','review_count','negative_review_rate'],'rows':[['14天以上',20,8],['0-3天',5,2],['7-14天',9,6],['3-7天',8,4]],'numeric':['review_count','negative_review_rate']}
        c=ordered_chart(v);self.assertEqual(c[3],['0-3天','3-7天','7-14天','14天以上']);self.assertEqual(c[2],'negative_review_rate')
        v['truncated']=True;self.assertIsNone(ordered_chart(v))
    def test_preview(self):
        cases=json.loads((ROOT/'evaluation/enterprise_preview_cases.json').read_text(encoding='utf8'))
        for r in cases.values():
            with self.subTest(question=r['question']):
                before=copy.deepcopy(r);st=FakeStreamlit();render_result(st,r,key_prefix='test');self.assertEqual(r,before)
                self.assertEqual(sum(x[0]=='expander' and x[1][0]=='分析依据与技术审计' for x in st.calls),1)
                self.assertTrue(any(x[0]=='text' and x[1][0]==r['answer'] for x in st.calls))
                if r['status']=='partial':self.assertTrue(any(x[0]=='warning' for x in st.calls))
    def test_fallback(self):
        r={'status':'partial','answer':'未发布模型候选内容。','conclusion_verification':{'status':'recovered_fact_report'}}
        st=FakeStreamlit();render_result(st,r);self.assertTrue(any(c[0]=='info' for c in st.calls))
    def test_archive_replay(self):
        import os
        files=os.environ.get('CHATBI_UI_REPLAY_FILES','').split(os.pathsep)
        for path in filter(None,files):
            with open(path,encoding='utf8') as f:
                for line in f:
                    r=json.loads(line)
                    for turn in r['turns']:
                        res=turn['result'];before=copy.deepcopy(res);render_result(FakeStreamlit(),res);self.assertEqual(res,before)
if __name__=='__main__': unittest.main(verbosity=2)
