# SPR5 compilation runs for m5 WPPP/HPPB

On SPR5, `/research/yans3/gitdoc/m5_wppp_compile_runs/` holds full FPGA builds of `r1bes_v243_m5_hppb_2chan`. Open `runs/<run-id>/` for the status and results of a submission. Each entry points to its build checkout under `worktrees/`. For new run IDs, use a Chicago timestamp including its offset (`TZ=America/Chicago date +%Y%m%dT%H%M%S%z`), the design change and source commit. Historical IDs ending their timestamp in `Z` use UTC.

| File in a run | What it contains |
| --- | --- |
| `submission.json` | Slurm job ID and log paths |
| `validation.json`, `sources.submitted.json`, `sources.tar.gz` | Simulation receipt and exact build inputs |
| `slurm-<job-id>.out`, `slurm-<job-id>.err` | Batch output and errors |
| `full/quartus.log` | Quartus progress |
| `job_result.json`, `full/result.json`, `full/reports/` | Final classification, timing and reports when the build finishes |

For another build, create a detached Git worktree of the m5 repository in `worktrees/spr5_<run-id>`. Give it its own complete generated IP and Quartus databases. Run `make quartus-ip-check`; validate the exact inputs on P0 (up to 32 case workers) or under Slurm on SPR5. Each seed uses an exclusive worktree, private Quartus database and fresh run ID. [Testing, seeded compilation and board handoff](https://github.com/ynnsau/r1bes_v243_m5_hppb_2chan/blob/codex/wppp-v2-read-credits/WORKFLOW_LOCAL_SPR5.md)

The project target for reported `coreclkout_hip` setup WNS is strictly above -0.800 ns. Pass `MIN_WNS=-0.799` explicitly when submitting an older design checkout. Its handoff uses an inclusive minimum, and the timing report prints three decimal places.

After validation, from the new checkout, set `run_id` to the Chicago run identifier and `seed` to its placement seed. The submitter accepts an explicit `WPPP_VALIDATION_RECEIPT` or the matching local receipt. Submit each approved seed with

```bash
SBATCH_ACCOUNT=def WPPP_FITTER_SEED="$seed" WPPP_COMPILE_RUN_DIR="logs/spr5_compile_$run_id" \
  tools/run_spr5.sh compile quartus-full MIN_WNS=-0.799 WORKFLOW_NOTIFY=1
ln -s "$PWD/logs/spr5_compile_$run_id" "/research/yans3/gitdoc/m5_wppp_compile_runs/runs/$run_id"
```

Keep the checkout with its run. The batch job writes the reports and sends start and terminal pings. The WPPP dashboard discovers these builds through Git worktrees and their local logs. [WPPP Jobs](https://janux-spr5-yans3.taild9b448.ts.net/wppp-jobs/)

The checked-in copy of this run-folder index lives in the RTL repository. [Run-folder index](https://github.com/ynnsau/r1bes_v243_m5_hppb_2chan/blob/codex/wppp-v2-read-credits/docs/spr5_compile_runs.md)

## Compile-time estimates

From the run folder on SPR5, run `./estimate_time.py` for the typical full compile time, or `./estimate_time.py --job 410555` for a job's estimated finish. The CLI and WPPP Jobs display Chicago time, labeled CST or CDT for the date. The dashboard also shows the typical compile time for queued jobs and an estimated finish once Quartus starts.

The tool reads the WPPP dashboard and uses up to five distinct jobs that finished the full Quartus flow. A completed run that missed timing still counts. Runtime starts when Quartus starts, so queue and simulation time are excluded. For a named job, the tool uses only builds that had finished by its start.

| Option | Calculation | Use |
| --- | --- | --- |
| Typical | Median duration | Default estimate for a full build |
| Recent | Average of the two latest completions, or the one available | When recent designs resemble the new one |
| Budget | Slowest sampled build, rounded up to five minutes | A longer planning allowance |

## P0 handoffs

Use `./p0-handoff` to stage a simulation-validated worktree, submit to a P0 slot, check status or collect results. Collected P0 runs are in `p0-results/<run-id>/`. See the [P0 handoff runbook](https://github.com/ynnsau/r1bes_v243_m5_hppb_2chan/blob/codex/wppp-p0-handoff/ops/p0/README.md) for commands and slot details.
