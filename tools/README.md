# Workflow Tools

These standard-library Python and shell tools implement deterministic
classification, input identity, Slurm handoff, and best-effort notifications.
Use the [SPR5 runbook](../README_LOCAL_MACHINE.md) for the ordered operating
procedure and [WORKFLOW.md](../WORKFLOW.md) for acceptance criteria.

## SPR5 Entry Points

```bash
tools/run_spr5.sh simulation sim-validate
tools/run_spr5.sh simulation sim-atc-directed
tools/run_spr5.sh compile quartus-quick
tools/run_spr5.sh compile quartus-full MIN_WNS=-0.799
tools/run_spr5.sh compile-status
```

Simulation uses `srun` on `janux-spr5.csl.illinois.edu`, partition `def`, with
four CPUs/16 GB (overrides: `WPPP_SIM_CPUS`, `WPPP_SIM_MEMORY`), Quartus 26.1,
and notifications disabled. Existing Slurm allocations must have SPR5 and
sufficient resources. `questa.sh` selects the licensed `questa_fe/bin/vsim`
beside the loaded installation; the module's default `questa_fse` cannot check
out its license here. `QUESTA=...` remains a Make override.

Compilation submits `sbatch` with 20 CPUs/60 GB and Quartus 25.3, then prints
the job and artifact paths and returns immediately. Arguments are individual
make arguments, without shell evaluation. The default full-compile gate is
`coreclkout_hip` setup WNS >= 0 ns. The explicit −0.799 ns threshold above
implements the current project handoff target of better than −0.800 ns.
[Parallel P0 validation and SPR5 seed handoff](../WORKFLOW_LOCAL_SPR5.md) Read-only preflight runs directly with
`make quartus-preflight` after loading Quartus 25.3; it is not a standalone
batch-compile target.

`spr5_compile_job.sh` owns aggregate start and terminal notifications. The
inner Quartus runner's notifications are disabled to avoid duplicates. The
batch classifier uses fresh gated results and actual WNS; stale/missing
results and setup failures are errors. A failed notification cannot change
the compile result. There is no polling agent or automatic board operation.

## Validation Receipt and Source Identity

`make sim-validate` executes all maintained gates through the validation
runner: tool tests, standalone full, known-defect classification, integration
full/stress, production ATC integration, and directed ATC tests. The Slurm
entry point above loads the correct simulator first. Only a complete passing
run with unchanged input hashes emits a successful receipt.

Each validation run records:

```text
logs/validation/<UTC>_<pid>/
    validation.json
    sources.before.json
    sources.after.json
logs/validation/latest.json
```

`latest.json` is the latest successful receipt, including its immutable run
path; partial or failed runs cannot refresh it. Compile submission uses that
receipt by default. Select another explicitly with
`WPPP_VALIDATION_RECEIPT=/absolute/path/to/validation.json`. A missing, failed,
or source-mismatched receipt blocks submission. Do not hand-edit a receipt or
copy one to imply a different checkout was validated.

Compile submission archives the receipt (`validation.json`), manifest
(`sources.submitted.json`), and source bytes (`sources.tar.gz`) in its unique
run directory. Batch start/end checks write `sources.started.json`,
`sources.finished.json`, and `source_audit.json`, rejecting changed inputs. A reservation at `.workflow/compile-reservation.json` prevents
another queued/running compile from sharing the worktree. The shared OS lock
also protects direct Quartus execution and IP generation. These mechanisms
are safeguards; the operating rule remains to keep the submitted worktree
unchanged and use another worktree for edits.

`tools/run_spr5.sh compile-status` is a bounded read-only lookup using `squeue`
and then `scontrol`, plus recorded artifacts. It does not use `sacct`, which
is unavailable with this installation's disabled accounting.
`tools/run_spr5.sh compile-release` releases a completed/stale reservation only
after verified terminal/not-found scheduler state and absence of a live lock.
Unknown scheduler state fails closed. Release does not cancel a job; see the
runbook before recovery.

## Compile Artifacts and Report Archives

Each submission creates a unique `logs/spr5_compile_<UTC>_<pid>/` containing
`manifest.json`, `submission.json`, `slurm-<job_id>.out`,
`slurm-<job_id>.err`, and eventual `job_result.json`, plus the source evidence.
Detailed Quartus runs live in `full/` or `quick/` unless explicitly overridden.
The terminal batch result is written atomically. A hard scheduler kill can
prevent that finalizer; missing terminal JSON is incomplete evidence, not PASS.

`run_quartus.py` writes `plan.json`, `quartus.log`, `result.json`, and
`report_archive.json`. It archives all revision-matching `.rpt` and `.summary`
files before final classification:

```text
full/ or quick/
    reports/fresh/       # produced or changed by this invocation
    reports/stale/       # unchanged preexisting reports, excluded from PASS evidence
    report_archive.json  # source/archive paths, SHA256, size, freshness, evidence role
    result.json          # classified result; reports point to archived fresh files
```

`report_sources` retains original shared-output paths for provenance.
`reports` points at archived evidence; later builds cannot overwrite it.
Stale flow/STA files cannot supply a passing status or WNS. Archive errors
fail compilation. Databases and bitstreams are not copied into the report
archive.

The low-level runner is also usable **inside an appropriately sized SPR5
Slurm allocation**:

```bash
module purge
module load quartus/25.3
python3 tools/run_quartus.py \
  --mode quick-elab --project-dir hardware_test_design \
  --log-dir logs/quick_example --notify 0
python3 tools/run_quartus.py \
  --mode full --project-dir hardware_test_design \
  --min-wns 0 --log-dir logs/full_example --notify 0
```

These direct runs do not replace the simulation receipt and batch handoff
procedure. `--dry-run` resolves and prints the plan without creating a run
directory. Live runs reject a nonempty directory. Quick mode requires a fresh
quick-elaboration report. Full mode requires fresh flow and STA summaries and
the selected clock gate. Classified statuses are `pass`, `compile_fail`, and
`timing_fail`; preflight/tool errors may exit before a hardware result exists.

## IP Preparation

```bash
make quartus-ip-check
make quartus-ip-plan
python3 tools/prepare_ip.py --plan
```

`check_quartus_ip.py` resolves QSF IP/QSYS/QIP assignments and checks generated
files joined through `$::quartus(qip_path)`. Check mode returns nonzero for
incomplete collateral. The older plan target prints a scoped generation
command. `prepare_ip.py` provides the guarded plan/generate workflow; no
argument or `--plan` is read-only and does not need a loaded Quartus tool.

`prepare_ip.py --generate` requires a Slurm allocation on SPR5 with at least
four CPUs/16 GB and project-matched Quartus 25.3. It executes only the planned
project descriptors and checks the resulting inventory. The runbook contains
the complete `srun` invocation. Evidence is retained under
`logs/ip_prepare_<UTC>_<pid>/` as `plan.json`, `before.json`, `generation.log`,
`after.json`, and `result.json`. A generation run does not launch compilation.
Do not regenerate while a queued/running compile owns the checkout.

Both project build targets depend on the IP readiness check, so incomplete
collateral fails before expensive Quartus work. Regeneration can change inputs
and invalidate a previous simulation receipt; generate before validation.

## Simulation Regression Runner

`wppp_sim/tools/run_regression.py` is shared by the standalone and integration
Makefiles. It compiles once, schedules tests longest-first across `JOBS`,
requires exact completion markers, recognizes WPPP/integration/Questa errors,
reruns failures once with verbose artifacts, and writes plans/results/summaries.
Each suite owns its test catalog and logs. Suite compilation is serial and
simulation Tcl preoptimizes tops before parallel cases, avoiding concurrent
writes to optimized snapshots.

The [standalone](../wppp_sim/README.md) and
[integration](../wppp_integration_sim/README.md) guides document models and
coverage. Expected XFAILs remain separate from functional PASS counts.

## Notifications

`send_workflow_ping.py` supports Pushover, SMTP, and local sendmail. Transport
`auto` prefers configured Pushover credentials, then email;
`WORKFLOW_PING_TRANSPORT=all` requests both. Credentials come from the private
environment and are never stored in the repository. See the runbook for the
batch fallback environment file and supported variables.

```bash
python3 tools/send_workflow_ping.py \
  --event checkpoint --name 'manual checkpoint' --status READY \
  --body 'format check only' --dry-run
```

Delivery is best-effort unless `--strict` is supplied for a deliberate transport
test. Dry-run output redacts Pushover credentials. Typical events are
`regression-start`, `regression-finish`, `test-error`, `compile-start`,
`compile-finish`, `compile-error`, and `timing-error`.

`workflow_notify_run.sh --kind command --name 'description' -- command args`
wraps an arbitrary command with aggregate notifications while preserving its
exit status. `WORKFLOW_NOTIFY=0` disables them. Do not add another notification
wrapper around a batch compile already owned by `spr5_compile_job.sh`.

## Tool Tests

```bash
make test-tools
```

The tests cover fresh-report/timing classification and archives, source
identity and reservations, Slurm handoff behavior, IP preparation, notification
redaction/status preservation, simulator classification, and nonmutating plans.
These checks are part of `sim-validate`; they do not launch a hardware compile.
