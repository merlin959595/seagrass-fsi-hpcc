"""Accept one synchronized session from a private staging tree. Reject gaps and duplicates."""
from pathlib import Path
import json, math, os, sys, tempfile
from schedule import plan, us, D
from storage import sha, archive, require_capacity

def need(condition, desc):
    if not condition: raise ValueError(desc)

def records(path, names):
    with path.open() as stream:
        header=next(stream).split()
        need(header[:len(names)]==names, str(path))
        for line in stream:
            if line.strip(): yield line.split()

def accepted(case):
    logs=[]
    for who in ('Fluid','Solid'):
        path=case/who.lower()/f'precice-{who}-iterations.log'
        table={}
        for row in records(path,['TimeWindow','TotalIterations','Iterations','Convergence']):
            w,total,n,ok=map(int,row[:4])
            need(w==len(table)+1 and n>0 and ok==1 and total==table.get(w-1,(0,0))[0]+n,'Acceptance gap, duplicate or failure')
            table[w]=(total,n)
        logs.append(table)
    need(logs[0]==logs[1] and logs[0],'Participant mismatch')
    table=logs[0]; result={}
    conv=case/'solid/precice-Solid-convergence.log'
    with conv.open() as stream:
        header=next(stream).split()
        need(len(header)==4 and ':Force)' in header[2] and ':Displacement' in header[3],'Residual header')
        for row in stream:
            if not row.strip(): continue
            w,n,f,d=row.split();w,n=int(w),int(n)
            if w in table and n==table[w][1]:
                need(w not in result and all(0<=float(v)<=1e-5 for v in (f,d)),'Residual gate')
                result[w]=(n,float(f),float(d))
    need(result.keys()==table.keys(),'Missing convergence')
    return result

def forces(case,offset,step,n):
    path=case/'solid/precice-Solid-watchintegral-Interface-Integral.log'
    result={}
    for row in records(path,['Time','Force0','Force1','Force2']):
        t=us(row[0])
        if t==0: continue
        need(t==step*(len(result)+1),'Missing or duplicated native force')
        result[offset+t]=vector(row[1:4])
    need(len(result)==n,'Force count')
    return result

def vector(v):
    v=list(map(float,v))
    need(len(v)==3 and all(map(math.isfinite,v)),'Invalid vector')
    return v

def reduce_nodes(data,ids,mean=False):
    rows=[vector(data[str(i)]) for i in ids]
    return [math.fsum(col)/(len(rows) if mean else 1) for col in zip(*rows)]

def update(stats,k,x,dt):
    need(math.isfinite(x),k)
    weight,m,s=stats.get(k,[0,0.,0.])
    delta=x-m
    m+=delta*dt/(weight+dt)
    stats[k]=[weight+dt,m,s+dt*delta*(x-m)]

def update_velocity_covariance(stats, prefix, velocity, dt):
    # Weighted online central co-moments. The third slot in each scalar record
    # holds its central moment. Products retain their own accumulated weight.
    names = [f"{prefix}/U{axis}" for axis in "xyz"]
    old_means = [stats.get(name, (0, 0., 0.))[1] for name in names]
    for name, value in zip(names, velocity):
        update(stats, name, value, dt)
    for i, j, suffix in ((0, 1, "xy"), (0, 2, "xz"), (1, 2, "yz")):
        key = f"{prefix}/Ucov/{suffix}"
        weight, moment = stats.get(key, (0, 0.))
        moment += dt * (velocity[i] - old_means[i]) * (velocity[j] - stats[names[j]][1])
        stats[key] = [weight + dt, moment]


def consume(root,case,events,previous):
    meta=json.loads((root/'policy.json').read_text())
    a,h,n=map(meta.get,['start_us','dt_us','windows'])
    blades=meta['materials']
    binding={b:v['source_sha256'] for b,v in blades.items()}
    stats={}
    if previous!='-':
        prev=json.loads(Path(previous).read_text())
        need(prev['end_us']==a and prev['materials']==binding and prev['probes']==meta['probe_xyz_m'],'Restart history mismatch')
        need(prev.get('dt_us',h)==h,'Time-step studies require independent statistics histories')
        stats=prev['stats']
        if meta['probe_xyz_m']:
            need(prev.get('statistics_schema')==2 and prev.get('dt_us')==h,'Prior segment lacks compatible covariance state')
            for j in range(len(meta['probe_xyz_m'])):
                keys=[f'probe{j}/U{axis}' for axis in 'xyz']
                keys.extend(f'probe{j}/Ucov/{axes}' for axes in ('xy','xz','yz'))
                need(all(k in stats for k in keys) and len({stats[k][0] for k in keys})==1,
                     'Incomplete prior probe statistics')
    else: need(a==0,'Need verified previous statistics')
    ok=accepted(case)
    need(len(ok)==n,'Segment incomplete')
    native=None
    if meta['probe_xyz_m']:
        from native_probes import read_probes
        folders=list((case/'fluid/postProcessing/scienceProbes').glob('*/U'))
        need(len(folders)==1,'Require isolated native probe session')
        native=read_probes(folders[0].parent,meta['probe_xyz_m'],a,h,ok)
    force=forces(case,a,h,n) if len(blades)==1 else None
    solid_stream=case/'solid/science-solid.tsv'
    solid=None
    if solid_stream.is_file():
        from solid_observations import read_observations
        solid=read_observations(solid_stream,case,meta)
    target=root/'science'/f'{a}-{a+h*n}'
    need(not target.exists(),'Segment already published')
    staging=Path(tempfile.mkdtemp(prefix='.pending-',dir=root/'science'))
    schedule=plan(D(a)/1000000,D(h)/1000000,n)
    assets={}
    i=0
    with events.open() as raw,(staging/'windows.jsonl').open('x') as out:
        for line in raw:
            event=json.loads(line)
            if event.get('accepted') is not True: continue
            i+=1
            need(i<=n,'Extra accepted record')
            due=next(schedule); t=a+h*i
            need((event['time_us'],event['window'],event['iteration'])==(t,i,ok[i][0]),'Attempt mismatch')
            row=dict(time_us=t,window=i,convergence=ok[i],blades={},probes=event['probes'],quality=event['quality'],files={})
            q=row['quality']
            for k in ['Co','MeshCo_all','MeshCo_accepted','max_nonorth','internal_skew','boundary_skew','min_volume']:
                need(math.isfinite(q[k]) and q[k]>=0,k)
            co,mc=(5,2) if h==1250 else (.5,.5)
            need(q['Co']<=co and q['MeshCo_accepted']<=q['MeshCo_all']<=mc and q['max_nonorth']<65 and q['internal_skew']<4 and q['boundary_skew']<20 and q['min_volume']>0 and q['guard_pass'] is True,'Native guard failure')
            need(len(row['probes'])==len(meta['probe_xyz_m']),'Probe coverage')
            if native is not None: need(row['probes']==native[t],'Probe event disagrees with native accepted record')
            for j,p in enumerate(row['probes']):
                need(p['xyz']==meta['probe_xyz_m'][j],'Probe position')
                update_velocity_covariance(stats,f'probe{j}',vector(p[k] for k in ('Ux','Uy','Uz')),h)
                for k in ('p','k','omega','nut'): update(stats,f'probe{j}/{k}',float(p[k]),h)
            if solid is not None:
                observed=next(solid)
                need((observed['window'],observed['time_us'])==(i,t),'Solid observer time mismatch')
            else:
                observed=None
            for blade,m in blades.items():
                observed_blade=observed['blades'][blade] if observed else None
                tip=observed_blade['tip_m'] if observed_blade else reduce_nodes(event['absolute_u_m'],m['tip'],True)
                load=force[t] if force is not None else reduce_nodes(event['mapped_nodal_force_N'],m['interface'])
                item=dict(tip_m=tip,force_N=load)
                if observed_blade:
                    item['applied_mapped_load_N']=observed_blade['applied_force_N']
                if due['centerline']:
                    item['centerline_displacement_m']=(
                        observed_blade['centerline_displacement_m'] if observed_blade else
                        [reduce_nodes(event['absolute_u_m'],pair,True) for pair in m['pairs']])
                row['blades'][blade]=item
                for name,v in [('tip',tip),('force',load)]:
                    for axis,val in zip('xyz',v):update(stats,f'{blade}/{name}/{axis}',val,h)
            for kind in ('slice','bed','volume'):
                if not due[kind]: continue
                files=event['files'][kind]
                needed={'volume':meta['fields']+['solid_U','solid_S'],'slice':['U','p','k','omega','nut'],'bed':['wallShearStress']}[kind]
                need(set(needed)<=files.keys(),f'Incomplete {kind}')
                row['files'][kind]={}
                for field,parts in files.items():
                    need(parts,f'Missing {field}')
                    for part in parts:
                        src=(events.parent/part['path']).resolve(strict=True)
                        need(events.parent.resolve() in src.parents and part['time_us']==t and src.stat().st_size>0 and sha(src)==part['sha256'],'Bad asset')
                        name=src.relative_to(events.parent.resolve()).as_posix()
                        need(assets.setdefault(name,part['sha256'])==part['sha256'],'Changed source')
                        part['archive_path']='assets/'+name+'.gz'
                    row['files'][kind][field]=parts
            out.write(json.dumps(row,allow_nan=False)+'\n')
    need(i==n,'Missing accepted windows')
    if solid is not None: need(next(solid,None) is None,'Extra solid observations')
    (staging/'continuity.json').write_text(json.dumps(dict(statistics_schema=2,dt_us=h,end_us=a+n*h,materials=binding,probes=meta['probe_xyz_m'],stats=stats),allow_nan=False))
    if assets:
        # The solver owns native binary snapshots until their independent readback.
        total=sum((events.parent/name).stat().st_size for name in assets)
        require_capacity(root, total+total//50+8192*len(assets), 256*1024**2, 3*len(assets)+16)
        archive(events.parent,assets,staging/'assets',root/'archive-pool')
    staging.rename(target)
    return target

if __name__=='__main__':
    root,case,events,previous=sys.argv[1:]
    print(consume(Path(root),Path(case),Path(events),previous))
