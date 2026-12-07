# WPPP simulation and SPR5 compile handoff

Use one worktree and one full fit per RTL change. The WPPP [acceptance gates](WORKFLOW.md) and [machine runbook](README_LOCAL_MACHINE.md) supply the commands, IP setup, tools and recovery procedure. This adapts the Remap simulate, publish and submit sequence to WPPP on SPR5. The original [development workflow](docs/reference/remap/WORKFLOW.md) and [SPR5 handoff workflow](docs/reference/remap/WORKFLOW_LOCAL_SPR5.md) are reference copies from Remap commit `36f9d4662f36c5d5415b429d326ec2597ce2d2e0`. Their relative links and commands refer to the Remap checkout.

For a P0 fit, complete the SPR5 simulation and Git publication steps below, then use the [WPPP P0 handoff](ops/p0/README.md) for submission, status pings and report collection.

## Two ATC timing experiments

| Fit | Starting point | Change and check |
| --- | --- | --- |
| AXI baseline | `a5dded4`, Slurm 410555 | Six-cycle, two-bank 1 GiB L1 with the WPPP/HPPB AXI fixes. Compare fit 1 against this baseline. |
| 1. Miss allocation | AXI baseline | Reserve a live miss-table way at admission. Register its write selection and payload for the next edge. Check coalescing, set saturation, simultaneous release/allocation, flush at the write boundary and exact service latency. |
| 2. Timer return | Published fit 1 commit | Store the resolved fill record at allocation and prefetch the next due slot through a synchronous RAM read. Check pointer wrap, release/reuse of the same timer slot, the shortest legal delay, flush at expiry and exact returned VPN/PPN. Compare against fit 1. |

Both fits target the 2.500 ns core period, a ready-engine warm hit at N+6, fill acceptance at allocation+440 and RAM commit at +441. On completion compare core WNS, TNS, failing endpoints and post-fit paths for miss-table writes and timer-to-cache control. Hot-page tracker reset and migration have separate timing paths.

## Per-change procedure

1. Start a fresh branch/worktree under `/research/yans3/gitdoc/m5_wppp_compile_runs/worktrees/` at the exact parent. Prepare WPPP generated IP per the machine runbook. Each fit needs its own simulator libraries and Quartus database.
2. Review the diff, stage only relevant files and run the complete simulation on SPR5. Repair any failure and repeat the gate on the final inputs.

   ```bash
   make quartus-ip-check
   SRUN_ACCOUNT=def tools/run_spr5.sh simulation sim-validate
   ```

3. Commit the validated change and push its branch. Verify the remote tip against the local SHA. The simulation receipt fingerprints the build inputs, including generated HDL.

   ```bash
   git diff --cached --check
   git commit
   branch=$(git branch --show-current)
   git push -u origin "$branch"
   test "$(git rev-parse HEAD)" = "$(git ls-remote origin "refs/heads/$branch" | cut -f1)"
   ```

4. From that same worktree submit one full Quartus job. Set `change` to a short name such as `mshr_write` or `fill_ahead`.

   ```bash
   run_id="$(TZ=America/Chicago date +%Y%m%dT%H%M%S%z)_${change}_$(git rev-parse --short HEAD)"
   run_dir="logs/spr5_compile_$run_id"
   SBATCH_ACCOUNT=def WPPP_COMPILE_RUN_DIR="$run_dir" \
     tools/run_spr5.sh compile quartus-full MIN_WNS=-0.799 WORKFLOW_NOTIFY=1
   ln -s "$PWD/$run_dir" "/research/yans3/gitdoc/m5_wppp_compile_runs/runs/$run_id"
   ```

5. Hand off the published SHA, simulation counts and receipt, job ID and run directory. The batch wrapper owns start and terminal pings. Keep its reserved checkout intact and use a new worktree for the next fit. Use the [WPPP dashboard](https://janux-spr5-yans3.taild9b448.ts.net/wppp-jobs/) or `tools/run_spr5.sh compile-status` for a requested status check. Terminal timing evidence is in `job_result.json` and `full/reports/fresh/` under the run directory.
