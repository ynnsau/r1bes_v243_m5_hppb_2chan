# WPPP Development Workflow

This document owns acceptance criteria and evidence rules. Follow the ordered
[SPR5 setup and operations runbook](README_LOCAL_MACHINE.md) for checkout, IP
restoration, Slurm commands, notifications, and recovery. Specific run outcomes
belong in `CHANGE.md` and the machine-readable run artifacts.

## Development Loop

1. Inspect `git status --short` and preserve unrelated changes. Use a separate
   worktree if another operation has reserved this checkout.
2. Identify the active hierarchy before editing. Production uses
   `wppprefetch_rw_pipeline_v2`; similarly named older modules are not active.
3. Reproduce a suspected RTL defect with a bounded test where practical. Keep
   expected-pass cases separate from known-defect reproducers.
4. Trace the earliest mismatch through hint ownership, AR handshake, LUT ID,
   R response, NCP FIFO, AW handshake, and W handshake. Distinguish production
   RTL from a behavioral-IP timing mismatch before changing the design.
5. Run focused cases while iterating, then the complete acceptance gate below.
6. Update stable contracts, affected test catalogs, issue state, and change
   history. Submit compilation only for the inputs covered by the gate.

Single-case `sim-fast` targets assume a previously compiled work library.
Recompile after RTL, packages, file lists, generated IP, or behavioral models
change. Each full suite compiles its own snapshot; do not compile into a library
being used by another run.

## Required Simulation Acceptance Gate

There is one complete simulation gate:

```bash
tools/run_spr5.sh simulation sim-validate
```

It includes workflow-tool tests, standalone full tests and maintained XFAIL
classification, legacy integration full/stress, active WPPP/HPPB contention
controls and repaired-case regressions, production ATC integration,
and directed ATC tests. Suites execute sequentially to protect shared simulator
libraries. `sim-smoke`, focused cases, or a partial list of passing suites are
useful development feedback but do not replace `sim-validate` for a changed
build input.

Expected-pass tests require all of:

- zero child exit status;
- the exact `WPPP_TEST_PASS: <test>` completion marker;
- no WPPP/integration check or failure marker, Questa `** Error`/`** Fatal`,
  or nonzero `Errors:` marker.

A failing case gets one separately named verbose rerun. A rerun-only success
is `FLAKY` and still fails acceptance; preserve the first failure. Passing
transcripts may be gzip-compressed.

A known-defect case requires its exact `WPPP_REPRODUCED:` marker to classify
`XFAIL`. It never contributes to functional PASS counts. `XPASS` requires
investigation and deliberate test promotion; a missing expected marker is
`FAIL`. The separately documented NCP-overflow characterization is not a
passing functional test and is not folded into the acceptance count.

The complete gate records source identity and a validation receipt. Input
changes invalidate reuse of that receipt; an old transcript or summary cannot
establish that a new revision passed. Generated IP used by compilation must be
prepared before validation.

## Compilation Acceptance Gate

Use the Slurm handoff wrapper after simulation:

```bash
tools/run_spr5.sh compile quartus-quick
tools/run_spr5.sh compile quartus-full MIN_WNS=0
```

Do not submit both simultaneously in one worktree. Submission returns the job
and artifact paths immediately. The batch job owns start and terminal status
pings. Keep the worktree unchanged while queued/running, hand control back,
and inspect status only when requested; do not leave a polling agent running.

Quick elaboration requires a zero process status, no Quartus error marker,
and a fresh `cxltyp2_ed.syn.quick_elab.rpt`. It proves elaboration, not fitting,
timing, assembly, or board readiness.

Full compilation requires a successful fresh flow, fresh STA evidence, no
Quartus error marker, unchanged validated inputs, and parseable
`coreclkout_hip` setup WNS >= 0 ns. Both the command wrapper and project defaults
use this zero-slack threshold. A lower value is a deliberate change to the
acceptance target and must be identified in the handoff; it cannot establish
400 MHz closure. A clean Quartus exit below the selected threshold is
`timing_fail`, not PASS. Review other setup/hold summaries before claiming
whole-design timing closure.

Terminal results must refer to the current invocation and its archived
reports. The shared `hardware_test_design/output_files` directory is not a
permanent evidence source. Source identity, reservation, and archived report
checks protect the handoff against stale reports, changed inputs, and two
jobs sharing one Quartus database.

A submission error, license/setup error, timeout, cancellation, missing final
JSON, or unavailable scheduler state is not a passing compile. Synthesis
success alone does not imply fitting or timing success.

## Rerun Rules

| Change or failure | Required action |
| --- | --- |
| RTL, constraints, QSF/QIP/IP, generated logic, testbench, simulator model, file list, or validation/build tooling changes | Complete `sim-validate` on the final inputs, then submit the required compile. |
| Focused test failure | Preserve the first failure, fix its cause, verify the case, then run `sim-validate`. |
| Documentation-only edit | Check documentation links and `git diff --check`; rerun simulation only if an executable contract or tracked input used by the receipt changed. |
| Compile infrastructure failure with byte-identical validated inputs | Preserve the failed run, repair setup or archive the interrupted database, and retry into a new run directory. Reuse the receipt only if its source check passes. |
| Generated IP regeneration changes files covered by source identity | Rerun the complete gate before compile submission. |
| Notification failure after a classified hardware result | Repair notification configuration; retain the hardware result and do not rerun the design solely to resend a ping. |

Run only meaningful additional checks. Once the required gate passes, do not
repeat it without changed inputs, a new failure, or a specific unresolved
concern.

## Evidence and Documentation

Record exact commands, tool versions, source commit/digest, validation receipt,
per-suite summaries, separate PASS/XFAIL counts, job ID, compile threshold,
terminal results, and archived report hashes. Keep generated logs in ignored
run directories; retain their paths in the handoff. The runbook provides a
compact handoff template and recovery instructions.

Update the relevant owners:

- [module contract](hardware_test_design/common/prefetch/README.md) and
  [CSR/software contract](docs/WPPP_ATC_CSR.md) for behavior and assumptions;
- [standalone](wppp_sim/README.md) and
  [integration](wppp_integration_sim/README.md) test catalogs for coverage;
- [BUG.md](BUG.md) for issue state and [CHANGE.md](CHANGE.md) for outcomes;
- [PROJECT.md](PROJECT.md) for implementation handoff and paper gaps;
- this workflow only for acceptance policy, and the
  [runbook](README_LOCAL_MACHINE.md) for operational procedure.

Before handoff, run `git diff --check` and inspect `git status --short`. Keep
needed source, scripts, tests, and documentation in Git; generated IP children,
logs, credentials, and the local paper are not substitutes for tracked build
inputs. Record local commits without implying a remote push or publication.

Notifications are best-effort reporting and cannot change the hardware result.
Do not claim delivery unless it was confirmed. Simulation/compilation is the
scope of this workflow; board tests, programming, and bitstream publication
are separate work.
