"""Build an exact, global, accepted-window schedule for either blade project."""
import argparse, csv, hashlib, json, shutil
from decimal import Decimal as D
from pathlib import Path

INTERVALS = dict(centerline=5000, slice=5000, bed=10000, volume=25000, checkpoint_target=50000)

def us(t):
    n = D(str(t))*1000000
    if not n.is_finite() or n != n.to_integral_value():
        raise ValueError(f'Non-integral microseconds {t}')
    return int(n)

def plan(start,dt,windows):
    start,dt=us(start),us(dt)
    if dt<=0 or start<0 or windows<1 or start%dt or any(t%dt for t in INTERVALS.values()):
        raise ValueError('Start and intervals must share the exact window grid. No rounding or interpolation.')
    for i in range(1, windows+1):
        t=start+i*dt
        yield dict(window=i, time_us=t, tip=1, force=1, probes=1, quality=1,
                   **{k:int(t%period==0) for k,period in INTERVALS.items()},
                   segment_restart=int(i==windows))

def blade_map(path):
    nodes={}; tip=set(); surface=set(); mode=''
    for line in path.read_text().splitlines():
        if line.startswith('*'):
            mode=line.upper()
        elif line.strip():
            v=[s.strip() for s in line.split(',') if s.strip()]
            if mode.startswith('*NODE,'):
                nodes[int(v[0])]=tuple(map(float,v[1:4]))
            elif 'NSET=NTIP' in mode:
                tip.update(map(int,v))
            elif 'NSET=NBLADEINTERFACE' in mode:
                surface.update(map(int,v))
    if len(tip)!=105 or not tip<=nodes.keys() or not surface<=nodes.keys():
        raise ValueError(f'Invalid material sets in {path}')
    cx,cy=(round(sum(nodes[i][j] for i in tip)/105,9) for j in (0,1))
    pairs={}
    for i,(x,y,z) in nodes.items():
        if abs(y-cy)<1e-9 and abs(abs(x-cx)-.0002)<1e-9:
            pair=pairs.setdefault(round(z,9),{})
            if (x>cx) in pair: raise ValueError('Duplicate centerline station')
            pair[x>cx]=i
    if sorted(pairs)!=[i/1000 for i in range(151)] or any(len(p)!=2 for p in pairs.values()):
        raise ValueError('Expected 151 opposite-wall pairs')
    return dict(tip=sorted(tip),interface=sorted(surface),
                pairs=[[pairs[z][False],pairs[z][True]] for z in sorted(pairs)],root_xy=[cx,cy],
                source_sha256=hashlib.sha256(path.read_bytes()).hexdigest())

def maps(mesh, blades):
    if blades not in (1,6): raise ValueError('One or six blades required')
    result={}; seen=set()
    for i in range(1,blades+1):
        record=blade_map(mesh/('blade.inp' if blades==1 else f'blade-{i}.inp'))
        ids=set(record['interface'])|set(record['tip'])
        if seen & ids or not record['interface']: raise ValueError('Overlapping or missing interface IDs')
        seen.update(ids)
        result[f'B{i}']=record
    return result

def native_functions(meta):
    # Temporary observations only. Index and physical time must be checked after rollback.
    dt=meta['dt_us']
    probes=' '.join('('+' '.join(map(str,p))+')' for p in meta['probe_xyz_m'])
    planes=sorted(set(v['root_xy'][1] for v in meta['materials'].values()))
    cuts='\n'.join(f'xz{i} {{ type cuttingPlane; planeType pointAndNormal; pointAndNormalDict {{ point (0 {y} 0); normal (0 1 0); }} interpolate true; }}' for i,y in enumerate(planes))
    for j,x in enumerate(sorted(set(v['root_xy'][0] for v in meta['materials'].values()))):
        cuts+=f'\nyz{j} {{ type cuttingPlane; planeType pointAndNormal; pointAndNormalDict {{ point ({x} 0 0); normal (1 0 0); }} interpolate true; }}'
    cuts+='\nxy { type cuttingPlane; planeType pointAndNormal; pointAndNormalDict { point (0 0 0.075); normal (0 0 1); } interpolate true; }'
    return f'''
scienceProbes
{{
 type probes; libs (sampling); writeControl timeStep; writeInterval 1;
 fields (U p k omega nut); fixedLocations true; probeLocations ({probes});
}}
scienceCuts
{{
 type surfaces; libs (sampling); writeControl timeStep; writeInterval {5000//dt};
 surfaceFormat vtk; fields (U p k omega nut); interpolationScheme cellPoint;
 surfaces ( {cuts} );
}}
scienceShear
{{
 type wallShearStress; libs (fieldFunctionObjects); patches (bed);
 executeControl timeStep; executeInterval {10000//dt}; writeControl none;
 useNamePrefix false; writeFields false;
}}
scienceBed
{{
 type surfaces; libs (sampling); writeControl timeStep; writeInterval {10000//dt};
 surfaceFormat vtk; fields (wallShearStress);
 surfaces ( bedOnly {{ type patch; patches (bed); interpolate false; }} );
}}
'''

def generate(mesh,blades,start,dt,windows,dest):
    schedule=list(plan(start,dt,windows))
    materials=maps(mesh,blades)
    probes=[[round(b['root_xy'][0]+.05,6),b['root_xy'][1],z]
            for b in materials.values() for z in (.002,.075,.175)]
    meta=dict(start_us=us(start),dt_us=us(dt),windows=windows,materials=materials,
              lineage_kind='isolated-dt1250-study' if us(dt)==1250 else 'prepared-case',
              probe_xyz_m=probes,fields=['U','p','k','omega','nut','phi','pointDisplacement','polyMesh/points'],
              intervals_us=INTERVALS,format='binary',compression='verified-gzip',native_compression='off',change_restart_frequency=False)
    # Emit the same material IDs used by collection. Sample 2 is a tip node.
    force_blade = {}
    displacement_sample = {}
    for blade, record in enumerate(materials.values(), 1):
        force_blade.update(dict.fromkeys(record['interface'], blade))
        for pair in record['pairs']:
            displacement_sample.update(dict.fromkeys(pair, 1))
    for record in materials.values():
        displacement_sample.update(dict.fromkeys(record['tip'], 2))
    dest.mkdir(parents=True,exist_ok=False)
    for name in ('diagnostics','science','checkpoints'):
        (dest/name).mkdir()
    with (dest/'solid-material.tsv').open('x') as stream:
        for node in sorted(force_blade.keys() | displacement_sample.keys()):
            print(node, force_blade.get(node, 0), displacement_sample.get(node, 0), file=stream)
    (dest/'policy.json').write_text(json.dumps(meta,indent=1)+'\n')
    with (dest/'schedule.csv').open('x') as f:
        w=csv.DictWriter(f,fieldnames=list(schedule[0]))
        w.writeheader(); w.writerows(schedule)
    (dest/'scienceFunctions').write_text(native_functions(meta))
    for name in ('schedule.py','collect.py','storage.py','native_probes.py','quota_watch.py','solid_observations.py','capture_volume.py'):
        shutil.copy2(Path(__file__).with_name(name),dest/name)
    # Use this job only on already populated private inputs. Never invoke a solver from the audit.
    (dest/'audit.sbatch').write_text("""#!/usr/bin/env bash
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --time=00:30:00
#SBATCH --mem=4G
#SBATCH --no-requeue
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
test -s policy.json
args=(--root "$HOME" --root "/data/icto/$USER")
args+=(--min-bytes "${SCIENCE_MIN_FREE_BYTES:-1073741824}")
args+=(--min-inodes "${SCIENCE_MIN_FREE_INODES:-10000}")
args+=(--log "diagnostics/capacity-${SLURM_JOB_ID}.jsonl")
exec python3 -B quota_watch.py "${args[@]}" -- python3 -B collect.py . "$1" "$2" "$3"
""")

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mesh',type=Path);p.add_argument('blades',type=int,choices=(1,6))
    p.add_argument('start');p.add_argument('dt');p.add_argument('windows',type=int)
    p.add_argument('dest',type=Path)
    generate(**vars(p.parse_args()))
