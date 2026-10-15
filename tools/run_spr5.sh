#!/usr/bin/env bash
# Simulate in an SPR5 allocation; submit compilation and hand off immediately.
set -euo pipefail
wppp_repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
wppp_mode=${1:-}
if [[ $# -gt 0 ]]; then shift; fi
case "$wppp_mode" in
    simulation)
        wppp_version=26.1
        wppp_cpus=${WPPP_SIM_CPUS:-4}
        wppp_memory=${WPPP_SIM_MEMORY:-16G}
        if [[ $# -eq 0 ]]; then set -- sim-validate; fi
        ;;
    compile)
        if [[ ${WPPP_SPR5_COMPILE_JOB:-0} == 1 ]]; then
            echo "A compile batch job cannot recursively submit another compile." >&2
            exit 2
        fi
        cd "$wppp_repo"
        wppp_run_dir=${WPPP_COMPILE_RUN_DIR:-"logs/spr5_compile_$(date -u +%Y%m%dT%H%M%SZ)_$$"}
        wppp_run_dir=$(realpath -m -- "$wppp_run_dir")
        mkdir -p -- "$(dirname -- "$wppp_run_dir")"
        # A unique parent keeps Slurm output separate from run_quartus.py's
        # required initially-empty result directories.
        mkdir -- "$wppp_run_dir"
        python3 - "$wppp_repo" "$wppp_run_dir" "$@" <<'PY'
import json
import os
from pathlib import Path
import sys

repo, run_dir = map(Path, sys.argv[1:3])
args = sys.argv[3:]
allowed = {"quartus-full", "quartus-quick", "quartus-preflight", "quartus-ip-check", "quartus-ip-plan"}
targets, assignments = [], {}
for arg in args:
    if "=" in arg and not arg.startswith("-"):
        key, value = arg.split("=", 1)
        assignments[key] = value
    elif arg in allowed:
        targets.append(arg)
    else:
        raise SystemExit(f"Unsupported compile argument: {arg}; use Quartus targets and NAME=value assignments")
if not targets:
    args.insert(0, "quartus-full")
    targets.append("quartus-full")
if not any(target in {"quartus-full", "quartus-quick"} for target in targets):
    raise SystemExit("Compile handoff requires quartus-full or quartus-quick; run read-only preflight targets with make")
try:
    min_wns = float(assignments.get("MIN_WNS", "0"))
except ValueError:
    raise SystemExit("MIN_WNS must be numeric")
import math
if not math.isfinite(min_wns):
    raise SystemExit("MIN_WNS must be finite")
notify = assignments.get("WORKFLOW_NOTIFY", os.environ.get("WORKFLOW_NOTIFY", "1"))
if notify not in {"0", "1"}:
    raise SystemExit("WORKFLOW_NOTIFY must be 0 or 1")
notify_tool = Path(assignments.get("WORKFLOW_NOTIFY_CMD", os.environ.get("WORKFLOW_NOTIFY_CMD", "tools/send_workflow_ping.py")))
if not notify_tool.is_absolute():
    notify_tool = repo / notify_tool
results = {}
for target, variable, leaf, mode in (
    ("quartus-full", "FULL_COMPILE_LOG_DIR", "full", "full"),
    ("quartus-quick", "QUICK_LOG_DIR", "quick", "quick-elab"),
):
    path = Path(assignments.get(variable, str(run_dir / leaf)))
    if not path.is_absolute():
        path = repo / path
    path = path.resolve()
    args.append(f"{variable}={path}")
    if target in targets:
        results[mode] = str(path / "result.json")
# The batch wrapper is the sole notification owner; make's runner still owns
# fresh-report checks and the actual timing classification.
args.extend([f"MIN_WNS={min_wns}", "JOBS=20", "WORKFLOW_NOTIFY=0"])
manifest = {
    "schema_version": 1, "repo": str(repo), "run_dir": str(run_dir),
    "make_args": args, "expected_results": results, "min_wns_ns": min_wns,
    "notify": notify == "1", "notify_tool": str(notify_tool),
}
(run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
PY
        if wppp_submission=$(sbatch --parsable --export=ALL \
            --partition=def --nodelist=janux-spr5.csl.illinois.edu \
            --job-name=wppp-compile --ntasks=1 --cpus-per-task=20 --mem=60G \
            --chdir="$wppp_repo" \
            --output="$wppp_run_dir/slurm-%j.out" \
            --error="$wppp_run_dir/slurm-%j.err" \
            "$wppp_repo/tools/spr5_compile_job.sh" "$wppp_run_dir/manifest.json"); then
            wppp_job_id=${wppp_submission%%;*}
        else
            wppp_rc=$?
            echo "sbatch submission failed; manifest retained at $wppp_run_dir/manifest.json" >&2
            exit "$wppp_rc"
        fi
        if [[ ! $wppp_job_id =~ ^[0-9]+$ ]]; then
            echo "Unexpected sbatch response: $wppp_submission" >&2
            exit 2
        fi
        python3 - "$wppp_run_dir" "$wppp_job_id" <<'PY'
import json
from pathlib import Path
import sys
run_dir, job_id = Path(sys.argv[1]), sys.argv[2]
manifest = json.loads((run_dir / "manifest.json").read_text())
paths = {"job_id": job_id, "manifest": str(run_dir / "manifest.json"),
         "stdout": str(run_dir / f"slurm-{job_id}.out"),
         "stderr": str(run_dir / f"slurm-{job_id}.err"),
         "job_result": str(run_dir / "job_result.json"),
         "quartus_results": manifest["expected_results"]}
(run_dir / "submission.json").write_text(json.dumps(paths, indent=2) + "\n")
print(f"Submitted SPR5 compile job {job_id}; control returned immediately.")
for label in ("manifest", "stdout", "stderr", "job_result"):
    print(f"{label}: {paths[label]}")
for mode, path in paths["quartus_results"].items():
    print(f"Quartus {mode} result: {path}")
print("Notification owner: Slurm batch job; no polling monitor started.")
PY
        exit 0
        ;;
    *)
        echo "Usage: tools/run_spr5.sh simulation|compile [make targets/assignments]" >&2
        exit 2
        ;;
esac
cd "$wppp_repo"
if [[ -z ${SLURM_JOB_ID:-} ]]; then
    exec srun --partition=def --nodelist=janux-spr5.csl.illinois.edu \
        --job-name="wppp-$wppp_mode" --ntasks=1 \
        --cpus-per-task="$wppp_cpus" --mem="$wppp_memory" \
        bash -l "$wppp_repo/tools/run_spr5.sh" "$wppp_mode" "$@"
fi
if [[ $(hostname -s) != janux-spr5 ]]; then
    echo "This workflow requires a Slurm allocation on janux-spr5." >&2
    exit 2
fi
if (( ${SLURM_CPUS_PER_TASK:-1} < wppp_cpus )); then
    echo "The allocation needs at least $wppp_cpus CPUs per task." >&2
    exit 2
fi
module purge
module load "quartus/$wppp_version"
echo "Slurm job $SLURM_JOB_ID: $wppp_mode, Quartus $wppp_version, $wppp_cpus CPUs"
exec make JOBS="$wppp_cpus" "$@" WORKFLOW_NOTIFY=0
