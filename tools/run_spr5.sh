#!/usr/bin/env bash
# Simulate in an SPR5 allocation; submit compilation and hand off immediately.
set -euo pipefail
wppp_repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
wppp_mode=${1:-}
if [[ $# -gt 0 ]]; then shift; fi
case "$wppp_mode" in
    simulation)
        wppp_version=26.1
        export WPPP_FITTED_MODELS=${WPPP_FITTED_MODELS:-/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/p0_d92856c_credit_bw.EPOqTRE6/wppp_integration_sim/read_id}
        wppp_cpus=${WPPP_SIM_CPUS:-4}
        wppp_memory=${WPPP_SIM_MEMORY:-16G}
        if [[ $# -eq 0 ]]; then set -- sim-validate; fi
        ;;
    compile|compile-status|compile-release)
        cd "$wppp_repo"
        exec python3 "$wppp_repo/tools/submit_spr5_compile.py" "$wppp_mode" "$@"
        ;;
    *)
        echo "Usage: tools/run_spr5.sh simulation|compile [make targets/assignments] | compile-status | compile-release" >&2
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
