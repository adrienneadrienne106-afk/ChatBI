"""Explicit one-time local model/index build. No user queries or database rows sent."""
import argparse,json,sys,tempfile,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.chatbi_hybrid import INDEX_DIR,MODEL_ID,PREFIX,REVISION,documents,fingerprint,_unit
from src.chatbi_retrieval import ALIASES

def main():
    p=argparse.ArgumentParser();p.add_argument('--model',default=MODEL_ID);p.add_argument('--allow-download',action='store_true');p.add_argument('--output',type=Path,default=INDEX_DIR);a=p.parse_args()
    from sentence_transformers import SentenceTransformer
    root=Path(__file__).resolve().parents[1]
    metrics=json.loads((root/'knowledge/metrics.json').read_text(encoding='utf8'))['metrics']; docs=documents(metrics,ALIASES)
    model=SentenceTransformer(a.model,device='cpu',trust_remote_code=False,local_files_only=not a.allow_download)
    vectors=model.encode(list(docs.values()),normalize_embeddings=True,show_progress_bar=True)
    vs={m:_unit(v) for m,v in zip(docs,vectors)}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    # Build in temporary directory; publish index last. Stop running Streamlit during rebuild.
    with tempfile.TemporaryDirectory(dir=a.output.parent) as tmp:
        tmp=Path(tmp);model.save(str(tmp/'encoder'))
        idx={'revision':REVISION,'model':a.model,'fingerprint':fingerprint(docs),'prefix':PREFIX,'dimension':len(next(iter(vs.values()))),'vectors':vs}
        (tmp/'index.json').write_text(json.dumps(idx,ensure_ascii=False),encoding='utf8')
        a.output.mkdir(parents=True,exist_ok=True)
        (a.output/'index.json').unlink(missing_ok=True)
        if (a.output/'encoder').exists(): shutil.rmtree(a.output/'encoder')
        shutil.move(str(tmp/'encoder'),str(a.output/'encoder')); shutil.move(str(tmp/'index.json'),str(a.output/'index.json'))
    print('Built local embedding index:',a.output,'documents:',len(docs),'dimension:',idx['dimension'])
if __name__=='__main__': main()
