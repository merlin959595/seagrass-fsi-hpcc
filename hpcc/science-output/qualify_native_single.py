"""Run an isolated fluid science qualification with the frozen single-blade relay."""
import argparse
import importlib.util
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from configure_native import configure
from schedule import D
from stage import stage
from storage import require_capacity, sha


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(args):
    recipe_path = args.recipe.resolve(strict=True)
    recipe = load(recipe_path, "frozen_science_recipe")
    marker = json.loads(args.marker.read_text())
    parent = Path(marker["path"]).resolve(strict=True)
    start, job = D(str(marker["time_s"])), marker["job"]
    run_root = Path.home() / "hpcc-fsi" / "science-qualification-20261213"
    require_capacity(run_root, 3 * 1024**3, 2 * 1024**3, 100000)
    receipt = run_root / f"qualification-{os.environ['SLURM_JOB_ID']}"
    receipt.mkdir()
    work = receipt / "trial"
    review = receipt / "outputs"
    native_result = json.loads((parent / "FSI_SEGMENT_RESULT.json").read_text())
    if (native_result["status"] != "FSI_LONG_SEGMENT_PASS" or
            native_result["participant_exit_codes"] != {"fluid": 0, "solid": 0} or
            native_result["native_terminal_mesh"]["status"] != "PASS" or
            abs(D(str(native_result["final_time_s"])) - start) > D("1e-9")):
        raise ValueError("The selected production checkpoint is not a closed accepted stage")

    tet = load(recipe.previous / "tet-restart.py", "frozen_tet")
    tet.verify_assets()
    tet.verify_margin()
    tet.verify_tet()
    prev = tet.prev
    repair = prev.load(prev.former, "accepted_repair").load_core(prev.old)
    core_path = repair.find_core(prev.old)
    os.environ["FSI_DELTA_CORE_PATH"] = str(core_path)
    ok, reason = repair.valid_stage(parent, marker["windows"], float(start))
    if not ok:
        raise RuntimeError(reason)
    case = (parent / prev.case_path).parent
    recipe.motion_check(tet, case, False)
    if not (os.statvfs(case).f_flag & os.ST_RDONLY):
        raise ValueError("Production source and archives must be mounted read-only")
    driver = repair.import_driver(prev.prior / "resume-stage-aware.py")
    # The formal builder pins an ICTO root. Keep its fresh-directory and
    # source-overlap checks while relocating only the private qualification.
    build_source = inspect.getsource(driver.build_private_stage)
    former_guard = f"destination.parent != Path('{recipe.root}')"
    if build_source.count(former_guard) != 1:
        raise ValueError("Could not identify the frozen destination guard")
    scope = dict(vars(driver), SCIENCE_TRIAL_PARENT=receipt)
    exec(compile(build_source.replace(former_guard, "destination.parent != SCIENCE_TRIAL_PARENT"),
                 driver.__file__, "exec"), scope)
    original_build = scope["build_private_stage"]
    original_copy = shutil.copytree
    original_load = driver.load_core
    package = Path(__file__).resolve().parent
    allowed_times = {}
    for rank in range(8):
        folder = case / "fluid" / f"processor{rank}"
        samples = sorted((p for p in folder.iterdir() if p.is_dir() and
                          re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", p.name)),
                         key=lambda p: D(p.name))
        if len(samples) < 2 or D(samples[-1].name) != start:
            raise ValueError(f"Missing aligned accepted time or old layer for {folder}")
        allowed_times[folder] = {p.name for p in samples[-3:]} | {"0"}

    def copy_filtered(src, dest, *pos, **kw):
        if Path(src) != case:
            return original_copy(src, dest, *pos, **kw)
        prior = kw.get("ignore")
        def ignore(path, names):
            ignored = set(prior(path, names)) if prior else set()
            folder = Path(path)
            if folder in allowed_times:
                ignored.update(n for n in names if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", n)
                               and n not in allowed_times[folder])
            if folder == case / "fluid":
                ignored.add("postProcessing")
            return ignored
        kw["ignore"] = ignore
        return original_copy(src, dest, *pos, **kw)

    def build(*pos, **kw):
        shutil.copytree = copy_filtered
        try:
            made = original_build(*pos, **kw)
        finally:
            shutil.copytree = original_copy
        staged = (work / prev.case_path).parent
        recipe.motion_check(tet, staged, False)
        xml_path = staged / "precice-config.xml"
        xml = xml_path.read_text()
        if (len(re.findall(r'<relative-convergence-measure [^>]*limit="1e-05"[^>]*strict="true"', xml)) != 2 or
            '<max-iterations value="100"' not in xml or '<filter type="QR2" limit="1e-3"' not in xml):
            raise ValueError("Staged coupling differs from the frozen production settings")
        stage(staged, args.materials, 1, str(start), args.windows, review, case, 8)
        configure(review)
        for name in ("controlDict", "scienceOutput"):
            shutil.copy2(review/"review/fluid/system"/name, staged/"fluid/system"/name)
        return made

    def load_frozen_core(path):
        native = original_load(path)
        native.MAX_ITER = 100
        return native

    def validate_motion(_core, checked, t):
        if abs(D(str(t)) - start) > D("1e-9"):
            raise ValueError("Staged physical start differs from checkpoint")
        recipe.motion_check(tet, checked, False)

    driver.validate_motion = validate_motion
    scope["validate_motion"] = validate_motion
    driver.build_private_stage = build
    driver.load_core = load_frozen_core
    popen = subprocess.Popen
    def isolated_popen(command, *pos, **kw):
        if isinstance(command, (list, tuple)) and any(Path(arg).name == "pimpleFoam" for arg in command):
            env = dict(kw.get("env") or os.environ)
            env.update(SEAGRASS_SCIENCE_ROOT=str(review),
                       SEAGRASS_SCIENCE_SEAL=str(package/"seal_fluid_frame.py"))
            env["LD_LIBRARY_PATH"] = str(args.lib.parent)+":"+env.get("LD_LIBRARY_PATH", "")
            kw["env"] = env
        return popen(command, *pos, **kw)
    subprocess.Popen = isolated_popen
    provenance = {"parent_marker_sha256": sha(args.marker), "original_driver_sha256": sha(recipe_path),
                  "candidate_adapter_sha256": sha(args.lib), "parent_job": job,
                  "parent_time_s": str(start), "native_scope": "fluid science output"}
    (receipt/"provenance.json").write_text(json.dumps(provenance,indent=2)+"\n")
    try:
        driver.run_trial(prev.base, parent, work, args.windows, core_path, job, False)
    finally:
        subprocess.Popen = popen
    result = json.loads((work/"FSI_SEGMENT_RESULT.json").read_text())
    if (result["status"] != "FSI_LONG_SEGMENT_PASS" or
            result["participant_exit_codes"] != {"fluid": 0, "solid": 0} or
            result["native_terminal_mesh"]["status"] != "PASS" or
            result["accepted_windows"] != args.windows):
        raise RuntimeError("Native qualification did not complete all requested windows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("recipe", "marker", "materials", "lib"):
        parser.add_argument(option, type=Path)
    parser.add_argument("--windows", type=int, default=80)
    run(parser.parse_args())
