# SPR5 Simulation and Compilation Setup

This runbook covers the current `/research` installation used by this checkout.
It contains no private credentials.

## Slurm Entry Point

From the repository root on SPR5:

```bash
tools/run_spr5.sh simulation sim-validate
tools/run_spr5.sh compile quartus-quick
tools/run_spr5.sh compile quartus-full MIN_WNS=0
```

These commands allocate partition `def`, node `janux-spr5.csl.illinois.edu`,
using four CPUs/16 GB for simulation or 20 CPUs/60 GB for compilation. The
simulation wrapper loads Quartus 26.1 and `tools/questa.sh` selects
`/research/software/quartus/26.1/questa_fe/bin/vsim`. The module's first
`vsim` is Starter Edition and cannot acquire its license on this host; use
the full FPGA Edition executable. No private license-file change is needed.
Compilation loads project-matched Quartus 25.3. Compile commands submit
`sbatch` and return the job/log/result paths immediately; the batch job sends
start and final status pings. Simulation remains foreground Slurm with pings
disabled. No on-board test, programming, or publication is performed.

## Repository Paths

```text
/research/yans3/gitdoc/r1bes_v243_m5_hppb_2chan_wppp_atc_dev
hardware_test_design/       # relative to the selected checkout
wppp_sim/
wppp_integration_sim/
```

The workflow source used for migration was
`/research/yans3/r1bes_v243_remap`; it is not a runtime dependency.

## Simulation Environment

```bash
tools/run_spr5.sh simulation sim-smoke
tools/run_spr5.sh simulation sim-integration-smoke
tools/run_spr5.sh simulation sim-integration-atc sim-atc-directed
```

The selected simulator is Questa FPGA Edition 2025.3. The standalone harness uses
behavioral models for the two WPPP FIFOs and ID/address RAM, so no generated
ModelSim setup script is required. It still compiles the production WPPP RTL.
The integration harness reuses those models and adds AXI-level fake CXL IP,
device-side fake MC, and host CPU sinks. Cache-mode tests use generated ATC
RAM/FIFO models and the production translation stage; they do not use a
behavioral replacement for the translation cache.

## Quartus Environment

```bash
make quartus-preflight
tools/run_spr5.sh compile quartus-quick
```

The project-matched installation is Quartus Prime 25.3. Do not use 26.1 to
regenerate project IP unless that migration is separately requested and
reviewed.

Generated synthesis collateral is local to each checkout. Check it without
writing files:

```bash
make quartus-ip-check
make quartus-ip-plan
```

On 2026-10-15, regenerating 26 descriptors with Quartus 25.3 restored all 29
project IP/QIP assignments, and Slurm quick elaboration passed. A fresh
checkout may still require regeneration. The plan prints one project-scoped
`qsys-generate` batch command. Do not blindly copy the
generated trees from `/research/yans3/r1bes_v243_remap`: its WPPP FIFO output
was generated for the older 32/128-entry settings, while this checkout's `.ip`
descriptors specify depth 256.

IP regeneration is intentionally not automatic. It may create gigabytes of
collateral and update partially checked-in generated metadata. Inspect
`git status --short` before and after, and run it only from
`hardware_test_design` with Quartus 25.3.

Quartus outputs live under `hardware_test_design/output_files` and other
ignored project directories. Workflow logs live under root `logs/`. The runner
will not reuse a nonempty run directory.

## Notification Setup

Compile jobs inherit the configured transport through Slurm and can load the
existing private `$HOME/.config/remap/workflow.env` used by the reference repo.
Credentials stay outside Git. Normal start/completion pings use mid priority;
compile and timing failures use high priority. Delivery failure does not change
the hardware result. Hand control back after submission; no polling agent is
needed.

Pushover uses private environment variables:

```bash
export PUSHOVER_APP_TOKEN='<private app token>'
export PUSHOVER_USER_KEY='<private user key>'
export WORKFLOW_PING_TRANSPORT=pushover
```

SMTP is also supported:

```bash
export WORKFLOW_PING_TRANSPORT=email
export SMTP_HOST='<smtp host>'
export SMTP_PORT=587
export SMTP_USER='<smtp user>'
export SMTP_PASS='<private password>'
export WORKFLOW_EMAIL_TO='yans3@illinois.edu'
```

Test formatting without sending:

```bash
PUSHOVER_APP_TOKEN=dummy PUSHOVER_USER_KEY=dummy \
  WORKFLOW_PING_TRANSPORT=pushover \
  python3 tools/send_workflow_ping.py \
    --event checkpoint --name "wppp local setup" --status READY \
    --body "dry-run only" --dry-run
```

Dry-run output redacts Pushover credentials. Delivery failures are warnings by
default so notification infrastructure cannot change a valid hardware result.
Use `--strict` only when testing the notification channel itself.

## Useful Checks

```bash
make help
make test-tools
git status --short
git diff --check
```

If a command reports that Questa or Quartus is absent, load the corresponding
module in that same shell. Avoid loading both versions at once.
