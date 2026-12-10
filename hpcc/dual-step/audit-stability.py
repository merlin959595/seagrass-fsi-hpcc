#!/usr/bin/env python3
"""Measure fixed trailing windows of the accepted production trajectory."""
import argparse
import csv
from decimal import Decimal as D
import json
from pathlib import Path
import statistics
import subprocess
import sys

def mean_range(rows, split):
    first, last = rows[:split], rows[split:]
    values = list(zip(*rows))
    return {"samples":len(rows),"mean":[statistics.fmean(x) for x in values],
            "range":[max(x)-min(x) for x in values],
            "half_mean_change":[statistics.fmean(y)-statistics.fmean(x)
                                for x,y in zip(zip(*first),zip(*last))]}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("controller",type=Path)
    parser.add_argument("last_stage",type=int)
    args=parser.parse_args()
    control=args.controller.resolve()
    marker=json.loads((control/f"stage-{args.last_stage}-pass.json").read_text(),parse_float=D)
    end=marker["time_s"]
    root=control.parent
    history=subprocess.check_output([sys.executable,"-B",str(control/"three-day.py"),
                                     str(args.last_stage+1),"archives"],text=True)
    cases={Path(line).resolve() for line in history.splitlines() if line.strip().startswith("/")}
    cases.add(Path(marker["path"]).resolve())
    tip, force, errors = {}, {}, []
    dt=D("0.000125")
    for table in sorted(root.glob("*/trial-*-tip.csv")):
        with table.open() as stream:
            for row in csv.DictReader(stream):
                t=D(row["time_s"])
                if not end-D("0.5")<=t<=end:
                    continue
                case=row["source"]
                if (root/case).resolve() not in cases or int(row["node_count"])!=105:
                    continue
                xyz=tuple(float(row[f"ntip_mean_d{a}_m"]) for a in "xyz")
                if t in tip and tip[t]!=xyz:
                    raise ValueError(f"conflicting tip time {t}")
                tip[t]=xyz
    for case in sorted(cases):
        result=case/"FSI_SEGMENT_RESULT.json"
        if not result.exists(): continue
        packet=json.loads(result.read_text(),parse_float=D)
        if packet.get("status")!="FSI_LONG_SEGMENT_PASS" or "parent_time_s" not in packet:
            continue
        start, finish = packet["parent_time_s"], packet["final_time_s"]
        if finish<end-D("0.5") or finish>end:
            continue
        n=packet["accepted_windows"]
        if finish-start!=n*dt or packet["participant_exit_codes"]!={"fluid":0,"solid":0}:
            errors.append(f"{case.name}: inconsistent acceptance")
            continue
        run=case/"runs/hpcc-implicit-002"
        logs=(run/"fluid/precice-Fluid-iterations.log",run/"solid/precice-Solid-iterations.log")
        if any(not p.is_file() for p in logs):
            errors.append(f"{case.name}: missing iteration log")
            continue
        for path in logs:
            seen=[int(cols[0]) for line in path.read_text().splitlines()
                  if len(cols:=line.split())>=4 and cols[0].isdigit() and cols[3]=="1"]
            if seen!=list(range(1,n+1)):
                raise ValueError(f"noncontiguous paired acceptance: {path}")
        watch=run/"solid/precice-Solid-watchintegral-Interface-Integral.log"
        if not watch.is_file():
            errors.append(f"{case.name}: missing force file")
            continue
        lines=watch.read_text().splitlines()
        if lines[0].split()[:4]!=["Time","Force0","Force1","Force2"]:
            raise ValueError(f"unknown force schema: {watch}")
        stage={}
        for line in lines[1:]:
            if not (cols:=line.split()): continue
            rel=D(cols[0])
            if rel==0: continue
            if rel in stage: raise ValueError(f"duplicate accepted force time {rel} in {watch}")
            stage[rel]=tuple(map(float,cols[1:4]))
        if set(stage)!={dt*i for i in range(1,n+1)}:
            errors.append(f"{case.name}: incomplete force windows")
            continue
        for rel, xyz in stage.items():
            if start+rel in force: raise ValueError(f"overlap {case.name} at {start+rel}")
            force[start+rel]=xyz
    summary={"accepted_through_s":str(end),"coverage_errors":errors,"windows":{}}
    for span in (D(".25"),D(".5")):
        metrics={}
        for name, series, stride in (("tip_m",tip,D(".00125")),("force_N",force,dt)):
            expected=[end-span+i*stride for i in range(1,int(span/stride)+1)]
            used=[series[t] for t in expected if t in series]
            metrics[name]=mean_range(used,len(used)//2) if len(used)>=2 else {"samples":len(used)}
            metrics[name]["expected"]=len(expected)
            metrics[name]["complete_grid"]=len(used)==len(expected)
        summary["windows"][str(span)]=metrics
    parser_window = D(".5")
    core = {
        "tip_x_m": {t: v[0] for t,v in tip.items() if end-parser_window < t <= end},
        "tip_z_m": {t: v[2] for t,v in tip.items() if end-parser_window < t <= end},
        "drag_N": {t: v[0] for t,v in force.items() if end-parser_window < t <= end}
    }
    if summary["windows"]["0.5"]["tip_m"]["complete_grid"] and summary["windows"]["0.5"]["force_N"]["complete_grid"]:
        sampling = {}
        for step in map(D, ("0.005", "0.01", "0.025", "0.05", "0.0625")):
            entry = {}
            for name, table in core.items():
                reference = list(table.values())
                sample = [v for t,v in table.items() if t % step == 0]
                if not sample: continue
                peak, mean = max(map(abs,reference)), statistics.fmean(reference)
                entry[name] = {"samples":len(sample),
                               "peak_absolute_value_error_pct":100*abs(max(map(abs,sample))-peak)/peak,
                               "mean_error_pct":100*abs(statistics.fmean(sample)-mean)/abs(mean)}
            sampling[str(step)] = entry
        summary["late_0_5s_global_clock_decimation"] = sampling
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
