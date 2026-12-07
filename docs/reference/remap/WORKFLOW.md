# Codex RTL Debug-and-Compile Runbook

This runbook is for turning real-system remap failures into simulation
coverage, applying the smallest correct RTL fix, and keeping Quartus timing
stable. It is written for the current `remap_v2` project flow and is
authoritative for procedure and acceptance gates, not for the result of a
particular run. The [documentation map](docs/README.md) identifies the owner of
issue state, incident evidence, module contracts, and verification snapshots.

This document remains the cluster-native and multi-host workflow. For local
simulation followed by one SPR5 `sbatch` compile, use
[`WORKFLOW_LOCAL_SPR5.md`](WORKFLOW_LOCAL_SPR5.md). For simulation and Quartus
both running on the workstation, use
[`README_LOCAL_MACHINE.md`](README_LOCAL_MACHINE.md).

## Core Rules

* Codex may modify RTL, tests, and documentation when implementing a diagnosed
  fix.
* During test-case generation and simulation, do not change RTL just to make a
  test pass.
* RTL changes are allowed only after a concrete RTL bug or timing bug is
  identified.
* Every RTL behavior change must be recorded concisely in `CHANGE.md` with its
  issue ID, commit, and run/manifest identity when available.
* `BUG.md` is the issue/status index. Give cross-run incidents a stable ID and
  keep detailed root cause, competing hypotheses, capture interpretation, and
  experiment history in one canonical `debug_targets/*.md` record.
* Add or update `remap_sim/README.md` whenever a simulation test is added,
  promoted, demoted, renamed, given new plusargs, or classified as XFAIL/manual.
* Add or update the relevant
  `hardware_test_design/common/afu/remap_v2_module_docs/*.md` file whenever an
  RTL bug is found, an RTL fix is made, a timing fix changes structure, or any
  `remap_v2.sv` module behavior/assumption changes.
* Commit only intentional source/doc/test changes. Do not commit generated
  Quartus/Questa/IP/log/build output unless the user explicitly asks.
* Quartus timing is acceptable only if `coreclkout_hip` setup WNS is not worse
  than `-0.9 ns`.
* Prefer chat/status updates for normal interactive progress. Use generic
  workflow notifications through `tools/send_workflow_ping.py` for unattended
  or action-required events. Do not hardcode the transport in workflow steps;
  use `--event` and `--priority`, and let the helper select Pushover, email,
  or the configured transport.
* Send high-priority notification for any simulation test case that errors,
  any compile error, any timing failure, and any tool/license/environment error
  that blocks progress.
* Send mid-priority notification whenever stopping the workflow for any reason,
  including a normal handoff, an explicit user-requested pause, or after a
  high-priority error notification.
* Send mid-priority notification at the start and finish of every long Quartus
  compile or other unattended compilation.
* For one multi-target compile run, the exact-commit launcher/monitor sends one
  aggregate start and one aggregate finish/error ping. Suppress per-target
  notifications so replicas do not produce duplicate mobile alerts.

## Repository Ground Rules

Use `remap_16inflight` as the default branch for future remap RTL work. Its
RTL baseline is the verified sixteen-inflight state at commit `e42e5f0`; later
workflow/tooling-only commits on the branch do not change that RTL baseline.
Create feature branches from `remap_16inflight` and leave `full_ai_looping`
unchanged unless the user explicitly selects it.

Use these project defaults unless the user gives a different target:

```bash
# simulation / Questa
module load quartus/26.1

# Quartus quick/full compile
module load quartus/25.3
```

The active simulation top is `afu_maint_tb` through `remap_sim/Makefile`. The
old AFU-only `afu_top_tb` flow is deprecated and archived under
`remap_sim/old_test/`.

Before staging or reverting anything:

```bash
git status --short
git diff --stat
```

This repo often contains untracked generated files from Quartus, Questa, IP
generation, and simulation logs. Treat those as generated artifacts unless
the user explicitly asks to manage them.

Use the tiered runner for authoritative expected-pass regression. It requires a
zero process status, no Questa fatal/error marker, and an explicit `Errors: 0`;
it writes `plan.json`, per-test result JSON, and `summary.json`. Passing logs
are compressed and failures retain raw logs plus one verbose rerun. Old
`.status` files from before this runner are not authoritative.

## Launching With Current Codex Tooling

Start Codex from this repository and explicitly point it at this runbook. For
a controlled single-module run, use a prompt like:

```text
Follow WORKFLOW.md. Target module: <module>.
Goal: reproduce and debug <real-system symptom>.
Start at Step 1. Read the cross-module assumptions and target debug file before
creating a test. Do not edit RTL until a targeted test fails and root cause is identified.
After any RTL fix, update BUG.md, CHANGE.md, and remap_sim/README.md as required.
Also update the affected remap_v2 module doc under
hardware_test_design/common/afu/remap_v2_module_docs/.
Run focused simulation first, then full regression if appropriate.
Ask before launching full Quartus compile.
```

For a more autonomous full loop, use:

```text
Follow WORKFLOW.md end-to-end for the next highest-risk remap_v2 module.
Use real-system edge-case debugging as the priority.
Generate or improve a simulation test, diagnose failures, fix RTL only after root cause,
validate with focused regression, update docs, commit, and push.
Stop before Quartus full compile unless I approve it.
```

Use a fresh branch for a long autonomous loop so source changes, generated
tests, documentation updates, and commits stay isolated from other work. A
typical branch name is `full_ai_looping`.

Before every debug pass, read the cross-module assumption section in
[`hardware_test_design/common/afu/remap_v2_module_docs/README.md`](hardware_test_design/common/afu/remap_v2_module_docs/README.md)
and the relevant active target under [`debug_targets/`](debug_targets/).
Do this even if the target module is familiar; several real-system assumptions
are software contracts rather than RTL limitations.
For hardware debug that needs scripted Signal Tap capture or export, also read
[`debug_targets/signal_tap_cli.md`](debug_targets/signal_tap_cli.md).
Any capture used as issue evidence must follow that document's
[capture-metadata contract](debug_targets/signal_tap_cli.md#capture-metadata)
and identify the issue, programmed bitstream/source commit, compile run, STP
setup, trigger, workload, and capture time.

## Test-Generation Contracts

Apply these project contracts before creating a new edge-case test:

* Host/CXLIP writes are paired single-beat transactions. The real CXLIP is
  assumed to present AW and W together and accept them together. Do not create
  host-side AW-only or W-only break tests unless this platform contract changes.
* MC-side write issue is also a paired AW/W contract in this project: the MC
  path is assumed to assert/deassert AW ready and W ready together for these
  single-beat writes. Do not create MC AW/W split-ready reproducers unless the
  platform contract changes.
* Internal copy traffic may use normal AXI-style sequencing. In maintenance
  simulation, `maint_axi_ports_to_mc_axi4` buffers copy AW and W separately and
  presents a paired write to remap once both sides are available.
* Host IDs are limited to 8 effective bits by platform contract. Low-8 owner
  tables are intentional; the required behavior is to stall on an active
  low-8 owner-slot conflict, not to support independent high-ID aliases.
* Host response `rready` and `bready` are assumed always high in the real CXLIP
  path. Do not create host response-ready throttling bug reproducers or RTL
  fixes unless this platform contract changes.
* Raw CXLIP `aruser`, `awuser`, and `wuser` are not trusted policy inputs.
  Tests may poison them to check non-leakage, but RTL must not classify host
  traffic from those raw sidebands.
* Boot/unconfigured traffic (`remap_en == 0`) must pass through without MR/FL,
  shared-TLB, lazy-allocation, zero-refill, or copy dependencies.
* Order-sensitive maintenance/remap tests should target only order 0 or order
  9 unless the user explicitly asks for unsupported-order exploration. For
  order 9, assume the HPA starts at MR-line entry index 0; equivalently, the
  HPA is 2MB aligned and the 512-page range begins on an MR-line boundary.
* Current real-system software does not issue CSR-side `FN_FREE` through
  `csr_fn_*`; allocation/free lifecycle operations in the active flow come
  from the non-CSR `fn_*` side. Keep CSR `FN_FREE` regressions for RTL coverage,
  but do not use CSR-free overlap as the active real-system crash hypothesis
  unless this software contract changes.

## Workflow

### 1. Pick A Target Module

Select a module based on real-system symptoms, recent edits, poor coverage,
known timing pressure, or a suspicious hardware debug signature.

Before generating a test, read the target module document under
[`hardware_test_design/common/afu/remap_v2_module_docs`](hardware_test_design/common/afu/remap_v2_module_docs/README.md)
including the cross-module assumptions, then read the relevant
[`debug_targets`](debug_targets/) file. Check whether the observed symptom
contradicts the documented boundary, expected behavior, assumptions, or current
software contract before writing a new test.

For any new simulation that requires MR lookup, `FN_ALLOC`, `FN_COPY`, or lazy
allocation to work, do not start the actual traffic phase immediately after
`tb_online_fl_lists()`. That helper only proves the 4-line/64-page FL_ZERO
startup mark. The default precondition for normal MR/lazy tests is:

```systemverilog
tb_wait_clean_fl_pages("<test> prefill", TB_ZERO_REFILL_HIGH_PAGES,
                       TB_ZERO_FL_ONLINE_TIMEOUT_CYCLES);
tb_wait_mr_fl_idle("<test> prefill idle", TB_ZERO_FL_ONLINE_TIMEOUT_CYCLES);
```

This waits for the current 576-page clean-list high watermark and for refill
to drain before host or maintenance pressure starts. Only tests explicitly
targeting startup refill or low-clean-list pressure should begin from the
64-page online window, and the testcase/debug-target note must call out that
exception.

High-value current targets:

* `shared_banked_tlb_16k`: TLB throughput, same-source response merge,
  duplicate-page miss pressure, TLB flush interaction.
* `remap_from_cxlip`: host ingress classification, TLB-on/off remap credit,
  FIFO pressure, low-8 ID tracking, `stall_mem`.
* `lazy_alloc_from_mc`: lazy MSHR capacity, same-page pending FIFO behavior,
  stale MR-zero responses, post-issue replay.
* `mr_fl_manager`: CSR FN sequencing, FL_ZERO pop, FL_DIRTY push, invalid free
  skip, copy/TLB flush ordering.
* `fl_zero_refill_engine`: dirty-to-clean refill, zero-write outstanding cap,
  low-8 write ID reuse, delayed write-data sideband.
* `remap_copy_frontdoor_mux`: host/copy ingress staging, owner lifetime,
  accepted request preservation.
* `remap_to_mc_mux`: table/TLB insert, write-data side tables, low-8 response
  ID ownership, debug capture.

Current focused debug targets:

* [Clean-FL zero-refill lazy allocation target](debug_targets/clean_fl_zero_refill_lazy_alloc.md):
  separate open clean-page investigation created on 2026-06-30 for lazy
  allocations that return pages which are not fully zeroed. Do not merge its
  FL_ZERO publication hypotheses into the TLB orphan incident without new
  evidence.
* [`TLB-LAZY-ORPHAN-2026-07-08`](debug_targets/tlb_real_system_crash_no_stp_trigger.md):
  active lazy-MSHR/TLB-liveness target from capture
  `TLB-LAZY-ORPHAN-2026-07-08/STP-20260708-01`. The TLB-enabled crash appears
  as accepted request/no-response after an MSHR reaches `IDLE` with a retained
  pending request. Drain-confirm and bounded owner recovery are
  implemented and simulation/compile verified; real-system validation remains
  open. The captured behavior is liveness, not
  MR data corruption, while Signal Tap `dbg_err_valid` triggers stay quiet.
  Prioritize shared-TLB liveness, TLB-on remap-credit
  accounting, TLB insert/flush ordering, host request accounting, and
  STP-visible non-error progress signatures.
* [MR lazy-free corruption under order 0/aligned order 9](debug_targets/mr_lazy_free_order0_order9.md):
  historical RTL regression target for always-lazy HPA mappings, TLB disabled,
  CSR frees limited to order 0 or 2MB-aligned order 9, and detection of stale
  lazy reissue/post-issue traffic to a CPA PFN after the MR entry has been
  freed. Do not treat this as the active real-system path while software does
  not issue CSR-side `FN_FREE`.

Log:

```text
Target module:
Real-system symptom or coverage gap:
Reason for priority:
Relevant RTL files:
Relevant existing tests:
Relevant debug preserves / Signal Tap nodes:
Known timing sensitivity:
Do-not-break invariants:
```

### 2. Generate A Targeted Test

Create a test that checks design behavior, not implementation shortcuts.
Prefer natural directed reproductions. Use fault injection only when the real
corrupted state is hard to create naturally.

Test classes:

* Passing regression: natural stimulus that should pass after the fix and stay
  in `MAINT_TESTS`.
* Manual breaker: useful stress or long test that is not part of default
  `sim-full`.
* Expected-fail reproducer: fault-injection or symptom-first test that should
  fail with a specific marker; keep it in `MAINT_EXPECTED_FAIL_TESTS`.

Common externally visible invariants:

* No valid MR entry with zero CPA PFN, such as `0x80000000`.
* No duplicate nonzero CPA PFN assigned to distinct HPA MR entries unless the
  operation intentionally shares pages.
* No stale TLB hit after the relevant flush has completed.
* No dropped accepted host request.
* No response ID owner overwrite or low-8 ID alias under the platform contract.
* No FIFO pressure/collision debug error under the intended throttle.
* Bounded forward progress under slow fake-MC response pressure.

Do not modify RTL during this step.

Log:

```text
Test name:
Test class:
Bug hypothesis or coverage goal:
Expected behavior:
Stimulus:
Pass/fail condition:
Expected marker if XFAIL:
Default plusargs:
Order assumption:
Reason for inclusion/exclusion from MAINT_TESTS:
```

### 3. Run Targeted Simulation

Run a focused Questa simulation before editing RTL.

Common commands:

```bash
make -C remap_sim compile
make -C remap_sim sim SIM_RUN_NAME=<test> SIM_LOG_DIR=logs/<topic> SIM_PLUSARGS=+<TEST>
make -C remap_sim sim-fast SIM_PLUSARGS=+<TEST>
make -C remap_sim sim-smoke JOBS=4 WORKFLOW_NOTIFY=0
```

`sim-fast` means skip compilation and debug/transcript setup; it does not add
the `+FAST_INIT` fixture. Use `+FAST_INIT` directly only for a test that does
not validate boot, refill, FL zeroing, or FL counters. The tiered runner selects
fast versus cold initialization automatically, and `sim-init-equivalence`
checks a representative allocation/zero case in both modes.

The tiered expected-pass runner sends one aggregate start notification and one
finish or error notification when `WORKFLOW_NOTIFY != 0`. Expected-fail
reproducers retain their classification notifications. Disable notifications
for short local runs:

```bash
make -C remap_sim sim-smoke WORKFLOW_NOTIFY=0
```

For expected-fail reproducers:

```bash
make -C remap_sim sim-repro-parallel JOBS=1 MAINT_EXPECTED_FAIL_TESTS=<TEST> REPRO_LOG_DIR=logs/<topic>
```

Long response-latency or request-side backpressure tests may need their
established watchdog overrides. For example, `RUN_REMAP_CREDIT_OVERRUN_REPRO`
normally uses `+HOST_RESP_TIMEOUT_CYCLES=0`, and
`RUN_LAZY_1024_CLEARED_WRITE_STRESS` needs an explicit
`+LAZY_CLEARED_TIMEOUT=<cycles>` outside the parallel harness. These overrides
do not model host `rready`/`bready` deassertion.

Log:

```text
Simulation command:
Result:
Log path:
Waveform path:
Warnings/errors scan result:
Relevant counters/debug state:
```

### 4. Debug Before Editing RTL

For every failure, identify the first real mismatch before touching RTL. If the
targeted run passes, use the Debug OK outcome below and do not invent an RTL
change.

Log:

```text
First failing assertion/signal:
Cycle/time of failure:
HPA/CPA/ID/channel involved:
Expected value:
Actual value:
Last accepted upstream request:
Matching downstream response or missing response:
Module-local state:
Likely RTL cause:
Why this is not only a testbench contract issue:
```

Classify the result or failure:

* RTL correctness bug.
* Timing/structure bug that may be logically correct in sim but unsafe in
  Quartus.
* Testbench expectation bug.
* Documentation/contract mismatch.
* Tool/license/environment issue.

Only edit RTL after forming a concrete bug explanation.

Outcome gate:

* Debug OK / no RTL bug found:
  * The targeted test passes, or the observed behavior matches an already
    documented contract.
  * Do not edit RTL.
  * If coverage was added, keep the test only if it checks a real contract;
    update `remap_sim/README.md` and `CHANGE.md` with the new coverage and
    result.
  * If the debug session exposed a missing or unclear module assumption, update
    the relevant module doc even when no RTL changes are made.
  * If no files changed, report the module, command, log path, and why the
    concern is closed for now.
  * Send a mid-priority checkpoint if this was an unattended workflow step or
    if the user is waiting on a handoff.
* Debug found / RTL bug found:
  * Keep the pre-fix failing log or XFAIL marker.
  * Record the first mismatch and the exact RTL root cause before changing RTL.
  * Add or update `BUG.md` with trigger, failure signature, why older
    simulation missed it, fix summary, and regression.
  * Continue to Step 5.
* Testbench or contract issue:
  * Fix the test or documentation, not RTL.
  * State the contract that makes the original bug hypothesis invalid.
  * Run the corrected test and document whether it is a passing regression,
    manual breaker, or XFAIL.
* Tool/license/environment issue:
  * Send a high-priority `tool-error` ping with the failing command and log.
  * Stop after a mid-priority `workflow-stop` summary unless there is a clear
    local fallback.

### 5. Fix RTL With Timing In Mind

Apply the smallest correct fix. Do not hack around the test.

Timing rules:

* Prefer registered staging over widening same-cycle ready/valid paths.
* Do not add combinational fan-in to `stall_mem`, host ready, MC ready, or
  MR/FL manager write-data selection without a timing justification.
* Avoid feeding debug predicates into wide payload register enables.
* Preserve event summaries, counters, and one-cycle snapshots for debug; do
  not preserve wide live maps or indexed update cones unless the hardware
  debug need is explicit.
* If adding `preserve_for_debug`, state whether `hardware_test_design/remap.stp`
  should probe it and why the signal is safe for timing.
* For CLI Signal Tap setup or capture/export, follow
  [`debug_targets/signal_tap_cli.md`](debug_targets/signal_tap_cli.md). Use
  `quartus_stp` for `.stp` project setup and Tcl acquisition; export captures
  to `.vcd`, `.csv`, or `.tbl` for review.
* For low-8 host ID tables, keep the platform assumption: real CXLIP uses only
  8 effective host ID bits. Stall on active owner-slot conflict; never
  overwrite live owner state.

Log:

```text
Files changed:
Summary of RTL change:
Why this fixes the bug:
Timing risk:
Debug visibility added/removed:
Risk/side effects:
```

### 6. Re-run The Targeted Failing Test

Run the exact failing test again with the same plusargs/log directory naming
style.

If it still fails, return to Step 4.

If it passes:

```bash
git status --short
git diff --stat
git diff --check
```

Update docs before committing:

* `BUG.md` for issue state, severity, and the canonical debug-target link.
* The canonical `debug_targets/*.md` file for trigger, evidence, root cause,
  rejected hypotheses, fix reasoning, and unresolved validation.
* `CHANGE.md` for a concise outcome tied to issue ID, commit, and run identity.
* `remap_sim/README.md` for new or changed simulation status.
* `hardware_test_design/common/afu/remap_v2_module_docs/<module>.md` for any
  changed module boundary, expected behavior, assumption, timing-sensitive
  structure, or newly discovered edge-case focus.
* `PROJECT.md` / `AGENT.md` only when architecture assumptions or handoff
  notes changed.

Commit only the intentional files:

```bash
git add <changed_files>
git commit -m "fix(<module>): <short bug description>"
git push
```

Log the full commit hash in the issue record and each later verification run.

### 7. Run Focused Neighbor Regression

Before full regression, run tests that cover adjacent contracts. Choose the
set based on the module touched.

For the current TLB/lazy-MSHR incident, use the maintained focused tier:

```bash
make -C remap_sim sim-focused JOBS=4 FOCUSED_LOG_DIR=logs/<topic>
```

For a custom neighbor set, use `sim-full` with an overridden `MAINT_TESTS`.
The runner still records the exact selected list in `plan.json`:

Examples:

```bash
# TLB / remap_from_cxlip pressure
make -C remap_sim sim-full JOBS=4 SIM_LOG_DIR=logs/<topic> \
  MAINT_TESTS="RUN_TLB_HIT_MISS RUN_TLB_EFFECTIVE RUN_TLB_COUNTERS RUN_TLB_STRESS RUN_TLB_PENDING_STALL_REPRO RUN_TLB_RSP_COLLISION_READ_BREAKER RUN_TLB_RSP_COLLISION_WRITE_BREAKER RUN_REMAP_CREDIT_OVERRUN_REPRO RUN_TLB_OFF_REMAP_CREDIT_BREAKER"

# lazy / refill / FL
make -C remap_sim sim-full JOBS=4 SIM_LOG_DIR=logs/<topic> \
  MAINT_TESTS="RUN_LAZY_ALLOC RUN_TLB_OFF_LAZY_STRESS RUN_LAZY_PENDING_SAT RUN_FL_ZERO_STALL RUN_REFILL_WR_DATA_ALLOW_REPRO RUN_REFILL_ID_THROTTLE RUN_TLB_OFF_LAZY_FREE_ZERO_PFN_REPRO RUN_LAZY_MSHR_ALL_USED_REPRO"

# copy / frontdoor / owner
make -C remap_sim sim-full JOBS=4 SIM_LOG_DIR=logs/<topic> \
  MAINT_TESTS="RUN_BOOT_ID_ALIAS_STRESS RUN_BOOT_MUX_STRESS RUN_REMAP_CREDIT_OVERRUN_REPRO RUN_FN_COPY RUN_FN_COPY_STRESS"
```

Boot/refill/FL protocol tests in a mixed custom set automatically use cold
initialization. Passing logs are `.gz`; failure logs and the automatic verbose
rerun remain uncompressed. Set `SIM_FAILURE_WLF=1` before a run when a failure
waveform is worth the storage cost.

For clean-FL high-watermark debugging, run the manual long breaker separately:

```bash
make -C remap_sim sim SIM_RUN_NAME=RUN_REFILL_HIGH_WATERMARK_ZERO_ALLOC \
  SIM_LOG_DIR=logs/<topic> SIM_PLUSARGS=+RUN_REFILL_HIGH_WATERMARK_ZERO_ALLOC
```

If any focused case fails, return to Step 4 and do not proceed to full
regression.

### 8. Run Full Simulation Regression

Run all default passing tests, including the new regression if it is intended
to be part of `MAINT_TESTS`.

```bash
make -C remap_sim sim-full JOBS=8 SIM_LOG_DIR=logs/<topic>
```

Use `sim-nightly` for cold-only extended coverage. It raises the late-source
sweep to 256 trials and restores the historical 1024-page cleared-write stress:

```bash
make -C remap_sim sim-nightly JOBS=8 NIGHTLY_LOG_DIR=logs/<topic>-nightly
```

If the user asks to skip a long case, record it as skipped, not passed. Log
the last observed progress and whether any failure marker appeared.

Give the run a unique issue-scoped ID and record the full source commit, dirty
state, tool version, exact test list/plusargs, start/end time, and result. Keep
the runner's `plan.json` and `summary.json` next to the supporting artifacts.
They provide the source state, exact ordered test/plusarg plan, timing, and
classification; a reused or mutable log path alone is not a durable
verification reference.

If any test fails:

* Debug the failing test.
* Fix only after root cause is known.
* Re-run the exact failing test.
* Commit/push after that focused fix passes.
* Re-run the full regression.

### 9. Launch Quartus Compile

After full or explicitly agreed focused simulation passes, launch Quartus.

Quick elaboration:

```bash
module load quartus/25.3
cd hardware_test_design
../tools/workflow_notify_run.sh --kind compile --name "cxltyp2_ed quick elab" -- \
  quartus_syn --read_settings_files=on --write_settings_files=off cxltyp2_ed -c cxltyp2_ed --quick_elab
```

Full multi-target compile, when requested, uses the exact-commit launcher. The
requested full SHA must be the pushed remote branch tip. Run the read-only
preflight first, then repeat the same command without `--dry-run`:

```bash
cd /research/yans3/r1bes_v243_remap
source ~/.bashrc

base=/research/yans3/gitdoc/remap_multi_compile
target_map_args=()
# For the independent Tok worktree pool, use:
# base=/research/yans3/gitdoc/remap_multi_compile_tok
# target_map_args=(
#   --target-map a1=remap_a1_tok
#   --target-map spr2=remap_spr2_tok
#   --target-map spr5=remap_spr5_tok
# )
branch=<pushed-branch>
commit=<full-40-character-sha>
run_id=<issue-id>_YYYYMMDDThhmmssZ_<short-sha>

python3 tools/launch_remap_multi_compile.py \
  --base "$base" \
  --branch "$branch" \
  --commit "$commit" \
  --targets a1,spr2,spr5 \
  "${target_map_args[@]}" \
  --run-id "$run_id" \
  --dry-run

python3 tools/launch_remap_multi_compile.py \
  --base "$base" \
  --branch "$branch" \
  --commit "$commit" \
  --targets a1,spr2,spr5 \
  "${target_map_args[@]}" \
  --run-id "$run_id"
```

Two exact-commit compile pools are available:

* `/research/yans3/gitdoc/remap_multi_compile` is the primary pool.
* `/research/yans3/gitdoc/remap_multi_compile_tok` is the independent Tok
  worktree pool. Its repositories are named `remap_a1_tok`, `remap_spr2_tok`,
  and `remap_spr5_tok`, so both the dry-run and real launch must pass all three
  `--target-map` arguments shown above. Its run manifests and logs remain
  isolated under its own `runs/<run-id>/` tree.

Do not substitute default-name symlinks for the Tok `--target-map` arguments.
The monitor validates each manifest repository name against the resolved
worktree basename and rejects a manifest that records an alias instead.

The auxiliary linked worktree
`remap_multi_compile_tok/remap_spr2_tok_147f2eab_check` is not a compile target
and must not be aligned or submitted as part of the three-target flow. Select
the pool by setting `base` explicitly; do not mix targets or run artifacts
between the two bases.

The second pool isolates Git worktrees and run records, but it does not provide
different Slurm nodes. Each pool has a distinct stable published-CDF path under
the common NAS publish root: `remap_multi_compile_latest_ok.cdf` for the primary
pool and `remap_multi_compile_tok_latest_ok.cdf` for the Tok pool. Before
launching from the Tok pool while another three-target compile is active,
inspect the current Slurm jobs and ask the user whether the new run should
execute concurrently or wait. Confirm the selected base, exact pushed
branch/commit, and run ID before removing `--dry-run`.

The preflight is read-only: it does not fetch, check out, create files, submit
jobs, notify, or start a monitor. It rejects a non-tip SHA, tracked changes in
the compile replicas, missing/mismatched remotes, and selected workdirs with an
active Slurm job. The real launch aligns every selected replica to the exact
commit before submitting any job. Do not fall back to `launch_all.sh` or
manually update replicas for a new run.

The launcher writes an immutable, read-only manifest at
`<base>/runs/<run-id>/run.json`, with per-target wrappers and Slurm logs under
`<base>/runs/<run-id>/<target>/`. It suppresses target-local notifications and
sends one aggregate `compile-start` ping after submission. The default
`--monitor-mode start` starts the detached manifest-driven monitor; use
`--monitor-mode print` only to inspect the command, not for the normal flow.

The authoritative monitor interface is:

```bash
python3 tools/monitor_remap_multi_compile.py \
  --manifest <base>/runs/<run-id>/run.json
```

Do not start a second monitor when the launcher already started one. The
monitor validates exact-commit launch/final markers, artifact freshness,
root-job `sacct` completion, Quartus error markers, `coreclkout_hip` setup WNS,
and the published POF before classification. It publishes the best
timing-acceptable CDF, sends one aggregate `compile-finish` or high-priority
error ping, and finally writes immutable state to
`<base>/runs/<run-id>/result.json` including the notification return code.

After launch, assign one low-effort read-only agent to observe the manifest,
Slurm state transitions, and eventual `result.json`. That agent reports state
changes and escalates a missing/failed result; it does not edit files, launch a
duplicate monitor, independently classify raw logs, or consume a second long
compile. The deterministic monitor remains the pass/fail authority.

Log:

```text
Issue ID:
Run ID:
Manifest: <base>/runs/<run-id>/run.json
Result: <base>/runs/<run-id>/result.json
Source commit:
Compile command:
Quartus version:
Start time:
Targets/job IDs:
Artifact/published CDF paths:
```

### 10. Check Timing

Inspect final STA, focusing on `coreclkout_hip` setup WNS.

Log:

```text
WNS:
TNS:
Timing report path:
Top failing path family:
Timing status:
```

If WNS is worse than `-0.9 ns`:

* Treat timing as failed.
* Generate more paths if the current report is too narrow.
* Group failures by source/destination module and control cone.
* Apply a timing fix that preserves behavior.
* Re-run focused simulation for the touched path.
* Commit and push after focused simulation passes.
* Re-run Quartus compile or STA as appropriate.

Generate a wider final-database report reproducibly from a completed compile
replica with:

```bash
module load quartus/25.3
cd <compile-replica>/hardware_test_design
quartus_sta -t /research/yans3/r1bes_v243_remap/tools/report_coreclk_paths.tcl \
  5000 output_files/coreclk_5000_paths_summary.rpt summary
```

Timing result gate:

* Compile OK and timing OK:
  * `quartus_sh --flow compile` completed, POF generation completed if the
    target script includes `quartus_pfg`, and `coreclkout_hip` setup WNS is not
    worse than `-0.9 ns`.
  * Record the exact WNS/TNS, report path, compile job ID, and bitstream path.
  * Send `compile-finish` at mid priority. The multi-compile monitor already
    includes `worst_setup_wns` and `worst_repo` in this ping.
* Compile OK but timing failed:
  * Send `timing-error` or rely on the monitor's high-priority
    `compile-error` ping if it already classified the result as failed.
  * Do not call the design validated for hardware.
  * Extract additional failing paths before editing RTL, then return to Step 4
    with `Timing/structure bug` as the classification.
* Compile failed before STA:
  * Do not report stale WNS from an older `output_files` directory as the new
    result.
  * Use `result.json`, root-job `sacct` state, the run-specific target
    stdout/stderr paths in `run.json`, and `cxltyp2_ed.flow.rpt` to find the
    first failing Quartus stage.
  * Send `compile-error` at high priority and stop unless the failure is an
    obvious transient launch/tool issue that can be rerun safely.
* Timing fixed after RTL change:
  * Re-run the focused simulation for the touched path before re-launching
    compile.
  * Update `CHANGE.md` with both simulation and timing evidence.
  * Update the affected `remap_v2_module_docs` file if the timing fix changed
    staging, arbitration, backpressure, debug-preserve placement, ID lifetime,
    or any other module-local behavior/assumption.

### 10a. Publish Hardware-Ready POF CDF

After the multi-compile completes, publish a CDF only from a POF with acceptable
timing. The normal path is automatic: `tools/monitor_remap_multi_compile.py`
runs `tools/create_ok_pof_cdf.py` after all Slurm jobs leave the queue and
before it writes `result.json` and sends the final ping. In manifest mode, the
monitor passes only validated, fresh, exact-commit candidates to the publisher;
it does not rediscover candidates from mutable replica `out.txt` files. The
publisher rejects any target with `coreclkout_hip` setup WNS worse than
`-0.9 ns` and selects the passing POF with the best WNS.

If the detached monitor stops before `result.json` exists, resume the monitor
with `--manifest <run.json>` rather than bypassing classification. If the run
was intentionally monitored with `--no-publish-cdf`, recover publication from
the immutable result and concrete target artifacts. Use one `--manual-result`
JSON object per passing target, containing `repo`, `wns`, `pof`, `time_tag`,
`git_hash`, `git_subject`, `sta_summary`, and `out_log`. Run the identical
command with `--dry-run` first:

```bash
tools/create_ok_pof_cdf.py \
  --base /research/yans3/gitdoc/remap_multi_compile \
  --link-name remap_multi_compile_latest_ok.cdf \
  --manual-result '<validated-target-json>' \
  --dry-run
```

For the Tok pool, use
`--base /research/yans3/gitdoc/remap_multi_compile_tok` and
`--link-name remap_multi_compile_tok_latest_ok.cdf`. The publisher and monitor
derive these distinct names from the selected pool when the link option is
omitted.

Remove only `--dry-run` after checking the selected commit, WNS, POF, and
destination paths.

CDF publish rules:

* Do not delete or move existing POF/CDF files. The selected best-passing POF is
  copied into a new publish folder under the NAS bitstream directory.
* Name the publish folder with the selected target, POF time tag, and compile
  repo Git hash, for example
  `remap_spr5_20260626_044039_6e59fca...`.
* Generate the CDF inside that publish folder and make it point to the copied
  POF, not the original flat POF.
* Write `manifest.json` in the publish folder with the selected target, full Git
  hash, Git subject, WNS, source POF, copied POF, CDF path, symlink path, and all
  candidate WNS values.
* Append one line to
  `/fast-lab-share/yans3/bitstreams/remap_bitstream/remap_latest_ok_publish.log`
  with publish time, repo, WNS, Git hash, Git subject, source POF, copied POF,
  CDF, and latest symlink.
* The primary stable symlink must be exactly
  `/fast-lab-share/yans3/bitstreams/remap_bitstream/remap_multi_compile_latest_ok.cdf`.
  The Tok stable symlink must be exactly
  `/fast-lab-share/yans3/bitstreams/remap_bitstream/remap_multi_compile_tok_latest_ok.cdf`.
  The publisher may atomically retarget only the symlink belonging to the
  selected pool, and only when that path is already a symlink or does not exist.
  If it is a normal file or directory, stop. Do not retarget the legacy shared
  `remap_latest_ok.cdf` path.
* If all three targets have WNS worse than `-0.9 ns`, do not create a CDF or
  link. Treat the result as a timing failure and return to the timing debug
  loop.
* For legacy runs without `run.json`/`result.json`, recover only from concrete
  evidence: preserved STA summaries/timing logs, existing NAS POFs, and the
  exact Git hash/subject. Use `--manual-result` for each candidate so the same
  no-overwrite publish rules, manifest generation, append-only log, and symlink
  update are used. Do not present a legacy recovery as manifest-backed.

After successful CDF/link creation, the monitor includes the selected repo, WNS,
Git hash, publish folder, CDF path, and symlink path in the final
`compile-finish` ping. For manual recovery outside the monitor, send a
mid-priority checkpoint ping with the same fields.

Known timing-sensitive patterns:

* Current CXLIP valid/data feeding same-cycle ready/classification.
* Debug preserve fanout from wide live maps.
* Debug event predicates used as enables for wide payload registers.
* Lazy MSHR/dequeue fanout.
* MR/FL manager wide combinational scans or compaction.
* `remap_to_mc_mux` low-8 ID owner/write-data side-table updates.

### 11. Notify And Continue

Report progress in chat by default for interactive work. Use generic workflow
notifications for long unattended operations, errors, and handoffs. The helper
selects the configured transport; with this account setup it sends Pushover.
Notification delivery is best-effort by default: missing Pushover, SMTP, or
sendmail transport prints a warning and returns success so notification cannot
block the debug loop. Pass `--strict` only when notification delivery must fail
the command.

Required notification policy:

* `test-error`, `compile-error`, `timing-error`, and `tool-error`: send
  `--priority high`.
* `workflow-stop`, `compile-start`, `compile-finish`, `regression-start`,
  `regression-finish`, and normal checkpoints: send `--priority mid`.
* If an error causes the workflow to stop, send the high-priority error first,
  then send a mid-priority `workflow-stop` summary before ending the turn.
* Use `--pushover-priority` only when debugging Pushover itself. Normal
  workflow calls should use generic `--priority`.

Preferred mobile path: Pushover.

Provide these values out-of-band, never committed to the repo:

```bash
export PUSHOVER_APP_TOKEN=<pushover application API token>
export PUSHOVER_USER_KEY=<pushover user or group key>
export WORKFLOW_PING_TRANSPORT=pushover
```

Optional Pushover values:

```bash
export PUSHOVER_DEVICE=<device-name>      # optional, send only to one device
export PUSHOVER_SOUND=<sound-name>        # optional
export PUSHOVER_PRIORITY=0                # optional; use 1 for errors
export PUSHOVER_TTL=3600                  # optional, seconds
```

Generic event examples:

```bash
# high-priority failing test
python3 tools/send_workflow_ping.py \
  --event test-error \
  --priority high \
  --name RUN_TLB_OFF_LAZY_FREE_ZERO_PFN_REPRO \
  --status FAIL \
  --log remap_sim/logs/<topic>/<test>.make.log \
  --body "Simulation test failed."

# mid-priority planned or forced stop
python3 tools/send_workflow_ping.py \
  --event workflow-stop \
  --priority mid \
  --name "<target module or workflow>" \
  --status "<stop reason>" \
  --body-file summary.txt

# compile start/finish/error wrapper
tools/workflow_notify_run.sh --kind compile --name "<compile target>" -- \
  <compile command> <args...>
```

Other useful notification points:

* Start and finish of a tiered regression that is expected to run unattended
  for more than a few minutes. The runner already sends aggregate start and
  finish/error notifications.
* Timing miss after STA when `coreclkout_hip` setup WNS is worse than `-0.9 ns`:
  send `--event timing-error --priority high` with the report path and WNS/TNS.
* Tool/license/environment blocker that prevents simulation or compile from
  running: send `--event tool-error --priority high` with the failing command
  and exact log path.
* Commit/push handoff after a long fix when the user is waiting on the result:
  send `--event checkpoint --priority mid` with commit hash and pushed branch.
* Report-generation checkpoints, such as expanded timing paths or Signal Tap
  node lists ready for inspection: send `--event checkpoint --priority mid`.
* Explicitly skipped tests in a requested regression: send a mid-priority
  checkpoint if the skip changes the meaning of the result.

Dry-run the generated message before relying on a new machine setup:

```bash
python3 tools/send_workflow_ping.py --dry-run --body "workflow notification test"
python3 tools/send_workflow_ping.py --dry-run --pushover --body "workflow notification test"
```

Send a Pushover test:

```bash
python3 tools/send_workflow_ping.py \
  --pushover \
  --subject "remap workflow notification test" \
  --body "Pushover path is configured"
```

Send through configured SMTP:

```bash
export SMTP_HOST=<smtp-host>
export SMTP_PORT=587
export SMTP_USER=<smtp-user>
export SMTP_PASS=<smtp-password>
export SMTP_FROM=<sender-address>
python3 tools/send_workflow_ping.py \
  --subject "remap workflow update" \
  --body-file summary.txt
```

If `SMTP_HOST` is not set, the script falls back to a local sendmail binary
from `SENDMAIL`, `/usr/sbin/sendmail`, `/usr/lib/sendmail`, or `sendmail` in
`PATH`.

On planned stop or completion:

```bash
python3 tools/send_workflow_ping.py \
  --event workflow-stop \
  --priority mid \
  --subject "remap workflow stopped" \
  --body-file summary.txt
```

On simulation, compile, timing, or tool error:

```bash
python3 tools/send_workflow_ping.py \
  --event tool-error \
  --priority high \
  --subject "remap workflow error" \
  --body-file summary.txt
```

If running under Codex and Pushover network access is sandbox-blocked, request
approval to rerun the notification command outside the sandbox.

Include:

```text
Target module:
Generated tests:
Bugs found:
Fix summary:
Commit hashes:
Focused regression result:
Full regression result:
Quartus compile result:
WNS/TNS:
Skipped tests, if any:
Stopping reason or error:
Failing command:
Log path:
Next planned module/test:
```

After notification, continue with the next highest-value target module or test
unless the user redirects.

## Stop-And-Ask Conditions

Stop and ask the user if:

* The intended hardware behavior is ambiguous.
* The fix requires interface, CSR, or software contract changes.
* A generated test may encode the wrong contract.
* Timing cannot be fixed without an architectural tradeoff.
* The same test keeps failing after two concrete RTL fixes.
* Tool/license/environment failure blocks progress.
* A requested compile or push would touch files outside the current workspace
  or require credentials/permissions that are not available.
