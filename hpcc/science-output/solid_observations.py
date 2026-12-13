"""Read compact native observations and bind frames to both accepted participant logs."""
import argparse
import json
from pathlib import Path

from collect import accepted, forces, need, reduce_nodes, vector


def read_observations(path, case, policy):
    approvals = accepted(case)
    start, dt, size = (policy[k] for k in ("start_us", "dt_us", "windows"))
    need(len(approvals) == size, "Incomplete coupled run")
    materials = policy["materials"]
    watch = forces(case, start, dt, size) if len(materials) == 1 else {}
    window = 1
    nodes, loads = {}, {}
    with path.open() as stream:
        need(next(stream, "").split() == ["#", "time_us", "frame", "kind",
                                         "material_or_blade", "x", "y", "z"],
             "Invalid solid observation header")
        for line in stream:
            time, frame, kind, label, *xyz = line.split()
            time, frame, label = int(time), int(frame), int(label)
            need(window in approvals and frame == window and time == start + window*dt,
                 "Solid frame disagrees with the accepted window schedule")
            value = vector(xyz)
            if kind == "displacement_m":
                need(str(label) not in nodes, "Duplicate material displacement")
                nodes[str(label)] = value
            elif kind == "applied_force_N":
                blade = f"B{label}"
                need(blade in materials and blade not in loads, "Invalid or duplicate blade force")
                loads[blade] = value
            else:
                need(kind == "end" and label == 0 and value == [0, 0, 0], "Invalid frame trailer")
                need(loads.keys() == materials.keys(), "Incomplete blade force coverage")
                expected = {str(i) for mat in materials.values() for i in mat["tip"]}
                if time % 5000 == 0:
                    expected.update(str(i) for mat in materials.values() for pair in mat["pairs"] for i in pair)
                need(nodes.keys() == expected, "Mismatch in observed material nodes")
                row = {"window": window, "time_us": time, "iterations": approvals[window][0], "blades": {}}
                for blade, mat in materials.items():
                    item = {"tip_m": reduce_nodes(nodes, mat["tip"], mean=True), "applied_force_N": loads[blade]}
                    if time % 5000 == 0:
                        item["centerline_displacement_m"] = [reduce_nodes(nodes, pair, mean=True)
                                                              for pair in mat["pairs"]]
                    if time in watch:
                        item["watch_force_N"] = watch[time]
                    row["blades"][blade] = item
                yield row
                window += 1
                nodes, loads = {}, {}
    need(window == size + 1, "Incomplete solid observation stream")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("policy", type=Path)
    args = parser.parse_args()
    policy = json.loads(args.policy.read_text())
    data = list(read_observations(args.case / "solid/science-solid.tsv", args.case, policy))
    for row in data:
        print(json.dumps(row, allow_nan=False))
