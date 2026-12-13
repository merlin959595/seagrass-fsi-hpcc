"""Generate a private review bundle for new sessions and restarts. Never edit a source."""
import argparse, json, re, shutil, struct
from pathlib import Path
from schedule import D, generate, us
from storage import sha
from collect import need

def verify_parent(case, start, ranks, step):
    # Call in the compute allocation after checking the controller's pass marker.
    index=set()
    for rank in range(ranks):
        folder=case/f'fluid/processor{rank}'
        matches=[p for p in folder.iterdir() if re.fullmatch(r'[0-9]+(?:[.][0-9]+)?',p.name) and D(p.name)==D(start)]
        need(len(matches)==1,'Missing or ambiguous start')
        data=matches[0]
        for name in ('U','p','phi','k','omega','nut','Uf','meshPhi','pointDisplacement','cellDisplacement','polyMesh/points','uniform/time'):
            options=[p for p in (data/name,data/(name+'.gz')) if p.is_file() and p.stat().st_size>0]
            need(len(options)==1,f'Invalid {data/name}')
        import gzip
        path=data/'uniform/time'
        text=path.read_text() if path.exists() else gzip.decompress((data/'uniform/time.gz').read_bytes()).decode()
        need(abs(D(re.search(r'\bvalue\s+([^;]+);',text)[1])-D(start))<D('1e-10'),'Restart time')
        index.add(int(re.search(r'\bindex\s+([0-9]+);',text)[1]))
    need(index=={us(start)//us(step)},'OpenFOAM timeIndex phase mismatch. Do not renumber old time levels.')
    with (case/'solid/kinematic_state.bin').open('rb') as stream:
        sig,n,d,e,t=struct.unpack('<8sQQQd',stream.read(40))
    need(sig.rstrip(b'\0')==b'SGHHT02' and min(n,d,e)>0 and abs(t-float(start))<1e-10,'Structural time')
    for path in ['solid/seagrass.rout','restart_reference/Solid-Mesh.coords']:
        need((case/path).stat().st_size>0,path)

def controls(text,meta):
    head,sep,rest=text.partition('functions')
    need(sep and re.search(r'\bapplication\s+pimpleFoam\s*;',head),'Requires physical pimpleFoam template')
    need(re.search(r'\badjustTimeStep\s+(no|false|off)\s*;',head),'Fixed time step only')
    need(us(re.search(r'\bdeltaT\s+([^;]+);',head)[1])==meta['dt_us'],'Time step mismatch')
    for key,value in [('writeFormat','binary'),('writeCompression','off')]:
        head,n=re.subn(r'\b'+key+r'\s+[^;]+;',key+' '+value+';',head)
        if not n: head+=key+' '+value+';\n'
        need(n<2,'Ambiguous write control')
    # Keep native restart writeInterval and purgeWrite unchanged.
    need('scienceFunctions' not in rest and 'scienceProbes' not in rest,'Already configured')
    for key,kind in [('researchPlanes','surfaces'),('bedStress','wallShearStress')]:
        match=re.search(r'\b'+key+r'\s*\{',rest)
        if match:
            level=1;end=match.end()
            while level and end<len(rest):
                level+=(rest[end]=='{')-(rest[end]=='}');end+=1
            need(level==0 and re.search(r'type\s+'+kind+r'\s*;',rest[match.end():end]),key)
            rest=rest[:match.start()]+rest[end:]
    # Evaluate only after the adapter has had a chance to restore rejected trials.
    # Numerical acceptance and duplicate checks are still required by collect.py.
    begin,end=rest.find('{'),rest.rfind('}')
    need(0<=begin<end and rest[:end].count('{')==1+rest[:end].count('}'),'Functions body')
    need(not rest[end+1:].strip(' ;\r\n\t'),'Unexpected data after functions block')
    return head+sep+rest[:end]+'\n    #include "scienceFunctions"\n'+rest[end:]

def stage(case,mesh,blades,start,windows,out,parent,ranks):
    control=case/'fluid/system/controlDict'
    deck=case/'solid/seagrass.inp'
    xml=case/'precice-config.xml'
    step=re.search(r'<time-window-size\s+value="([^"]+)"',xml.read_text())[1]
    need(us(re.search(r'(?im)^\*DYNAMIC[^\n]*\n\s*([^,]+),',deck.read_text())[1])==us(step),'CCX time step mismatch')
    need(us(re.search(r'<max-time\s+value="([^"]+)"',xml.read_text())[1])==windows*us(step),'Window count mismatch')
    need(us(re.search(r'\bendTime\s+([^;]+);',control.read_text())[1])==us(start)+windows*us(step),'Fluid target mismatch')
    if us(start):
        need(parent is not None and ranks>0,'Require qualified restart')
        verify_parent(parent,start,ranks,step)
    else: need(parent is None,'Cold start cannot inherit a deformed checkpoint')
    generate(mesh,blades,start,step,windows,out)
    meta=json.loads((out/'policy.json').read_text())
    before=out/'before'; before.mkdir()
    hashes={}
    for file in (control,deck,xml):
        backup=before/file.name;shutil.copy2(file,backup)
        hashes[file.name]=sha(backup);need(sha(file)==hashes[file.name],'Source changed')
    (before/'sha256.json').write_text(json.dumps(hashes,indent=2))
    path=out/'review/fluid/system';path.mkdir(parents=True)
    (path/'controlDict').write_text(controls(control.read_text(),meta))
    shutil.copy2(out/'scienceFunctions',path/'scienceFunctions')
    # CCX FILE and PRINT frequencies may interact. Do not turn on full per-increment FRD.
    # Require an accepted-iteration adapter output path for lightweight nodal samples.
    (out/'REVIEW_REQUIRED.json').write_text(json.dumps(dict(
        enabled_for_solver=False,required=['native timeIndex alignment','paired restart readback',
        'per-window structural material samples and per-blade force export',
        'full stress and displacement at global volume times','native rollback audit',
        'copy science before purgeWrite','quota and retention check']),indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('case',type=Path);p.add_argument('mesh',type=Path)
    p.add_argument('blades',type=int,choices=[1,6]);p.add_argument('start')
    p.add_argument('windows',type=int);p.add_argument('out',type=Path)
    p.add_argument('--parent',type=Path);p.add_argument('--ranks',type=int,default=8)
    stage(**vars(p.parse_args()))
