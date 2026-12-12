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

Use the same complete gate for both hosts. P0 runs it under the simulation
resource lock with up to 32 parallel case workers. The SPR5 Slurm entry point
is shown below. [P0 launcher and receipt transfer](WORKFLOW_LOCAL_SPR5.md#validate-the-exact-inputs)

```bash
SRUN_ACCOUNT=def tools/run_spr5.sh simulation sim-validate
```

It includes workflow-tool tests, standalone full tests and the range-head forward-progress regression, legacy integration full/stress, active WPPP/HPPB contention
controls and repaired-case regressions, production ATC integration, the
[fitted FIFO matrix](verification/shared480/README.md) and directed ATC tests.
The 2 GiB variants require 112 passing RTL cases across nine suites in
addition to the tool tests. This includes 47 cases with fitted response FIFO
models. These require paired case markers and exactly one `EDGE_PASS` per case.
The input hashes cover the verification sources, readiness traces and model
manifest. The runner checks both external FIFO models against that manifest. Suites execute sequentially to protect shared simulator
libraries. `sim-smoke`, focused cases, or a partial list of passing suites are
useful development feedback but do not replace `sim-validate` for a changed
build input.

The WPPP standalone and integration runners require all of the following.

- zero child exit status;
- the exact `WPPP_TEST_PASS: <test>` completion marker;
- no WPPP/integration check or failure marker, Questa `** Error`/`** Fatal`,
  or nonzero `Errors:` marker.

Those runners give a failing case one separately named verbose rerun. A rerun-only success
is `FLAKY` and still fails acceptance; preserve the first failure. Passing
transcripts may be gzip-compressed.

The historical `sim-repro` entry point now requires a functional PASS for
range rejection and forward progress. The production ATC integration gate
also checks lossless recovery after its write ports stall.

The complete gate records source identity and a validation receipt. Input
changes invalidate reuse of that receipt; an old transcript or summary cannot
establish that a new revision passed. Generated IP used by compilation must be
prepared before validation.

## Compilation Acceptance Gate

Use the Slurm handoff wrapper after simulation:

```bash
tools/run_spr5.sh compile quartus-quick
tools/run_spr5.sh compile quartus-full MIN_WNS=-0.799
```

Do not submit both simultaneously in one worktree. Submission returns the job
and artifact paths immediately. The batch job owns start and terminal status
pings. Keep the worktree unchanged while queued/running, hand control back,
and inspect status only when requested; do not leave a polling agent running.

Quick elaboration requires a zero process status, no Quartus error marker,
and a fresh `cxltyp2_ed.syn.quick_elab.rpt`. It proves elaboration, not fitting,
timing, assembly, or board readiness.

Full implementation requires successful fresh assembly and STA, unchanged
validated inputs and a parseable `coreclkout_hip` setup WNS. The wrapper
compares WNS against an inclusive minimum. The project uses `MIN_WNS=-0.799`
for the requested target of better than −0.800 ns at three-decimal precision.
The default 0 ns gate tests core setup closure. Review the remaining setup and
hold summaries for whole-design closure. A run below its selected threshold
records `timing_fail` in the full result. A source mismatch also fails the
outer job. Record an explicitly approved board-release cutoff separately.
[Seeded fit and publication procedure](WORKFLOW_LOCAL_SPR5.md#read-the-result-and-release-a-selected-fit)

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
