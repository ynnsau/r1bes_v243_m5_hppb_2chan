# Local Simulation to SPR5 Compile Workflow

This is the authoritative runbook for the local-SPR5 hybrid flow. All source,
RTL debugging, test development, and simulation happen on the local
workstation. SPR5 receives only an exact commit that has passed the complete
local expected-pass simulation suite, and it runs only the Quartus compile and
POF conversion.

Use [`README_LOCAL_MACHINE.md`](README_LOCAL_MACHINE.md) for a fully local run,
including local Quartus and cgroups. Use [`WORKFLOW.md`](WORKFLOW.md) for the
cluster-native or multi-host procedure. This hybrid flow does not use `srun`
for simulation and does not start an agent or polling monitor after `sbatch`.

## Fixed Contract

The hybrid workflow has these non-negotiable gates:

1. Stage only the relevant source, RTL, test, documentation, QSF/SDC, and
   top-level IP-descriptor changes. Never use `git add -A` in the Quartus tree.
2. Run `make -C remap_sim sim-full` locally with the workstation Questa setup.
3. If any test fails, do not commit, push, SSH-align a replica, or submit
   Slurm. Diagnose and fix the failure, stage the corrected relevant files,
   and run the complete `sim-full` tier again.
4. After every maintained test passes, commit exactly the staged index and push
   the current branch without force.
5. On SPR5, select one free clean replica from
   `/research/yans3/gitdoc/remap_multi_compile_ssh/remap_00` through
   `remap_08`, fetch the pushed branch, and detach it at the exact tested SHA.
6. Submit one `sbatch` compile using Quartus 25.3, 20 CPUs, 60 GB, the `def`
   partition, and `janux-spr5.csl.illinois.edu`.
7. Hand control back immediately after submission. The Slurm job wrapper owns
   compile start, finish, timing-failure, and tool-failure notifications.

The timing acceptance threshold remains `coreclkout_hip` setup WNS no worse
than `-0.9 ns`. A zero Quartus exit without acceptable timing and a fresh POF
is not a passing compile.

## 1. Prepare the Local Tool Environment

Follow the shell setup in [`README_LOCAL_MACHINE.md`](README_LOCAL_MACHINE.md).
Simulation runs directly through local `make`; do not invoke
`remap_sim/srun_spr5.sh`.

Before staging, inspect the existing tree and running tools:

```bash
repo=/home/yans3/Documents/r1bes_v243_remap_l2_main_incremental
git -C "$repo" status --short --branch
git -C "$repo" diff --stat
git -C "$repo" diff --cached --stat
pgrep -af 'quartus|qsys|vsim|vopt'
```

The repository normally contains generated and untracked Quartus/Questa
collateral. Preserve it locally, but do not include it in the hybrid commit.

## 2. Stage Only Relevant Files

Name every staged path explicitly. A typical change may include:

```bash
git add -- \
  CHANGE.md \
  docs/<affected-document>.md \
  hardware_test_design/common/<affected-rtl>.sv \
  hardware_test_design/constraints/cxltyp2_ed.sdc \
  hardware_test_design/cxltyp2_ed.qsf \
  hardware_test_design/ip/<affected-descriptor>.ip \
  remap_sim/README.md \
  remap_sim/rtl/rtl.f \
  remap_sim/tb/<affected-test>.svh
```

Do not stage `logs/`, `output_files/`, `db/`, `incremental_db/`, `qdb/`,
`.qsys_edit/`, generated IP `sim/` or `synth/` directories, reports, SOF/POF
files, transcripts, waveforms, or backup files. The coordinator rejects known
generated paths even if they were explicitly staged.

Every staged file must match its working-tree copy. Other material tracked
changes must be staged or moved to a separate worktree so the locally simulated
bytes equal the committed bytes. Unstaged `.qsys_edit` GUI state is tolerated
because it is not a simulation or synthesis input.

## 3. Preflight the Hybrid Run

Give every attempt an issue-scoped unique run ID and an explicit commit
message:

```bash
cd /home/yans3/Documents/r1bes_v243_remap_l2_main_incremental

python3 tools/run_local_spr5_hybrid.py run \
  --run-id <issue>_YYYYMMDDThhmmssZ \
  --commit-message "<scope>: <specific change>" \
  --jobs 16 \
  --dry-run
```

The dry run validates the repository, current branch, staged paths, generated
artifact exclusions, and exact staged-tree hash. It prints the local simulation
and remote handoff parameters but does not simulate, commit, push, connect to
SPR5, create remote files, or submit Slurm.

## 4. Run the Local Gate and Submit

After the dry run is correct, remove `--dry-run`:

```bash
python3 tools/run_local_spr5_hybrid.py run \
  --run-id <issue>_YYYYMMDDThhmmssZ \
  --commit-message "<scope>: <specific change>" \
  --jobs 16
```

The coordinator performs this ordered transaction:

1. Record the staged file list, staged Git tree, and staged diff SHA-256.
2. Run the complete local `sim-full` tier with `JOBS=12` in a unique directory:
   `remap_sim/logs/<run-id>_local_full/`.
3. Require a zero command status and a `summary.json` with profile `full`,
   `fail_count=0`, and every result classified `PASS`.
4. Revalidate that the staged file list, tree, and diff hash did not change
   during simulation.
5. Commit only the index, verify that the commit tree exactly matches the
   simulated staged tree, and push the current branch without force.
6. Verify that the remote branch tip is the exact new commit.
7. Connect to `yans3@janux-spr5.csl.illinois.edu` and transmit the coordinator
   itself over standard input for the remote selection step; no permanent
   helper installation outside Git is required.
8. Lock the nine-replica pool, select the lowest-numbered clean replica without
   an active Slurm job, fetch the branch, and detach at the exact SHA.
9. Write `/research/yans3/gitdoc/remap_multi_compile_ssh/runs/<run-id>/run.json`
   and submit [`tools/spr5_compile_job.sh`](tools/spr5_compile_job.sh).
10. Print the replica, job ID, immutable run manifest, Slurm logs, and expected
    `result.env`, then return immediately.

There is no option to skip or replace `sim-full`. If local simulation fails,
the coordinator stops before creating a commit. The implementation agent must
fix the failure and begin again with a new empty log directory.

## 5. SPR5 Compile and Notification Ownership

The Slurm wrapper verifies the exact SHA and a clean tracked tree before
starting Quartus. It then runs:

```bash
module load quartus/25.3
quartus_sh --flow compile cxltyp2_ed -c cxltyp2_ed
quartus_pfg -c convert.pfg
```

The wrapper requires fresh STA, SOF, and POF artifacts, verifies that source did
not change during compilation, parses the `coreclkout_hip` WNS, and copies the
POF to `/fast-lab-share/yans3/bitstreams/remap_bitstream/` with the replica,
run ID, and timestamp in its name.

Notification ownership is entirely job-local:

* `compile-start`, mid priority: sent after the Slurm allocation begins and
  immediately before Quartus setup/compile.
* `compile-finish`, mid priority: sent only after Quartus, PFG, fresh-artifact,
  source-integrity, and `WNS >= -0.9 ns` checks pass.
* `timing-error`, high priority: sent when Quartus/PFG completes but WNS misses
  the threshold.
* `compile-error`, high priority: sent for tool, license, source-integrity,
  missing-artifact, PFG, or other unexpected failures.

`sbatch --export=ALL` carries the configured notification transport into the
job. Notification delivery remains best effort and cannot change a valid
compile into a failure.

The wrapper writes terminal state to:

```text
/research/yans3/gitdoc/remap_multi_compile_ssh/runs/<run-id>/result.env
```

No Codex sub-agent, low-effort monitor, polling loop, or detached manifest
monitor is started. If the user later asks for status, inspect `squeue`, the
manifest, Slurm logs, and `result.env` read-only at that time.

## 6. Failure and Recovery Rules

* Local simulation failure: fix and rerun the full local gate. Never push the
  failing candidate through this workflow.
* Commit failure: correct the local Git configuration/index and rerun. Nothing
  has been pushed or submitted.
* Push failure: the tested commit remains local, but no SPR5 job is submitted.
  Resolve the push explicitly and verify the remote tip before submission.
* No free replica: do not disturb a busy or dirty replica. Wait or ask the user
  which existing state may be reconciled.
* SSH or `sbatch` failure: the pushed commit remains valid, but no compile is
  claimed. Preserve any `launch_error.json` under the run directory.
* Compile/timing failure: the job wrapper records and pings the result. Do not
  automatically retry or move another replica without a new user request.

## 7. Handoff Record

The immediate handoff must report:

```text
Run ID:
Local summary.json:
Staged paths committed:
Branch and exact commit:
Remote replica:
Slurm job ID:
Run manifest:
Slurm stdout/stderr:
Expected result.env:
Notification owner: SPR5 job wrapper
Agent monitor started: no
```
