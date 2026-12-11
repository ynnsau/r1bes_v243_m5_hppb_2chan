# Standalone WPPP Simulation

This suite isolates `wppprefetch_rw_pipeline_v2` and covers engine handshakes, returned data, and queue progress. Hint snooping, fake CXL/MC
routing, and CPU-side sink checks live in the separate
[AXI integration suite](../wppp_integration_sim/README.md). That suite runs an
explicit legacy direct-PA compatibility mode for historical cases and separate
production ATC integration/directed tests using generated RAM/FIFO models.
The standalone suite itself does not instantiate the translation cache.

This harness verifies the production `wppprefetch_rw_pipeline_v2` hierarchy in
isolation. It is optimized for fast protocol/ownership feedback; full-project
integration remains the responsibility of Quartus quick elaboration and full
compile.

## Requirements

Use the [SPR5 runbook](../README_LOCAL_MACHINE.md) to prepare generated IP and
run simulation under Slurm. The wrapper loads Quartus 26.1 and
`tools/questa.sh` selects the licensed Questa FPGA Edition 2025.3 executable at
`/research/software/quartus/26.1/questa_fe/bin/vsim`. The module's default
Starter Edition (`questa_fse`) fails license checkout on SPR5.

## Commands

From the repository root:

```bash
tools/run_spr5.sh simulation sim-smoke
tools/run_spr5.sh simulation sim-focused
tools/run_spr5.sh simulation sim-full
tools/run_spr5.sh simulation sim-repro
# Complete acceptance gate across both suites and workflow tools:
tools/run_spr5.sh simulation sim-validate
```

Inside an existing SPR5 Slurm allocation with the simulation module loaded,
run one case directly:

```bash
make -C wppp_sim compile
make -C wppp_sim sim-fast SIM_PLUSARGS=+RUN_SINGLE_HINT WORKFLOW_NOTIFY=0
```

Use `make -C wppp_sim list-sim-tiers` for the tier summary. The Slurm simulation
wrapper disables notifications. Direct make invocations support aggregate
pings; keep `WORKFLOW_NOTIFY=0` for local iteration.

## Expected-Pass Catalog

| Test | Tier | Purpose |
| --- | --- | --- |
| `RUN_SINGLE_HINT` | Smoke | Four-line hint, matching reads and NCP writes, payload/address scoreboard. |
| `RUN_OUT_OF_ORDER` | Smoke | Back-to-back reads returned in reverse order; verifies ID-to-address ownership. |
| `RUN_BACKPRESSURE` | Focused | Independent AR, AW, and W stalls; checks stable valid/payload and eventual progress. |
| `RUN_AR_LAST_STALL` | Focused | Holds a one-line/final AR while READY is low, disables new prefetch work, and requires the accepted request to remain stable. |
| `RUN_HINT_QUEUE` | Focused | Multiple queued hints expand in FIFO order without address/data loss. |
| `RUN_LUT_FLUSH` | Focused | Flush invalidates outstanding ownership and prevents stale response writeback. |
| `RUN_ID_WRAP` | Full | 1030 one-line requests cross the 10-bit ID wrap and verify safe reuse. |
| `RUN_READ_ERRORS` | Full | Exercises all four RRESP codes, checks the two successful pushes, both aborted lines and ID release. |
| `RUN_NCP_RESET` | Full | Resets between AW and W in both orders with multiple queued lines. Only fresh writes may complete. |
| `RUN_RESPONSE_PROBE` | Full | Holds all 1,024 read IDs, interrupts the busy-ID wait, checks the 128-clock trigger and exercises mapped and unmapped clears. |
| `RUN_ID_LOOKAHEAD` | Full | Checks one read per ready clock, release of ID 0 on the wrap edge, stalled issue, independent bank clears and flush coincident with AR. |
| `RUN_RANGE_HEAD_BLOCK_REPRO` | sim-repro | Drops an invalid fragment or suffix, preserves an already offered AR across a window change, then issues the next valid hint. |

## Behavioral IP Boundary

`rtl/behavioral_ip.sv` supplies simulation models for:

- `fifo_73b_256d_sclr`: 73-bit, depth-256, synchronous show-ahead hint FIFO;
- `fifo_588b_256d_sclr`: 588-bit, depth-256, synchronous show-ahead NCP FIFO;
- `w4096_d64`: dual-port storage with the read latency required by the active
  LUT/response pipeline.

Both FIFO models clear synchronously on engine reset and expose an eight-bit
occupancy count. The integration suite exercises the generated Intel FIFO HDL,
including reset with pending work and the first cacheline after reset.

The standalone top also does not instantiate AFU hint snooping, the WPPP
translation cache/MSHR stage, the two-engine round-robin, the HPPB AXI
arbiters, CDC, CSR, or the CXL IP. It drives the v2 pipeline contract directly.

## Result Classification and Artifacts

Each expected-pass test requires a zero child status, its exact
`WPPP_TEST_PASS` marker, and no simulator/error marker. Passing make and vsim
logs are gzip-compressed by default. Failures retain plain logs and receive one
verbose rerun; a rerun-only success is `FLAKY` and fails the profile.

A run directory contains:

```text
plan.json
<test>.make.log[.gz]
<test>.vsim.log[.gz]
<test>.status
<test>.result.json
summary.json
```

Run directories are ignored and must be unique and initially empty. A
nonempty directory is rejected so previous artifacts cannot count as new evidence. The default names
include a UTC timestamp. Duration history is kept under
`wppp_sim/logs/.duration_history.json` to start longer tests first.

## Maintained Status

The 2026-10-15 validation using licensed Questa FPGA Edition 2025.3 passed all
seven standalone functional cases and classified the maintained range-head
reproducer as one XFAIL. The integration suites separately contributed 22
functional passes, including 12 directed ATC cases and the production cold/hit
path. The [change log](../CHANGE.md) records the historical evidence paths.

These counts describe that run, not proof for subsequent changes. A new build
requires the complete `sim-validate` gate and its matching validation receipt.
The known 7-bit NCP AWUSER to 6-bit AXI field truncation remains documented as
`WPPP-AWUSER-WIDTH-003` in [BUG.md](../BUG.md).
