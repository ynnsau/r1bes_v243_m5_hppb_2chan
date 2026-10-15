#!/usr/bin/env bash
# The submitting turn returns immediately; this job owns compile notifications.
# No PFG conversion, artifact publishing, or device programming is performed.
set -Eeuo pipefail

wppp_manifest=${1:?Usage: spr5_compile_job.sh MANIFEST.json}
# sbatch stages this script under Slurm's spool, so BASH_SOURCE is not the repo.
wppp_repo=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["repo"])' "$wppp_manifest")
export WPPP_SPR5_COMPILE_JOB=1
wppp_started_ns=$(date +%s%N)

finish_job() {
    local rc=$?
    trap - EXIT
    set +e
    python3 "$wppp_repo/tools/spr5_compile_result.py" finish \
        "$wppp_manifest" "$wppp_started_ns" "$rc"
    local classified_rc=$?
    if (( rc != 0 )); then exit "$rc"; fi
    exit "$classified_rc"
}
trap finish_job EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

# Slurm exports the caller's environment. Only source the private fallback
# when Pushover credentials were not already inherited; never print secrets.
if [[ -z ${PUSHOVER_APP_TOKEN:-${PUSHOVER_TOKEN:-}} || \
      -z ${PUSHOVER_USER_KEY:-${PUSHOVER_USER:-}} ]]; then
    wppp_env_file=${WPPP_WORKFLOW_ENV:-"$HOME/.config/remap/workflow.env"}
    if [[ -r $wppp_env_file ]]; then
        set +u
        set -a
        # shellcheck disable=SC1090
        source "$wppp_env_file"
        set +a
        set -u
    fi
fi
python3 "$wppp_repo/tools/spr5_compile_result.py" start "$wppp_manifest"

[[ -n ${SLURM_JOB_ID:-} ]] || { echo "Compile requires an sbatch allocation." >&2; exit 2; }
[[ $(hostname -s) == janux-spr5 ]] || { echo "Compile requires SPR5." >&2; exit 2; }
(( ${SLURM_CPUS_PER_TASK:-0} >= 20 )) || { echo "Compile requires 20 CPUs." >&2; exit 2; }
if ! type module >/dev/null 2>&1 && [[ -r /etc/profile.d/modules.sh ]]; then
    set +u
    # shellcheck disable=SC1091
    source /etc/profile.d/modules.sh
    set -u
fi
module purge
module load quartus/25.3
cd "$wppp_repo"

# JSON preserves each make argument exactly, including spaces and punctuation.
python3 - "$wppp_manifest" <<'PY'
import json
import subprocess
import sys
from pathlib import Path
manifest = json.loads(Path(sys.argv[1]).read_text())
raise SystemExit(subprocess.run(["make", *manifest["make_args"]], cwd=manifest["repo"], check=False).returncode)
PY
