"""Audit the native observation path for one closed private CFD–FSI segment."""
import argparse
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from collect import accepted, need
from native_probes import read_probes
from schedule import INTERVALS, us
from solid_observations import read_observations
from storage import sha


MARKER = re.compile(
    r"SEAGRASS_SCIENCE_FLUID_ACCEPTED time_us=(\d+) session_start_us=(\d+)"
    r" cuts=([01]) bed=([01]) volume=([01])"
)


def matching_assets(folder, expected, expected_frames, field_names):
    found = {}
    for path in folder.rglob("*.vtp"):
        time = us(path.parent.name)
        need(time in expected and (time, path.stem) not in found,
             f"Unexpected time or duplicate native surface {path}")
        polydata = ET.parse(path).getroot().find("PolyData")
        need(polydata is not None, f"Missing native polydata {path}")
        piece = polydata.find("Piece")
        need(piece is not None and int(piece.get("NumberOfPoints", 0)) > 0
             and int(piece.get("NumberOfPolys", 0)) > 0, f"Empty native surface {path}")
        arrays = piece.findall("./PointData/DataArray") + piece.findall("./CellData/DataArray")
        names = {array.get("Name") for array in arrays}
        need(set(field_names) <= names, f"Incomplete native surface fields {path}")
        found[time, path.stem] = {"bytes": path.stat().st_size, "sha256": sha(path)}
    for t in expected:
        names = {name for ts, name in found if ts == t}
        need(names == expected_frames, f"Missing native surface {t}: {expected_frames-names}")
    return len(found)


def verify_fluids(root, expected, ranks):
    frames = root / "fluid-sealed"
    dirs = {int(p.name): p for p in frames.iterdir()} if frames.is_dir() else {}
    need(dirs.keys() == expected, "Missing or extra sealed volume timestamps")
    total = 0
    for time, path in dirs.items():
        receipt = json.loads((path / "FLUID_SEAL.json").read_text())
        manifest = json.loads((path / "VERIFIED.json").read_text())
        need(receipt["time_us"] == time and receipt["ranks"] == ranks
             and receipt["file_count"] == len(manifest), f"Mismatched frame seal {time}")
        for name, digest in manifest.items():
            item = path / (name + ".gz")
            need(item.resolve() == item and sha(item, True) == digest,
                 f"Invalid sealed native volume file {item}")
        total += receipt["archive_bytes"]
    return total


def verify_average_state(case, ranks, time_us, step_us, stats_start_us):
    expected = (time_us - stats_start_us) // step_us
    need(expected > 0 and stats_start_us + expected * step_us == time_us,
         "Average state interval is off the physical grid")
    for rank in range(ranks):
        processor = case / "fluid" / f"processor{rank}"
        endpoints = [p for p in processor.iterdir() if p.is_dir()
                     and re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", p.name)
                     and us(p.name) == time_us]
        need(len(endpoints) == 1, f"Missing unique final time for rank {rank}")
        checkpoint = endpoints[0]
        uniform = checkpoint / "uniform"
        stamp = (uniform / "seagrassScienceAverage").read_text().split()
        need(list(map(int, stamp)) == [stats_start_us, time_us, step_us],
             f"Unexpected running-average epoch in rank {rank}")
        props = (uniform / "functionObjects/functionObjectProperties").read_text()
        pattern = r"seagrassFieldAverage\s*\{((?:[^{}]|\{[^{}]*\})*)\}"
        state = re.search(pattern, props)
        need(state is not None, f"Missing native average state in rank {rank}")
        for field in ("U", "p", "k", "omega", "nut"):
            for suffix in ("Mean", "Prime2Mean"):
                need((checkpoint / (field + suffix)).stat().st_size > 0,
                     f"Missing native field state for {field + suffix}")
            counter = re.search(r"\b" + field + r"\s*\{\s*totalIter\s+(\d+);\s*totalTime\s+([^;]+);",state[1])
            need(counter and int(counter[1]) == expected and us(counter[2]) == expected*step_us,
                 f"Native average clock or count differs for {field} on rank {rank}")
    return {"from_us": stats_start_us, "through_us": time_us, "native_accepted_samples": expected}


def audit(case, root, policy, fluid_log, ranks, reference_us, fluid_only=False, stats_start_us=None):
    start, step, count = (policy[key] for key in ("start_us", "dt_us", "windows"))
    ok = accepted(case)
    need(len(ok) == count, "Native dual acceptance incomplete")
    times = [start + step*w for w in ok]
    interval = [reference_us or INTERVALS[kind] for kind in ("slice", "bed", "volume")]
    expected = [{t for t in times if t % period == 0} for period in interval]
    markers = []
    with fluid_log.open(errors="replace") as stream:
        for line in stream:
            found = MARKER.search(line)
            if found:
                markers.append(tuple(map(int, found.groups())))
    need(markers == [(t, start, *(int(t in selected) for selected in expected)) for t in times],
         "Native accepted-time output markers do not match the physical schedule")
    probe_root = case / "fluid/postProcessing/scienceProbes"
    candidates = list(probe_root.glob("*/U"))
    need(len(candidates) == 1, "Missing or duplicate native probe session")
    native_probes = read_probes(candidates[0].parent, policy["probe_xyz_m"], start, step, ok)
    # This is the new native output path: repeated rows indicate a hook error.
    for field in ("U", "p", "k", "omega", "nut"):
        with (candidates[0].parent / field).open() as stream:
            observed = [us(line.split()[0]) for line in stream if line.strip() and not line.startswith("#")]
        need(observed == times, f"Repeated or misaligned native probe field {field}")
    solid = None if fluid_only else list(read_observations(case/"solid/science-solid.tsv", case, policy))
    stats = (verify_average_state(case, ranks, times[-1], step, stats_start_us)
             if stats_start_us is not None else None)
    roots = [blade["root_xy"] for blade in policy["materials"].values()]
    cuts = {"xy"} | {f"xz{i}" for i in range(len({xy[1] for xy in roots}))}
    cuts |= {f"yz{i}" for i in range(len({xy[0] for xy in roots}))}
    post = case / "fluid/postProcessing"
    cut_count = matching_assets(post / "scienceCuts", expected[0], cuts, ("U", "p", "k", "omega", "nut"))
    bed_count = matching_assets(post / "scienceBed", expected[1], {"bedOnly"}, ("wallShearStress",))
    volume_bytes = verify_fluids(root, expected[2], ranks)
    return {"scope": "native fluid output and solid observations", "reference_cadence_us": reference_us,
            "accepted_windows": len(ok), "probe_windows": len(native_probes), "solid_windows": len(solid) if solid is not None else None,
            "average_state":stats,
            "slice_times_us": sorted(expected[0]), "bed_times_us": sorted(expected[1]),
            "fluid_volume_times_us": sorted(expected[2]), "cuts": cut_count, "bed": bed_count,
            "compressed_fluid_volume_bytes": volume_bytes,
            "solid_full_fields_and_restart_acceptance_required_separately": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("policy", type=Path)
    parser.add_argument("fluid_log", type=Path)
    parser.add_argument("--ranks", type=int, required=True)
    parser.add_argument("--reference-us", type=int, default=0)
    parser.add_argument("--fluid-only", action="store_true")
    parser.add_argument("--statistics-start-us", type=int)
    args = parser.parse_args()
    print(json.dumps(audit(args.case.resolve(strict=True), args.root.resolve(strict=True),
                           json.loads(args.policy.read_text()), args.fluid_log, args.ranks,
                           args.reference_us, args.fluid_only, args.statistics_start_us), indent=2))
