#!/usr/bin/env python3
"""Verify and seal an isolated fluid frame while the native adapter is paused."""
import argparse
import json
import os
from pathlib import Path

from storage import archive, require_capacity, sha

REQUIRED = {"U", "p", "k", "omega", "nut", "phi", "pointDisplacement", "polyMesh/points"}
OPTIONAL = {"Uf", "meshPhi", "cellDisplacement"}


def seal(root, time_us, ranks):
    root = root.resolve(strict=True)
    if time_us <= 0 or ranks < 1:
        raise ValueError("Invalid timestamp or rank count")
    raw = root / "fluid-raw" / str(time_us)
    captured = {str(i) for i in range(ranks)}
    if not raw.is_dir() or raw.resolve() != raw or {p.name for p in raw.iterdir()} != captured:
        raise ValueError("Missing rank shards or unexpected staging layout")
    files = {}
    for rank in sorted(captured):
        folder = raw / rank
        if not folder.is_dir() or folder.resolve() != folder:
            raise ValueError(f"Invalid rank folder {folder}")
        fields = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
        if not REQUIRED <= fields.keys() <= REQUIRED | OPTIONAL:
            raise ValueError(f"Invalid rank fields {folder}")
        for path in fields.values():
            if path.resolve() != path or not path.stat().st_size:
                raise ValueError(f"Invalid raw field {path}")
            files[path.relative_to(raw).as_posix()] = sha(path)

    # Archive verifies every gzip by hashing decompressed bytes before commit.
    # Source fields are transient private copies produced explicitly for this seal.
    target = root / "fluid-sealed"
    target.mkdir(exist_ok=True)
    byte_count = sum((raw / name).stat().st_size for name in files)
    require_capacity(target, byte_count + byte_count//50 + 8192*len(files), 256*1024**2,
                     len(files)*3 + 32)
    dest = target / str(time_us)
    archive(raw, files, dest, root / "archive-pool")
    for name, checksum in files.items():
        if sha(dest / (name + ".gz"), True) != checksum:
            raise ValueError(f"Archive readback differs for {name}")
    # The working raw frame only becomes reclaimable after durable readback.
    for name in files:
        with (dest / (name + ".gz")).open("rb") as stream:
            os.fsync(stream.fileno())
    receipt = {"time_us": time_us, "ranks": ranks, "file_count": len(files),
               "raw_bytes": byte_count,
               "archive_bytes": sum((dest / (name + ".gz")).stat().st_size for name in files)}
    marker = dest / "FLUID_SEAL.json"
    with marker.open("x") as stream:
        json.dump(receipt, stream)
        stream.flush()
        os.fsync(stream.fileno())
    for folder in {p.parent for p in dest.rglob("*") if p.is_file()} | {dest, target, root / "archive-pool", root}:
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    for name in files:
        (raw / name).unlink()
    for rank in captured:
        (raw / rank / "polyMesh").rmdir()
        (raw / rank).rmdir()
    raw.rmdir()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("time_us", type=int)
    parser.add_argument("ranks", type=int)
    seal(**vars(parser.parse_args()))
