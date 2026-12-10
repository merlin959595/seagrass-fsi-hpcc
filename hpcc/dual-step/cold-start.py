#!/usr/bin/env python3
"""Run an isolated, native t=0 time-step qualification; retain every raw output."""
import argparse
import csv
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import time

D = Decimal
SOURCE = Path.home() / "hpcc-fsi/g1-rout10-job-90739/candidate-10/runs/hpcc-implicit-002"
CCX = Path.home() / "hpcc-fsi/seagrass-implicit-20261111/scripts/native/bin/ccx_preCICE_persistent_v2"

def replace(text, pattern, value):
    text, n = re.subn(pattern, value, text, flags=re.M)
    if n != 1:
        raise ValueError(f"expected one entry, found {n}: {pattern}")
    return text

def csv_write(path, header, rows):
    with path.open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)

def data_rows(path, n, elapsed):
    out = {}
    for line in path.read_text().splitlines():
        cols = line.split()
        if len(cols) >= 4 and all(x.isdigit() for x in cols[:4]):
            win, _, loops, accepted = map(int, cols[:4])
            if win in out or accepted != 1 or loops <= 0:
                raise ValueError(f"invalid window: {path}: {line}")
            out[win] = loops
    if set(out) != set(range(1, n + 1)):
        raise ValueError(f"{path}: incomplete acceptance table for {elapsed}: {out}")
    return out

def watch(path):
    rows = {}
    lines = path.read_text().splitlines()
    if lines[0].split()[:4] != ["Time", "Force0", "Force1", "Force2"]:
        raise ValueError("unexpected force columns")
    for line in lines[1:]:
        cols = line.split()
        if not cols:
            continue
        t = D(cols[0])
        xyz = list(map(float, cols[1:4]))
        if t in rows or len(xyz) != 3 or not all(map(math.isfinite, xyz)):
            raise ValueError(f"ambiguous force row: {line}")
        rows[t] = xyz
    return rows

def tip_blocks(path):
    blocks = {}
    current = None
    for line in path.read_text().splitlines():
        match = re.search(r"displacements .* for set NTIP and time\s+(\S+)", line, re.I)
        if match:
            current = D(match[1])
            if current in blocks:
                raise ValueError("duplicate NTIP block")
            blocks[current] = {}
            continue
        if current is None or not line.strip():
            continue
        parts = line.split()
        if len(parts) != 4 or not parts[0].isdigit():
            current = None
            continue
        node, xyz = int(parts[0]), tuple(map(float, parts[1:]))
        if node in blocks[current] or not all(map(math.isfinite, xyz)):
            raise ValueError("duplicate or nonfinite NTIP record")
        blocks[current][node] = xyz
    return blocks

def measurements(fluid, solid, root, dt, n):
    a = data_rows(fluid / "precice-Fluid-iterations.log", n, dt*n)
    b = data_rows(solid / "precice-Solid-iterations.log", n, dt*n)
    if a != b:
        raise ValueError("participants disagree on accepted windows")
    tip = tip_blocks(solid / "seagrass.dat")
    force = watch(solid / "precice-Solid-watchintegral-Interface-Integral.log")
    times = [dt*i for i in range(1, n+1)]
    if set(tip) != set(times) or set(force) - {D(0)} != set(times):
        raise ValueError(f"monitor time coverage tip={list(tip)}, force={list(force)}")
    ids = set(tip[times[0]])
    if len(ids) != 105 or any(set(bundle) != ids for bundle in tip.values()):
        raise ValueError("NTIP node definition changed")
    cfg = root / "configuration"
    cvs = root / "scientific/monitoring"
    cvs.mkdir(parents=True)
    csv_write(cvs / "tip-displacement.csv", ["blade_id","time_s","dx_m","dy_m","dz_m"],
              [(1,t,*(sum(tip[t][node][j] for node in ids)/len(ids) for j in range(3))) for t in times])
    csv_write(cvs / "tip-node-displacement.csv", ["blade_id","time_s","node_id","dx_m","dy_m","dz_m"],
              [(1,t,node,*tip[t][node]) for t in times for node in sorted(ids)])
    csv_write(cvs / "hydrodynamic-force.csv", ["blade_id","time_s","Fx_N","Fy_N","Fz_N"],
              [(1,t,*force[t]) for t in times])
    (cfg / "ntip-node-ids.json").write_text(json.dumps(sorted(ids))+"\n")
    return max(a.values())

def guarded_solver_pair(root, fluid, solid, co_limit):
    log_paths = [root / "diagnostics/fluid.log", root / "diagnostics/solid.log"]
    commands = [["mpirun","--oversubscribe","-np","8","--bind-to","none","pimpleFoam",
                 "-fileHandler","uncollated","-parallel"],
                [str(CCX),"-i","seagrass","-precice-participant","Solid"]]
    env = dict(os.environ, OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    (root / "configuration/commands.json").write_text(json.dumps(commands,indent=2)+"\n")
    jobs = []
    try:
        for cmd, directory, log in zip(commands, (fluid, solid), log_paths):
            with log.open("xb") as stream:
                jobs.append(sp.Popen(["/usr/bin/time","-v",*cmd],cwd=directory,env=env,
                                     stdout=stream,stderr=sp.STDOUT,start_new_session=True))
        with log_paths[0].open() as log:
            while True:
                for line in log:
                    found = re.match(r"^(Mesh )?Courant Number .* max:\s*([\d.eE+-]+)", line)
                    if found and float(found[2]) > (0.5 if found[1] else co_limit):
                        raise RuntimeError("Courant gate: "+line.strip())
                codes = [job.poll() for job in jobs]
                if any(code not in (None, 0) for code in codes):
                    raise RuntimeError(f"solver failure: {codes}")
                if codes == [0,0]:
                    break
                time.sleep(1)
    finally:
        for job in jobs:
            if job.poll() is None:
                os.killpg(job.pid, signal.SIGTERM)
        for job in jobs:
            job.wait(timeout=20)
    log = log_paths[0].read_text()
    co,meshco = [],[]
    for match in re.finditer(r"^(Mesh )?Courant Number .* max:\s*([\d.eE+-]+)",log,re.M):
        (meshco if match[1] else co).append(float(match[2]))
    if not co or not meshco or max(co)>co_limit or max(meshco)>0.5:
        raise RuntimeError("missing Courant diagnostics or limit exceeded")
    return max(co), max(meshco)

def main():
    args = argparse.ArgumentParser()
    args.add_argument("--windows",type=int,default=4)
    args.add_argument("--dt",type=D,default=D("0.00125"))
    opt = args.parse_args()
    if not (1 <= opt.windows <= 20 and opt.dt in (D("0.00125"),D("0.000125"))):
        args.error("qualification windows 1 through 20 with an approved step")
    if not os.environ.get("SLURM_JOB_ID"):
        args.error("submit via Slurm")
    equal_times = str(opt.dt * opt.windows)
    root = Path(__file__).resolve().parent
    for path in ("configuration", "diagnostics"):
        (root / path).mkdir(exist_ok=True)
    work = root / ("working-"+os.environ["SLURM_JOB_ID"])
    work.mkdir()
    fluid,solid = work/"fluid",work/"solid"
    for path in (fluid,solid): path.mkdir()
    for item in ("0","constant","system"):
        shutil.copytree(SOURCE/"fluid"/item,fluid/item)
    for rank in range(8):
        p = Path(f"processor{rank}")
        for name in ("0","constant"):
            shutil.copytree(SOURCE/"fluid"/p/name,fluid/p/name)
    shutil.copytree(SOURCE/"solid/mesh",solid/"mesh")
    changes = [
        (SOURCE/"fluid/system/controlDict",fluid/"system/controlDict",[
          (r"(?<!\w)endTime\s+0\.00125\s*;",f"endTime {equal_times};"),
          (r"\bdeltaT\s+0\.000125\s*;",f"deltaT {opt.dt};"),
          (r"\bmaxCo\s+0\.5\s*;", "maxCo 2.5;" if opt.dt==D("0.00125") else "maxCo 0.5;")]),
        (SOURCE/"precice-config.xml",work/"precice-config.xml",[
          (r'time-window-size value="0\.000125"',f'time-window-size value="{opt.dt}"'),
          (r'max-time value="0\.00125"',f'max-time value="{equal_times}"')]),
        (SOURCE/"solid/seagrass.inp",solid/"seagrass.inp",[
          (r"(?<=\n)0\.000125,\s*0\.00125\s*(?=\n)",f"{opt.dt}, {equal_times}")])]
    records = {}
    for source,dest,rules in changes:
        before = source.read_text()
        after = before
        for pattern,value in rules:
            after = replace(after,pattern,value)
        if dest.name == "seagrass.inp":
            after,n = re.subn(r"^(\*(?:NODE|EL) (?:PRINT|FILE)[^\n]*FREQUENCY=)10$",
                              r"\g<1>1",after,flags=re.M|re.I)
            if n != 5 or re.search(r"^\*RESTART,READ",after,re.M|re.I):
                raise ValueError("unexpected output cards or restart command in cold deck")
        if dest.name == "controlDict":
            # Dense native fields for this isolated 4-window sampling reference only.
            after,n = re.subn(r"(\bwriteInterval\s+)10(?=\s*;)",r"\g<1>1",after)
            if n == 0 or "startFrom startTime" not in after or "startTime 0;" not in after:
                raise ValueError("unexpected cold controlDict")
        dest.write_text(after)
        records[str(dest.relative_to(work))] = [hashlib.sha256(s.encode()).hexdigest() for s in (before,after)]
    shutil.copy2(SOURCE/"solid/config.yml",solid/"config.yml")
    if "internalField uniform (0.16 0 0);" not in (fluid/"0/U").read_text():
        raise ValueError("unexpected source inlet/initial condition")
    (root/"configuration/input-copy.json").write_text(json.dumps({"source":str(SOURCE),"hashes":records},indent=2)+"\n")
    for role in ("Fluid","Solid"):
        sp.run(["precice-config-validate",str(work/"precice-config.xml"),role],cwd=work,check=True)
    print(f"NATIVE_COLD_START dt={opt.dt} start=0 end={equal_times} work={work}",flush=True)
    co_limit = 2.5 if opt.dt == D("0.00125") else 0.5
    co,meshco=guarded_solver_pair(root,fluid,solid,co_limit)
    with (root/"diagnostics/checkMesh-final.log").open("x") as log:
        sp.run(["mpirun","--oversubscribe","-np","8","--bind-to","none","checkMesh","-parallel",
                "-fileHandler","uncollated","-latestTime","-allGeometry","-allTopology","-meshQuality"],
               cwd=fluid,stdout=log,stderr=sp.STDOUT,check=True)
    text = (root/"diagnostics/checkMesh-final.log").read_text()
    mo = re.search(r"orthogonality Max:\s*([\d.eE+-]+)",text)
    sk = re.search(r"Max skewness\s*=\s*([\d.eE+-]+)",text)
    if not mo or not sk or float(mo[1])>=65 or float(sk[1])>=4 or "Mesh OK." not in text:
        raise RuntimeError("strict final mesh gate failed")
    for rank in range(8):
        fields = fluid / f"processor{rank}" / format(D(equal_times).normalize(),"f")
        for name in ("U","p","phi","pointDisplacement","polyMesh/points","uniform/time"):
            if not any(x.is_file() for x in (fields/name, fields/(name+".gz"))):
                raise RuntimeError(f"missing final field {fields/name}")
    for f in ("seagrass.rout","kinematic_state.bin"):
        if (solid/f).stat().st_size == 0:
            raise RuntimeError(f"missing structural state {f}")
    niter=measurements(fluid,solid,root,opt.dt,opt.windows)
    result={"status":"COLD_QUALIFICATION_PASS","production_approved":False,
            "start_time_s":0,"end_time_s":equal_times,"dt_s":str(opt.dt),"windows":opt.windows,
            "max_iterations":niter,"max_Co":co,"max_MeshCo":meshco}
    draft=root/"diagnostics/qualification.pending"
    draft.write_text(json.dumps(result,indent=2)+"\n")
    draft.replace(root/"diagnostics/QUALIFICATION.json")
    print(json.dumps(result),flush=True)

if __name__ == "__main__":
    main()
