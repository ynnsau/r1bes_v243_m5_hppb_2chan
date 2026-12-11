# SPR5 Setup and Operations Runbook

This is the ordered procedure for a fresh checkout, simulation, compilation,
and recovery on SPR5. [WORKFLOW.md](WORKFLOW.md) defines acceptance criteria;
[tools/README.md](tools/README.md) documents tool interfaces. The reference
`/research/yans3/r1bes_v243_remap` informed this workflow but is not a runtime
dependency. Credentials stay outside Git; this workflow covers simulation
and compilation, without board programming or publication.

## 1. Select an Isolated Checkout

The repository is `/research/yans3/gitdoc/r1bes_v243_m5_hppb_2chan`.
The 480-credit branch, `codex/wppp-v2-read-credits`, is checked out at
`/research/yans3/gitdoc/m5_wppp_compile_runs/worktrees/p0_v2_read_credits`.
Use the [P0 simulation and SPR5 fit runbook](WORKFLOW_LOCAL_SPR5.md) for this branch. For another local
checkout, use a new path and branch; do not reuse a worktree with an active
simulation, IP generation, or compile:

```bash
git worktree add -b my-atc-change /research/yans3/gitdoc/wppp_my_change origin/codex/wppp-v2-read-credits
cd /research/yans3/gitdoc/wppp_my_change
git status --short
git log -1 --oneline
```

A worktree shares Git history but has its own generated IP, simulator libraries,
and Quartus databases. Preserve existing changes. The earlier
`r1bes_v243_m5_hppb_2chan_wppp_atc_dev` worktree holds historical run evidence
and its independently handed-off compile; it is not needed to build this tree.
The paper PDF is research input, not a build dependency.

## 2. Inspect Tools and Generate Project IP

Run these read-only checks from the selected repository root:

```bash
module purge
module load quartus/25.3
quartus_sh --version
python3 --version
make quartus-ip-check
python3 tools/prepare_ip.py --plan
```

A missing-IP result is expected on a fresh checkout. Generation must use
project-matched Quartus 25.3. The plan identifies the descriptors and exact
`qsys-generate` command; it does not write generated files and can also run
without loading Quartus. Do not copy generated
FIFO trees from the reference repo: its older depths differ from this project's
256-entry WPPP FIFO descriptors.

Generate under Slurm after inspecting the plan:

```bash
srun -p def -w janux-spr5.csl.illinois.edu -c 4 --mem=16G \
  bash -lc 'module purge; module load quartus/25.3; python3 tools/prepare_ip.py --generate'
make quartus-ip-check
make quartus-preflight
```

`prepare_ip.py` checks the SPR5 allocation and tool version before generation.
Generation may take time and create gigabytes of local collateral. Evidence
is retained under `logs/ip_prepare_<UTC>_<pid>/` (`plan.json`, `before.json`,
`generation.log`, `after.json`, and `result.json`). Its result
must be followed by a successful inventory check: all 31 project IP/QIP
assignments and their referenced files must be ready. `quartus-preflight`
checks tools, compile plans, and that inventory; it does not compile.

Inspect `git status --short` after generation. Ignored child implementations
are expected. Preserve and review tracked metadata changes rather than using
`git clean` or an unqualified restore. Change the Quartus generation version
only as an explicit project migration, with regenerated-IP review and new
validation.

## 3. Configure Job Notifications

Compile jobs inherit notification settings through Slurm. If Pushover
credentials are absent from that environment, the job can source the private
`$HOME/.config/remap/workflow.env` file (override with `WPPP_WORKFLOW_ENV`).
Keep credentials outside Git and do not include them in logs or handoffs.

Supported Pushover variables are `PUSHOVER_APP_TOKEN`, `PUSHOVER_USER_KEY`, and
`WORKFLOW_PING_TRANSPORT=pushover`. SMTP uses `WORKFLOW_PING_TRANSPORT=email`,
`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, and `WORKFLOW_EMAIL_TO`.
An already configured private file can be reused without copying credentials
into this repository.

Check formatting without sending anything:

```bash
PUSHOVER_APP_TOKEN=dummy PUSHOVER_USER_KEY=dummy \
  WORKFLOW_PING_TRANSPORT=pushover \
  python3 tools/send_workflow_ping.py \
    --event checkpoint --name 'SPR5 setup' --status READY \
    --body 'dry-run only' --dry-run
```

Dry-run output redacts Pushover credentials. The compile batch job owns one
start and one terminal ping: normal events use mid priority, failures high.
Simulation is silent through the Slurm wrapper. Notification failure cannot
change the hardware result; see recovery below.

## 4. Run the Complete Simulation Gate

Use P0 with up to 32 case workers when available. To run the same maintained
gate on SPR5, use the command below. [P0 slot and source receipt](WORKFLOW_LOCAL_SPR5.md#validate-the-exact-inputs)

```bash
tools/run_spr5.sh simulation sim-validate
```

This allocates `def`, node `janux-spr5.csl.illinois.edu`, four CPUs and 16 GB,
and loads Quartus 26.1. `tools/questa.sh` selects the licensed
`/research/software/quartus/26.1/questa_fe/bin/vsim` (Questa FPGA Edition 2025.3).
The module's default `questa_fse` executable fails license checkout on SPR5.
Do not replace the full-edition launcher with bare `vsim`.

The gate runs tool tests, standalone full/reproducer suites, legacy integration
full/stress suites, WPPP/HPPB contention and backpressure regressions, production ATC integration, and directed ATC tests. Suites
compile sequentially; independent cases within a suite can run in parallel.
The standalone engine uses behavioral FIFO/LUT models; production ATC cases
use generated cache RAM/FIFO models. See the
[test catalogs](wppp_integration_sim/README.md) for coverage boundaries.

Focused development runs are available, but do not replace the final gate:

```bash
tools/run_spr5.sh simulation sim-smoke
tools/run_spr5.sh simulation sim-integration-atc sim-atc-directed
```

The complete gate writes `logs/validation/<UTC>_<pid>/validation.json` and
before/after source manifests. `logs/validation/latest.json` is a full copy
of the latest successful receipt, including its immutable run-directory path. Compile submission
uses this receipt by default; `WPPP_VALIDATION_RECEIPT` selects an explicit
receipt path. Failed/incomplete runs cannot replace a valid receipt, and a
source mismatch prevents its reuse. A previous run's PASS is evidence only
for its recorded inputs.

## 5. Submit Compilation and Hand Off

After the complete simulation gate succeeds:

```bash
tools/run_spr5.sh compile quartus-quick
# For implementation and timing evidence:
tools/run_spr5.sh compile quartus-full MIN_WNS=-0.799
```

Compilation uses `sbatch`, Quartus 25.3, 20 CPUs, and 60 GB on SPR5. Submission
returns immediately with a job ID and unique
`logs/spr5_compile_<UTC>_<pid>/` artifact directory. Save that output and hand
control back; the job sends its status pings. Do not keep an agent or polling
loop waiting. Submit quick and full sequentially in one worktree, or use
separate worktrees; their Quartus databases must not be shared concurrently.

Keep the submitted worktree unchanged while queued or running. The workflow
checks the validation receipt and source identity and reserves the worktree;
use another checkout for further changes. A successful submission means queued,
not compiled. A quick pass proves elaboration only. Full compile additionally
requires a successful fresh flow and the selected timing gate, which defaults
to `coreclkout_hip` setup WNS >= 0 ns. The explicit −0.799 ns setting above
implements the current project handoff target. Use one seeded submission per
private worktree. [Three-seed example](WORKFLOW_LOCAL_SPR5.md#submit-three-placement-seeds)

## 6. Inspect Status on Request

Run the bounded read-only status command for the current reservation:

```bash
tools/run_spr5.sh compile-status
```

It uses `squeue` and, when needed, `scontrol`, with recorded artifacts. For a
historical run, use its recorded run directory and job ID below. Do not
infer success from the disappearance of a job from Slurm or from an old report
in `hardware_test_design/output_files`.

```bash
wppp_run_dir='logs/spr5_compile_RUN_ID' # replace with the printed run directory
python3 -m json.tool "$wppp_run_dir/submission.json"
wppp_job_id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["job_id"])' "$wppp_run_dir/submission.json")
squeue -j "$wppp_job_id" -o '%.18i %.12T %.10M %.30R'
python3 -m json.tool "$wppp_run_dir/job_result.json"
```

`job_result.json` appears only when the batch finalizer completes. While queued,
Slurm output files may not exist. If the terminal JSON is absent, inspect the
recorded `slurm-<job_id>.out` and `.err` and any `full/result.json` or
`quick/result.json`. Slurm accounting is disabled on this installation, so
`sacct` is not the fallback. A successful empty `squeue` result means only that
the job is no longer listed; a failed scheduler query leaves its state unknown.

Use the run's archived reports and hashes for final review; a later compile
can overwrite shared `output_files`. `full/report_archive.json` or
`quick/report_archive.json` records source and archive paths, SHA256 hashes,
and freshness. Current evidence is under
`reports/fresh/`; unchanged prior reports are retained under `reports/stale/`
and cannot supply PASS or WNS. The terminal status, reasons, source audit,
measured WNS, and archived flow/STA reports together establish the result.
Full timing closure also requires reviewing the remaining setup/hold summaries,
not just the selected clock gate.

## 7. Recover Without Losing Evidence

| Observation | Action |
| --- | --- |
| `sbatch` explicitly rejects submission with a nonzero exit | Preserve the manifest and error. The wrapper releases the reservation for a confirmed rejection. Check Slurm availability/resources, then submit into a new run directory. |
| `sbatch` times out or returns an unusable response | Submission may have succeeded. The reservation remains; do not retry blindly. Preserve submit output and identify the exact job through scheduler/controller records before reconciliation. No confirmed job ID does not prove that no job exists. |
| Job remains `PENDING` | Read the one-shot `squeue` reason. Resource or priority waits require no source edits or rerun. Keep its reservation until it finishes or is deliberately canceled. |
| Job is running, no final JSON | This is normal. Inspect current logs only when status is requested, then hand back. |
| Job vanished, no terminal JSON | Check scheduler-query success and Slurm logs. Cancellation, timeout, node failure, or a killed finalizer may leave incomplete artifacts. Record outcome as unknown/incomplete, never PASS; preserve the directory before retry. |
| Terminal `compile_fail` | Read its first meaningful error and nested result. Resolve setup/IP/tool errors or RTL errors, then apply the rerun rules in [WORKFLOW.md](WORKFLOW.md). |
| Terminal `timing_fail` | Inspect archived STA reports and the actual WNS. Record the submitted minimum and actual WNS. Document any separate board-release decision. |
| Source mismatch or worktree already reserved | Preserve the audit. Wait for the owning job or choose an isolated worktree. Validate changed inputs again. Never remove a reservation merely because a job is slow. |
| Ping missing or delivery error | Read terminal JSON and Slurm logs. A notification outage does not justify rerunning Quartus. Check the private environment/transport separately; use a dry run before any deliberate manual ping. |

To intentionally cancel a mistaken submission, use `scancel <job_id>`. Preserve
its ID, reason, and logs, then confirm with one successful `squeue -j <job_id>`
that it is no longer active before reclaiming its worktree. Hard termination
can bypass finalization, so a cancellation does not guarantee a terminal JSON
or final ping. Do not report a timeout/cancellation as a timing failure.

After verifying that the reservation's job has ended, release it with:

```bash
tools/run_spr5.sh compile-release
```

Release checks terminal/not-found scheduler state and absence of a live lock;
an unavailable or ambiguous scheduler query fails closed. It does not cancel
the job. A reservation with no confirmed job ID cannot be released by guessing
that submission failed. Identify the exact job using the scheduler/controller
and submission logs, then reconcile its ownership and terminal state. Preserve
the reservation and use another worktree while that outcome is unresolved.
Do not delete `.workflow/compile-reservation.json` manually to bypass a live
or unknown owner.

If Quartus fails immediately after an interrupted compile with an unusable
reporting database (for example Error 23782), first establish that no job or
local Quartus process owns this worktree. Preserve the complete failed run and
source audit. Archive, rather than delete, the local database/output trees:

```bash
python3 - <<'PY'
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys

repo = Path.cwd().resolve()
sys.path.insert(0, str(repo / 'tools'))
from workflow_guard import quartus_lock

with quartus_lock(repo):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    archive = repo / 'logs' / ('quartus_interrupted_' + stamp)
    archive.mkdir(parents=True, exist_ok=False)
    for name in ('qdb', 'output_files'):
        source = repo / 'hardware_test_design' / name
        if source.exists():
            shutil.move(str(source), str(archive / name))
    print(archive)
PY
make quartus-preflight
```

Run this only after verifying the job has ended and releasing its reservation.
The shared lock protects the archive operation from a concurrent new compile
or IP generation. Do not move another worktree's files or the generated IP trees.
Revalidate if source/IP changed, then submit a new compile with new evidence
paths. Preserve the original failed attempt alongside the retry.

## Handoff Record

Every handoff should name:

- branch/commit, worktree path, input digest, and validation receipt;
- exact simulation command, aggregate/per-suite results, PASS counts, separate
  XFAIL count, and tool versions;
- compile job ID, run directory, manifest/submission paths, and timing threshold;
- current stage: submitted/pending, running, terminal pass/failure, or incomplete;
- on completion, terminal JSON, archived reports and hashes, source audit, and
  measured WNS; notification delivery is a separate observation;
- remaining limitations and whether any inputs changed after validation.

Do not claim full compile or timing success from synthesis alone. The workflow
ends at simulation and compilation; it does not test or program a board.
