#!/usr/bin/env bash
# Read-only snapshot for the 150 mm single-blade formal Slurm chain.
set -eu
exec python3 -B - "$@" <<'PY'
import datetime
import json
import os
from pathlib import Path
from decimal import Decimal
import re
import subprocess
import sys

home = Path.home()
data = Path("/data/icto") / os.environ["USER"]
root = data / "seagrass-fsi558-runs.sNIpi9"
seed = root / "production-space-resume-21975.rnvP2U"
old = root / "production-space-resume-20775.wJe2qA"
archive = home / "HPCC-Probe-archive-20261207.yD6nhf"
environment = "hpcc-implicit-002"
dt = Decimal("0.000125")
if len(sys.argv) != 1:
    sys.exit("Usage: bash HPCC_STATUS.sh (no arguments)")

def command(*args):
    try:
        proc = subprocess.run(args, text=True, errors="replace", capture_output=True, timeout=8)
        return proc.returncode, (proc.stdout + proc.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 125, str(exc)

def print_command(*args):
    rc, out = command(*args)
    print(out or "(no output)", f"[exit={rc}]")
    return rc, out

def read_json(path):
    try:
        with path.open() as stream:
            return json.load(stream)
    except (OSError, ValueError):
        return {}

def read_tail(path, size=196608):
    try:
        with path.open("rb") as stream:
            end = stream.seek(0, 2)
            skip = max(0, end - size)
            stream.seek(skip)
            if skip:
                stream.readline()
            return stream.read(size).decode(errors="replace").splitlines()
    except OSError:
        return []

def evidence(path, pattern, limit=5):
    lines = [line.strip() for line in read_tail(path) if re.search(pattern, line, re.I)]
    if lines:
        try:
            mtime = datetime.datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")
        except OSError:
            mtime = "unavailable"
        print(f"{path} (mtime {mtime})")
        print("\n".join(lines[-limit:]))

def windows(path):
    rows = {}
    for line in read_tail(path):
        fields = line.split()
        if len(fields) >= 4 and all(value.isdigit() for value in fields[:4]):
            number, total, count, converged = map(int, fields[:4])
            rows[number] = (total, count, converged)
    return rows

def advance(path):
    matches = [match for line in read_tail(path)
               if (match := re.search(r"in advance: it (\d+) .*time-window (\d+), t ([\d.eE+-]+)", line))]
    return (int(matches[-1][1]), int(matches[-1][2]), Decimal(matches[-1][3])) if matches else None

def check_stage(case, report):
    flow = case / "runs" / environment / "fluid"
    solid = flow.parent / "solid"
    fluid_it = windows(flow / "precice-Fluid-iterations.log")
    solid_it = windows(solid / "precice-Solid-iterations.log")
    both = [n for n in fluid_it.keys() & solid_it.keys() if fluid_it[n][2] == solid_it[n][2] == 1]
    if report:
        for role, rows in (("Fluid", fluid_it), ("Solid", solid_it)):
            if rows:
                n = max(rows)
                print(f"{role}: relative_window={n}, total_iterations={rows[n][0]}, "
                      f"iterations={rows[n][1]}, converged={rows[n][2]}")
            else:
                print(f"{role}: no readable iteration rows yet (file may be buffered)")
        for role, directory in (("Fluid", flow), ("Solid", solid)):
            evidence(directory / f"precice-{role}-convergence.log", r"^[ \t]*[0-9]", 3)
        evidence(case / "fluid.log", r"^Time = |^Courant Number|^Mesh Courant Number|SEAGRASS_MESH_GUARD", 11)
        for pattern in (r"^Time = ", r"^Courant Number", r"^Mesh Courant Number", r"SEAGRASS_MESH_GUARD"):
            evidence(case / "fluid.log", pattern, 1)
        for name in ("fluid.log", "solid.log"):
            evidence(case / name, r"in advance: it ", 2)
        evidence(case / "solid.log", r"relative two-norm diff|convergence measures fulfilled", 4)
        evidence(case / "solid.log", r"largest residual force|restart|increment size|error|Total CalculiX Time", 4)
        evidence(case / "fluid.log", r"FOAM FATAL|MPI_ABORT|SIG(FPE|SEGV)|No space|Disk quota|coupling.*fail|guard.*fail", 4)
        evidence(solid / "precice-Solid-watchpoint-Blade-Tip.log", r"^\s*[0-9]", 1)
        print("Live watchpoint line uses relative time and may contain displacement increments.")
    return max(both, default=0)

def checkpoint_ok(case, t, count):
    state = read_json(case / "STATE.json")
    result = read_json(case / "FSI_SEGMENT_RESULT.json")
    if not state or not result or state.get("status") != "FSI_LONG_SEGMENT_PASS":
        return False
    flow = case / "runs" / environment / "fluid"
    solid = flow.parent / "solid"
    for rank in range(8):
        fields = flow / f"processor{rank}" / str(t)
        for name in ("U", "p", "phi", "pointDisplacement", "polyMesh/points", "uniform/time"):
            plain = fields / name
            if not (plain.is_file() or plain.with_name(plain.name + ".gz").is_file()):
                return False
    for file in (solid / "seagrass.rout", solid / "kinematic_state.bin",
                 flow.parent / "restart_reference/Solid-Mesh.coords", flow.parent / "precice-config.xml"):
        if not file.is_file() or file.stat().st_size == 0:
            return False
    return (state.get("accepted_time_s") == t
            and result.get("accepted_windows") == count
            and result.get("participant_exit_codes") == {"fluid": 0, "solid": 0}
            and check_stage(case, False) == count
            and any(line.strip() == "Mesh OK." for line in read_tail(case / "native-final-checkMesh.log")))

print("===== SINGLE-BLADE FORMAL FSI / READ ONLY =====")
print("Time:", datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
print("Root:", root)
if not root.is_dir():
    sys.exit("Production root unavailable. Run this on the authenticated UM HPCC account.")
print("\n===== SLURM / ALL ACCOUNT JOBS =====")
queue_ok, queue = print_command("squeue", "-h", "-u", os.environ["USER"], "-o", "%i|%j|%T|%M|%l|%r")
active = []
controllers = {seed, old}
for row in queue.splitlines() if queue_ok == 0 else []:
    cols = row.split("|")
    if len(cols) != 6 or not cols[0].isdigit() or cols[1] not in ("fsi-single-resume", "fsi-single-relay"):
        continue
    jid, name, state = cols[:3]
    rc, job = command("scontrol", "show", "job", "-o", jid)
    pick = re.search(r"\bWorkDir=(\S+)", job)
    if rc or not pick:
        print(f"{jid}: scontrol work directory unavailable: {job}")
        continue
    control = Path(pick[1])
    if control.parent != root or not (control / "three-day.py").is_file():
        print(f"{jid}: unrelated or unknown controller {control}")
        continue
    controllers.add(control)
    for key in ("JobId", "JobState", "Dependency", "BatchHost", "AllocTRES", "WorkDir"):
        found = re.search(r"\b" + key + r"=(\S+)", job)
        if found:
            print(f"{key}={found[1]}", end=" ")
    print()
    if state == "RUNNING":
        active.append((jid, control))
        print_command("sstat", "-n", "-j", f"{jid}.batch", "-o", "JobID,AveCPU,MaxRSS,MaxVMSize,AveDiskRead")
        node = re.search(r"\bBatchHost=(\S+)", job)
        if node:
            rc, detail = command("scontrol", "show", "node", "-o", node[1])
            print("Node:", " ".join(re.findall(r"\b(?:RealMemory|AllocMem|FreeMem)=\S+", detail)) or "(unavailable)")
if not active:
    print("No running formal controller resolved from queue. Recent accounting:")
    print_command("sacct", "-n", "-j", "110622,111313,111314", "-o",
                  "JobID,State,ExitCode,Elapsed,ReqMem,MaxRSS")

print("\n===== SPACE / QUOTA / INODES =====")
print_command("df", "-hP", str(data), str(home))
print_command("df", "-iP", str(data), str(home))
print_command("quota", "-s")
print("df -i is filesystem inode evidence; quota output may omit per-account/project limits.")

print("\n===== SAVED ACCEPTED CHECKPOINT =====")
marker_paths = set()
for controller in controllers:
    marker_paths.update(controller.glob("stage-*-pass.json"))
# Include future formal controllers even when no longer queued; exclude test branches by recipe naming.
for name in ("production-space-resume-*", "production-space-relay.*", "production-iqn-*"):
    for control in root.glob(name):
        marker_paths.update(control.glob("stage-*-pass.json"))
        controllers.add(control)
candidates = []
for path in marker_paths:
    mark = read_json(path)
    time_s = mark.get("time_s")
    job = mark.get("job")
    count = mark.get("windows")
    case = Path(str(mark.get("path", "")))
    if (isinstance(time_s, (int, float)) and isinstance(job, int) and count == 80
            and case.parent == root and re.fullmatch(f"trial-{job}-three-day-s[0-9]+", case.name)):
        candidates.append((time_s, job, path, case, count))
saved = None
for t, jid, marker, case, count in sorted(candidates, reverse=True):
    if checkpoint_ok(case, t, count):
        saved = (t, case)
        print(f"VERIFIED_COMPLETE_CHECKPOINT {t:.6f} s job={jid} path={case}")
        print("Marker:", marker)
        print("Result:", json.dumps(read_json(case / "FSI_SEGMENT_RESULT.json"), ensure_ascii=False)[:1200])
        evidence(case / "native-final-checkMesh.log",
                 r"^Time =|Max:|Max skewness|Min volume|Concave cell|faces with|severe non-orthogonality|Mesh OK", 20)
        for pattern in (r"^Courant Number", r"^Mesh Courant Number"):
            evidence(case / "fluid.log", pattern, 1)
        for control in sorted(controllers):
            tip = control / f"{case.name}-tip.csv"
            if tip.is_file():
                evidence(tip, rf"^{t:g},", 1)
                break
        break
    print(f"Candidate {marker} failed the read-only completeness check")
if not saved:
    print("No complete marker matched this script. Inspect controller and native files before resubmission.")

print("\n===== LIVE ACCEPTANCE / ADVANCE / STOP =====")
if len(active) > 1:
    print("WARNING: more than one running formal controller; verify identity and avoid further submissions.")
for jid, control in active:
    output = control / f"run-{jid}.out"
    error = control / f"run-{jid}.err"
    evidence(output, r"OVERNIGHT_SPACE|THREE_DAY_FSI_|HISTORY_STAGED|PRECICE_MAX_ITERATIONS|RANGE_DX_M|MAX_GAP|cycle|checkpoint", 14)
    evidence(error, r"Traceback|Error|FAILED|OOM|No space|Disk quota|NATIVE_FSI", 10)
    stages = sorted((path for path in root.glob(f"trial-{jid}-three-day-s[0-9]*")
                     if re.fullmatch(rf"trial-{jid}-three-day-s[0-9]+", path.name)),
                    key=lambda path: int(path.name.split("-s")[-1]))
    if stages:
        case = stages[-1]
        print("Live stage:", case)
        matches = [m for line in read_tail(output)
                   if (m := re.search(rf"^THREE_DAY_FSI_START {jid} ([0-9.]+) ([0-9.]+)", line))]
        relative = check_stage(case, True)
        fluid_progress = advance(case / "fluid.log")
        solid_progress = advance(case / "solid.log")
        if matches:
            start = Decimal(matches[-1][1])
            if relative:
                print(f"OBSERVED_COMMON_CONVERGENCE {start + relative * dt:.6f} s window={relative}")
            if fluid_progress and solid_progress:
                # Native advance logs give a lower bound while the iteration tables are buffered.
                step = min(fluid_progress[1] - 1, solid_progress[1] - 1)
                elapsed = min(fluid_progress[2], solid_progress[2])
                if step > relative and abs(elapsed - step * dt) < Decimal("0.00000001"):
                    print(f"OBSERVED_BOTH_ADVANCED {start + elapsed:.6f} s through window={step}; "
                          "native logs, not a published checkpoint")
                elif not relative:
                    print("No completed common window established yet.")
            elif not relative:
                print("No newer common convergence established by the readable logs.")
    else:
        print("No job-specific stage directory yet; inspect startup audit, not prior-job logs.")
for control in sorted(controllers):
    for name in ("RELAY_READY.json", "TWO_CYCLES_CANDIDATE.json"):
        path = control / name
        if path.is_file():
            print(f"{path}: {json.dumps(read_json(path), ensure_ascii=False)}")

print("\n===== MAINTENANCE / VERIFIED EVIDENCE =====")
evidence(archive / "archive-111311.out", r"START_FREE|RELEASED|ARCHIVE_VERIFIED", 6)
evidence(archive / "home-released.txt", r"HOME_BYTES|VERIFIED_COPY", 3)
for area in ("hpcc-storage-clean-20261205.XjyNcC", "hpcc-storage-clean-late-20261205.AB7YBe"):
    folder = home / area
    print(folder / "COMPLETE", (folder / "COMPLETE").is_file())
backup = data / "hpcc-fsi-backups/long-job-91543-FULL-BACKUP-20261119"
record = read_json(backup / "BACKUP_COMPLETE.json")
print("91543 backup:", record.get("status", "(missing or unreadable)"),
      "manifest_exists=", (backup / "full-source-sha256-manifest.json").is_file())
print("Markers are evidence of prior jobs; this quick snapshot does not rehash large archives.")
print("===== END SNAPSHOT =====")
PY