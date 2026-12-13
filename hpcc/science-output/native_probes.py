"""Read closed OpenFOAM probe logs. Match the first record after each dual acceptance."""
import math, re
from schedule import us

def read_probes(folder, xyz, start_us, dt_us, accepted):
    if not xyz or not accepted or list(sorted(accepted))!=list(range(1,len(accepted)+1)):
        raise ValueError('Need verified consecutive accepted windows and probe coordinates')
    times=[start_us+w*dt_us for w in sorted(accepted)]
    output={t:[dict(xyz=p) for p in xyz] for t in times}
    timeline=None
    for name in ('U','p','k','omega','nut'):
        cols=['Ux','Uy','Uz'] if name=='U' else [name]
        seq=[]; seen={}; positions=[]
        with (folder/name).open() as stream:
            for line in stream:
                line=line.strip()
                if not line: continue
                if line.startswith('#'):
                    m=re.fullmatch(r'#\s*Probe\s+(\d+)\s+\(([^)]+)\)',line)
                    if m:
                        if int(m[1])!=len(positions): raise ValueError('Probe index')
                        positions.append(list(map(float,m[2].split())))
                    continue
                parts=line.replace('(',' ').replace(')',' ').split()
                t=us(parts[0])
                if t==start_us and not seq: continue
                if t not in output or (seq and t<seq[-1]): raise ValueError('Out of order or unaccepted probe')
                values=list(map(float,parts[1:]))
                if len(values)!=len(xyz)*len(cols) or any(not math.isfinite(x) or abs(x)>=1e29 for x in values):
                    raise ValueError('Missing or invalid probe value')
                if t in seen and values!=seen[t]: raise ValueError('Conflicting rollback samples')
                seen[t]=values; seq.append(t)
        if positions!=xyz or list(seen)!=times: raise ValueError('Missing probe coordinates or times')
        if timeline is not None and timeline!=seq: raise ValueError('Inconsistent field rows')
        timeline=seq
        for t,values in seen.items():
            for j,p in enumerate(output[t]):
                p.update(zip(cols,values[j*len(cols):(j+1)*len(cols)]))
    return output
