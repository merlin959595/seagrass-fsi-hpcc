"""Record account-root capacity and quota diagnostics for a Slurm job or command."""
import argparse
import datetime
import json
import sys
from pathlib import Path
import signal
import subprocess

from storage import capacity

GIB = 1024**3


def sample(roots, required_bytes, required_inodes, quota_log=True):
    result = capacity(roots)
    quota = None
    if quota_log:
        try:
            cmd = subprocess.run(["quota", "-s"], text=True, capture_output=True, timeout=10)
            quota = {"status": cmd.returncode, "output": cmd.stdout, "error": cmd.stderr}
        except (OSError, subprocess.TimeoutExpired) as exc:
            quota = {"status": None, "error": str(exc)}
    short = [root for root, values in result.items()
             if values["avail"] < required_bytes or values["iavail"] < required_inodes]
    return {"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "roots": result, "quota_command": quota, "below_budget": short}


def run(args):
    roots = [path.resolve(strict=True) for path in args.root]
    with args.log.open("x", buffering=1) as log:
        def record():
            data = sample(roots, args.min_bytes, args.min_inodes)
            print(json.dumps(data), file=log)
            return not data["below_budget"]

        if not record():
            raise RuntimeError("Account-root space or inode budget is below the job minimum")
        if not args.command:
            return 0
        with subprocess.Popen(args.command) as proc:
            def forward(signum, _frame):
                if proc.poll() is None:
                    proc.send_signal(signum)

            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, forward)
            while True:
                try:
                    status = proc.wait(timeout=args.every)
                    break
                except subprocess.TimeoutExpired:
                    # During a run, leave controlled checkpoint/exit timing to its launcher.
                    if not record():
                        print("Account-root capacity below minimum. See capacity diagnostics.",
                              file=sys.stderr, flush=True)
            healthy = record()
    if status < 0:
        return 128 - status
    return status or int(not healthy)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, action="append", required=True)
    parser.add_argument("--min-bytes", type=int, default=GIB)
    parser.add_argument("--min-inodes", type=int, default=10000)
    parser.add_argument("--every", type=int, default=60)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if min(args.min_bytes, args.min_inodes) < 0 or args.every < 1:
        parser.error("Invalid capacity budget or interval")
    if args.command[:1] == ["--"]:
        args.command.pop(0)
    raise SystemExit(run(args))
