"""Install only the listed V6.5.3 files with original-hash checking and backups."""
from pathlib import Path
from datetime import datetime
import argparse,hashlib,json,shutil,os,tempfile
HERE=Path(__file__).resolve().parent

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def atomic_copy(src,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.chatbi653-',dir=dest.parent)
    os.close(fd)
    try:
        shutil.copy2(src,tmp);os.replace(tmp,dest)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project',required=True);p.add_argument('--dry-run',action='store_true');a=p.parse_args()
    root=Path(a.project).expanduser().resolve()
    if not (root/'src').is_dir() or not (root/'app_agent_lab.py').is_file():p.error('Not a ChatBI project root')
    manifest=json.loads((HERE/'patch_manifest.json').read_text(encoding='utf-8'))
    changes=[]
    for rec in manifest['files']:
        rel=Path(rec['path']);src=HERE/rel;dest=root/rel
        if not src.is_file() or sha(src)!=rec['sha256']:p.error(f'Package checksum mismatch: {rel}')
        if dest.exists() and not dest.is_file():p.error(f'Target not a file: {rel}')
        current=sha(dest) if dest.exists() else None
        if current==rec['sha256']:print('UNCHANGED',rel);continue
        if rec['base_sha256'] is not None and current!=rec['base_sha256']:
            p.error(f'Baseline differs from supplied V6.5.2 source: {rel}. No files changed. Review before manual merge.')
        changes.append((src,dest,rel,current is not None));print('UPDATE' if current else 'ADD',rel)
    if a.dry_run or not changes:print('Dry run: no files changed.' if a.dry_run else 'Already installed.');return
    backup=root/('backup_v653_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    backup.mkdir(parents=False,exist_ok=False)
    # Back up all existing files before any replacement.
    for _,dest,rel,exists in changes:
        if exists:
            b=backup/rel;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,b)
    (backup/'installation.json').write_text(json.dumps({'files':[{'path':str(rel),'existed':exists} for _,_,rel,exists in changes]},ensure_ascii=False,indent=2),encoding='utf-8')
    done=[]
    try:
        for src,dest,rel,exists in changes:
            atomic_copy(src,dest);done.append((dest,rel,exists))
    except Exception:
        for dest,rel,exists in reversed(done):
            if exists:atomic_copy(backup/rel,dest)
            elif dest.exists():dest.unlink()
        raise
    print('Installed V6.5.3. Backup:',backup)
    print('Original data, .env, logs and benchmark outputs are not changed.')
if __name__=='__main__':main()
