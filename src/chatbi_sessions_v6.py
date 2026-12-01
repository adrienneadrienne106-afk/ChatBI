"""Local single-user conversation store. No credentials or connection objects."""
import json, sqlite3, uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

def now(): return datetime.now(timezone.utc).isoformat()
def dump(x):
    return json.dumps(x,ensure_ascii=False,default=lambda v: str(v) if isinstance(v,(Decimal,datetime)) else str(v),allow_nan=False)

class Store:
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.db() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY,title TEXT NOT NULL,updated TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS turns(id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,question TEXT NOT NULL,created TEXT NOT NULL,result TEXT);''')
    @contextmanager
    def db(self):
        c=sqlite3.connect(self.path,timeout=10); c.row_factory=sqlite3.Row
        try:
            c.execute('PRAGMA foreign_keys=ON'); yield c; c.commit()
        except Exception: c.rollback(); raise
        finally: c.close()
    def new(self):
        sid=uuid.uuid4().hex
        with self.db() as c: c.execute('INSERT INTO conversations VALUES(?,?,?)',(sid,'新建对话',now()))
        return sid
    def list(self,search=''):
        with self.db() as c:
            return [dict(r) for r in c.execute('''SELECT * FROM conversations s WHERE instr(lower(title),lower(?))>0 OR EXISTS(SELECT 1 FROM turns t WHERE t.session_id=s.id AND instr(lower(t.question),lower(?))>0) ORDER BY updated DESC''',(search,search))]
    def rename(self,sid,title):
        title=title.strip()[:80]
        if not title: raise ValueError('标题不能为空')
        with self.db() as c: c.execute('UPDATE conversations SET title=?,updated=? WHERE id=?',(title,now(),sid))
    def delete(self,sid):
        with self.db() as c: c.execute('DELETE FROM conversations WHERE id=?',(sid,))
    def begin(self,sid,q):
        tid=uuid.uuid4().hex
        with self.db() as c:
            first=c.execute('SELECT COUNT(*) FROM turns WHERE session_id=?',(sid,)).fetchone()[0]==0
            c.execute('INSERT INTO turns VALUES(?,?,?,?,NULL)',(tid,sid,q,now()))
            if first: c.execute("UPDATE conversations SET title=? WHERE id=? AND title='新建对话'",(q[:36],sid))
            c.execute('UPDATE conversations SET updated=? WHERE id=?',(now(),sid))
        return tid
    def finish(self,sid,tid,result):
        with self.db() as c:
            if c.execute('UPDATE turns SET result=? WHERE id=? AND session_id=? AND result IS NULL',(dump(result),tid,sid)).rowcount!=1: raise ValueError('会话不存在或已完成')
            c.execute('UPDATE conversations SET updated=? WHERE id=?',(now(),sid))
    def turns(self,sid):
        with self.db() as c:
            rows=c.execute('SELECT * FROM turns WHERE session_id=? ORDER BY rowid',(sid,)).fetchall()
        return [{**dict(r),'result':json.loads(r['result']) if r['result'] is not None else None} for r in rows]
