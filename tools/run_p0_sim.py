#!/usr/bin/env python3
"""Run the WPPP simulation suite or validation gate in P0's exclusive simulation slot."""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("read-id", "validate"))
    parser.add_argument("arguments", nargs=argparse.REMAINDER, help="Arguments passed to the suite runner")
    args = parser.parse_args()
    if os.geteuid() == 0 or socket.gethostname().split(".")[0] != "yans3-p0":
        parser.error("Run this command as the unprivileged operator on P0")

    repo = Path(__file__).resolve().parents[1]
    remap_tools = Path.home() / "Documents/remap_dev/tools"
    sys.path.insert(0, str(remap_tools))
    import remap_workflow as flow

    runner = repo / ("wppp_integration_sim/read_id/run_cases.py" if args.suite == "read-id"
                     else "tools/run_validation.py")
    environment = remap_tools / "local/remap_env.sh"
    mask = set(range(16))
    # Eight workers leave headroom for parallel elaboration and the host. Explicit
    # suite arguments later in the list can request a different parallelism.
    defaults = ["--jobs", "8"]
    with flow.ResourceLock("sim") as lock:
        # Managed WPPP and Remap fits acquire the same host lock. Also check for
        # older workers in the named cgroups which predate that shared lock.
        for name, _ in flow.GROUPS.values():
            group = flow.CGROUP_ROOT / name
            if group.is_dir() and (group / "cgroup.procs").read_text().strip():
                raise RuntimeError(f"Local worker already uses {group}")
        # The user-session cpuset controller can be inactive after boot. Linux CPU
        # affinity is inherited across exec and enforces the same physical core mask.
        os.sched_setaffinity(0, mask)
        if os.sched_getaffinity(0) != mask:
            raise RuntimeError("P0 did not apply CPU affinity 0-15")
        print("P0 simulation slot acquired, CPUs 0-15", flush=True)
        command = [str(environment), "/bin/bash", "-c",
                   'export WPPP_QUESTA_BIN="$QUESTA_HOME/bin/vsim"; exec "$@"',
                   "wppp-p0-sim", sys.executable, str(runner), *defaults, *args.arguments]
        return subprocess.run(command, cwd=repo, pass_fds=lock.fds, check=False).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError) as error:
        raise SystemExit(str(error))
