"""Append-only archival of finalized snapshots. Never unlink or change the source."""
import gzip, hashlib, json, os, shutil, subprocess, tempfile
from pathlib import Path

def sha(path, compressed=False):
    h=hashlib.sha256()
    with (gzip.open if compressed else open)(path,'rb') as f:
        for data in iter(lambda:f.read(1048576),b''): h.update(data)
    return h.hexdigest()

def capacity(roots):
    result={}
    for root in roots:
        fields=subprocess.check_output(['df','-B1','--output=size,avail,iavail',str(root)],text=True).splitlines()[-1].split()
        result[str(root)]=dict(zip(('size','avail','iavail'),map(int,fields)))
    return result

def require_capacity(root, required, reserved, min_inodes):
    c=capacity([root])[str(root)]
    if min(required,reserved,min_inodes)<0 or c['avail']<=required+reserved or c['iavail']<=min_inodes:
        raise RuntimeError(f'Insufficient space or inodes {root} {c}')
    return c

def archive(source,manifest,dest,pool):
    """Require a closed file list with SHA-256. Only link immutable, verified archive objects."""
    source=source.resolve(strict=True)
    if not manifest or dest.exists() or dest.is_symlink(): raise ValueError('Need new destination and finalized manifest')
    pool.mkdir(exist_ok=True,parents=True)
    if dest.parent.stat().st_dev!=pool.stat().st_dev: raise ValueError('Pool and archive must share a filesystem')
    stage=Path(tempfile.mkdtemp(dir=dest.parent,prefix='.pending-'))
    for name,digest in manifest.items():
        path=source/name
        if not path.is_file() or path.is_symlink() or path.resolve()!=path or source not in path.parents or '..' in Path(name).parts or Path(name).is_absolute():
            raise ValueError(name)
        if sha(path)!=digest: raise ValueError(name)
        blob=pool/(digest+'.gz')
        if not blob.exists():
            with tempfile.NamedTemporaryFile(dir=pool) as tmp:
                with gzip.GzipFile(filename='',mode='wb',fileobj=tmp,mtime=0,compresslevel=6) as stream, path.open('rb') as inp:
                    shutil.copyfileobj(inp,stream,1048576)
                tmp.flush()
                if sha(tmp.name,True)!=digest: raise ValueError('Source changed')
                os.chmod(tmp.name,0o444)
                try: os.link(tmp.name,blob)
                except FileExistsError: pass
        if blob.is_symlink() or blob.stat().st_mode&0o222 or sha(blob,True)!=digest: raise ValueError('Unverified pool object')
        out=stage/(name+'.gz');out.parent.mkdir(exist_ok=True,parents=True)
        os.link(blob,out)
    (stage/'VERIFIED.json').write_text(json.dumps(manifest,sort_keys=True))
    stage.rename(dest)

def link_history(archive_dir,link):
    archive_dir=archive_dir.resolve(strict=True)
    manifest=json.loads((archive_dir/'VERIFIED.json').read_text())
    if not manifest: raise ValueError('Empty archive')
    for file,digest in manifest.items():
        path=archive_dir/(file+'.gz')
        if archive_dir not in path.resolve().parents or sha(path,True)!=digest: raise ValueError(file)
    link.symlink_to(archive_dir,target_is_directory=True)

def restart_pair(receipts,root):
    """Publish a rolling index only. Retired checkpoints and dependencies are never deleted."""
    valid=[]
    for r in receipts:
        if r.get('verified') is not True or r.get('native_mesh_ok') is not True or r.get('exit_codes')!={'fluid':0,'solid':0}: continue
        if not r.get('files') or not all(sha(Path(p))==h for p,h in r['files'].items()): raise ValueError('Checkpoint hash mismatch')
        valid.append(r)
    valid.sort(key=lambda r:r['time_us'])
    if len({r['time_us'] for r in valid})!=len(valid): raise ValueError('Conflicting checkpoints')
    if len(valid)<2: raise ValueError('Keep original mechanism until two complete restart receipts exist')
    path=root/'latest-two.json'
    if path.exists() and json.loads(path.read_text())[-1]['time_us']>valid[-1]['time_us']: raise ValueError('Time regression')
    with tempfile.NamedTemporaryFile('w',dir=root,delete=False) as f:
        json.dump(valid[-2:],f)
    os.replace(f.name,path)

def link_closed_times(source, dest, anchors, start_us, dt_us, ranks, dependencies):
    """Stage only closed OpenFOAM history, before placing private restart copies.

    anchors are the controller's hash-verified archive roots, mounted read-only.
    dependencies lists all times needed by the particular solver's restart.
    No links are allowed to the current time, previous layer, or mutable roots.
    """
    import re
    from schedule import us
    if not anchors or dt_us<=0 or ranks<=0 or start_us not in dependencies:
        raise ValueError('Need verified mounts and declared restart dependencies')
    source=Path(source).resolve(strict=True)
    roots={Path(p).resolve(strict=True) for p in anchors}
    dest=Path(dest)
    if dest.exists() or dest.is_symlink() or any(r==dest.resolve() or r in dest.resolve().parents for r in roots|{source}):
        raise ValueError('Require fresh independent staging path')
    if any(not r.is_dir() or not os.statvfs(r).f_flag & os.ST_RDONLY for r in roots):
        raise ValueError('Archive must be mounted read-only')
    times={}; links=[]
    for rank in range(ranks):
        name=f'processor{rank}'
        for p in (source/name).iterdir():
            if not re.fullmatch(r'[0-9]+(?:[.][0-9]+)?',p.name): continue
            t=us(p.name)
            if t==0 or t>=start_us-dt_us or t in dependencies: continue
            if t in times and (times[t][0]!=p.name or rank in times[t][1]): raise ValueError('Ambiguous time')
            times.setdefault(t,(p.name,set()))[1].add(rank)
            target=p.resolve(strict=True)
            if not target.is_dir() or not any(r in target.parents for r in roots) or not os.statvfs(target).f_flag & os.ST_RDONLY:
                raise ValueError('Unprotected time directory')
            links.append((name,p.name,target))
    if not times or any(len(s)!=ranks for key,s in times.values()): raise ValueError('Incomplete rank coverage')
    dest.mkdir()
    for rank in range(ranks): (dest/f'processor{rank}').mkdir()
    for name,t,target in links:
        (dest/name/t).symlink_to(target,target_is_directory=True)
    return len(links)
