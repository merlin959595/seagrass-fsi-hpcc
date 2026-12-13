"""Stage one accepted 3D field snapshot from a closed OpenFOAM/CalculiX session."""
import argparse
import gzip
import json
from pathlib import Path
import re
import shutil
import tempfile

from collect import accepted, need
from schedule import D, INTERVALS, us
from storage import require_capacity, sha


REQUIRED_FLUID = ("U", "p", "k", "omega", "nut", "phi", "pointDisplacement", "polyMesh/points")
EXTRA_FLUID = ("cellDisplacement", "Uf", "meshPhi", "V0", "uniform/time")


def field_path(folder, name, required=True):
    paths = [p for p in (folder / name, folder / (name + ".gz")) if p.is_file()]
    need(len(paths) <= 1 and (paths or not required), f"Missing or ambiguous field {folder / name}")
    if paths:
        need(paths[0].stat().st_size > 0, f"Empty field {paths[0]}")
        return paths[0]


def sources(fluid, time_us, ranks):
    rank_paths = sorted(fluid.glob("processor[0-9]*"))
    need(all(re.fullmatch(r"processor\d+", p.name) and p.is_dir() for p in rank_paths),
         "Unsupported processor directory layout")
    need({int(p.name[9:]) for p in rank_paths} == set(range(ranks)),
         "Incomplete processor directory sequence")
    for rank in rank_paths if ranks else [fluid]:
        dirs = [d for d in rank.iterdir() if d.is_dir() and re.fullmatch(r"\d+(\.\d+)?", d.name)
                and D(d.name)*1000000 == time_us]
        need(len(dirs) == 1, f"Missing or ambiguous exact physical time in {rank}")
        folder = dirs[0]
        time = field_path(folder, "uniform/time")
        with (gzip.open if time.suffix == ".gz" else open)(time, "rt") as stream:
            match = re.search(r"\bvalue\s+([^;]+);", stream.read())
        need(match and abs(D(match[1]) - D(time_us)/1000000) < D("1e-10"),
             f"Field time state mismatch in {rank}")
        for name in REQUIRED_FLUID + EXTRA_FLUID:
            path = field_path(folder, name, name in REQUIRED_FLUID)
            if path:
                if name in REQUIRED_FLUID:
                    with (gzip.open if path.suffix == ".gz" else open)(path, "rb") as stream:
                        header = re.search(rb"FoamFile\s*\{([^}]+)\}", stream.read(4096))
                    object_name = Path(name).name.encode("ascii")
                    need(header and re.search(rb"\bformat\s+binary\s*;", header[1])
                         and re.search(rb"\bobject\s+" + object_name + rb"\s*;", header[1]),
                         f"Unexpected native binary field header {path}")
                yield name, path, path.relative_to(fluid)


def frd_fields(frd, time_us, increment, out):
    """Preserve the native ASCII FRD mesh and the complete DISP/STRESS result blocks."""
    fields = {"DISP": "solid_U", "STRESS": "solid_S"}
    seen = set()
    node_ids = None
    time_line = None
    mesh = bytearray()
    with frd.open("rb") as inp:
        for line in inp:
            if line.lstrip().startswith(b"1PSTEP"):
                step_line = line
                break
            mesh.extend(line)
        else:
            raise ValueError("No structured FRD blocks")
        need(b"    2C" in mesh and b"    3C" in mesh, "Missing native FRD mesh")
        for line in inp:
            if line.lstrip().startswith(b"1PSTEP"):
                step_line = line
                time_line = None
            elif line.lstrip().startswith(b"100CL"):
                time_line = line
            elif line.startswith(b" -4"):
                dataset = line.split()[1].decode("ascii")
                need(time_line is not None, "Missing FRD dataset time record")
                raw_time = D(time_line[12:24].decode("ascii").strip())
                # The native FRD time field has six significant digits. Require
                # exact stored time as well as the independent increment identity.
                if raw_time*1000000 != time_us or dataset not in fields:
                    continue
                if int(step_line.split()[2]) != increment:
                    continue
                need(dataset not in seen, f"Ambiguous native FRD dataset {dataset}")
                seen.add(dataset)
                expected = int(time_line.split()[3])
                need(time_line.rstrip().endswith(b"1") and expected > 0, "Unsupported FRD record layout")
                ids = set()
                dest = out / (fields[dataset] + ".frd")
                with dest.open("xb") as stream:
                    stream.write(mesh)
                    stream.write(step_line + time_line + line)
                    for frame_line in inp:
                        stream.write(frame_line)
                        if frame_line.startswith(b" -1"):
                            node = int(frame_line[3:13])
                            need(node > 0 and node not in ids, "Bad result node identity")
                            ids.add(node)
                        if frame_line.startswith(b" -3"):
                            break
                    else:
                        raise ValueError("Truncated native FRD block")
                    stream.write(b" 9999\n")
                need(len(ids) == expected and (node_ids is None or ids == node_ids),
                     "Incomplete FRD nodes or mismatched displacement and stress coverage")
                node_ids = ids
                yield fields[dataset], dest
    need(seen == fields.keys(), "Missing exact accepted displacement or stress FRD dataset")


def capture(case, policy, time_us, output, ranks):
    start, dt = policy["start_us"], policy["dt_us"]
    window, rest = divmod(time_us - start, dt)
    need(time_us % INTERVALS["volume"] == 0 and not rest and window > 0,
         "Requested time is off the global research grid")
    ok = accepted(case)
    need(window in ok and len(ok) == policy["windows"], "Need a closed, accepted session")
    need(ranks >= 0, "Specify the actual number of native MPI partitions, or 0 for serial")
    items = list(sources(case / "fluid", time_us, ranks))
    frd = case / "solid/seagrass.frd"
    required = sum(path.stat().st_size for _, path, _ in items) + 2*frd.stat().st_size
    need(not output.exists() and not output.is_symlink(), "Require a new staging directory")
    require_capacity(output.parent, required, 256*1024**2, len(items)*3 + 32)
    manifest = {}

    def record(field, path, base):
        manifest.setdefault(field, []).append(dict(path=path.relative_to(base).as_posix(),
                                                   time_us=time_us, sha256=sha(path)))

    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".volume-") as tmp:
        stage = Path(tmp) / str(time_us)
        stage.mkdir()
        for field, source, relative in items:
            target = stage / "fluid" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            original = sha(source)
            shutil.copyfile(source, target)
            record(field, target, stage)
            need(manifest[field][-1]["sha256"] == original == sha(source), "Source snapshot changed")
        frd_hash = sha(frd)
        for field, target in frd_fields(frd, time_us, window, stage):
            record(field, target, stage)
        need(sha(frd) == frd_hash, "Source FRD changed")
        (stage / "volume.json").write_text(json.dumps(manifest, indent=2) + "\n")
        provenance = {"time_us": time_us, "window": window, "dt_us": dt,
                      "iterations": ok[window][0], "residuals": ok[window][1:],
                      "native_frd_sha256": frd_hash, "native_partition_count": ranks}
        fluid = case / "fluid"
        meshes = [fluid / f"processor{i}" for i in range(ranks)] if ranks else [fluid]
        mesh_binding = {}
        for mesh in meshes:
            for name in ("points", "faces", "owner", "neighbour", "boundary"):
                path = field_path(mesh / "constant/polyMesh", name)
                mesh_binding[path.relative_to(fluid).as_posix()] = sha(path)
        provenance["reference_mesh_sha256"] = mesh_binding
        (stage / "volume-provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("policy", type=Path)
    parser.add_argument("time_s")
    parser.add_argument("output", type=Path)
    parser.add_argument("--ranks", required=True, type=int)
    args = parser.parse_args()
    capture(args.case, json.loads(args.policy.read_text()), us(args.time_s), args.output, args.ranks)
