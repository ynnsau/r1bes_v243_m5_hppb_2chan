# Agilex CXL Type-2 WPPP Hardware

This repository contains the Altera Agilex CXL Type-2 design historically named
`r1bes_v243_m5_hppb_2chan`. The current documentation and verification focus is
the write-push prefetch path (WPPP) under
`hardware_test_design/common/prefetch`.

This file is the stable project overview. Current issue state, detailed handoff
notes, run evidence, and operating procedure have separate owners; start with
the [documentation map](docs/README.md) before adding debug notes.

## WPPP at a Glance

```text
host write to configured hint page
        |
        v
afu_top / wppp_hint_snoop: unpack eight VA/count slots or sixteen feature IDs
        |
        v
wppp_translation_stage: 4 KiB split -> banked cache -> delayed fill -> PA guard
        |
        +-------------- retained slot selector -------------+
        v                                             v
WPPP engine 0                                  WPPP engine 1
        |                                             |
        | device-biased 64-byte AXI reads             |
        v                                             v
ID-to-address LUT -> response pipeline -> NCP writeback to the same address
        |                                             |
        +---------- AXI arbitration with HPPB --------+
                              |
                              v
                       CXL/HDM channels 0 and 1
```

On this branch [CSR 105 selects the command format](docs/WPPP_ATC_CSR.md#merci-feature-ids).
The reset default is eight VA/count hints. MERCI can send two queries per
64-byte packet with up to eight 32-bit feature IDs per query. CSRs 106–107
describe one embedding table. CSR 66 retains the global VA-to-PA offset.

The active implementation adds a 2 GiB, four-bank, eight-way
translation cache in front of two `wppprefetch_rw_pipeline_v2` instances. A
cold page miss is dropped, serviced for 440 cycles, and inserted; a later hint
can hit and reach a ready WPPP engine at N+8 or N+9. The
[configuration](hardware_test_design/common/prefetch/wppp_atc_config.sv)
controls the extra bank register. Both builds use 480 shared read credits per
port and [CSR 95 diagnostics](docs/WPPP_ATC_CSR.md#csr-95-diagnostics)
with SignalTap disabled. See the [paired SPR5 build procedure](WORKFLOW_LOCAL_SPR5.md#two-gib-spr5-comparison).
Each engine
issues cacheline reads with 10-bit rotating request IDs, restores the original address when responses return out of order,
and sends payloads back as NCP requests. Each engine throttles read responses before its 256-entry NCP FIFO fills.
The [SPR4 stall capture guide](docs/wppp_v3_stall_signaltap.md) describes the debug build and triggers.
HPPB no longer participates in
WPPP lookup or admission.
See the [WPPP module contract](hardware_test_design/common/prefetch/README.md)
and [engineering handoff](PROJECT.md) for exact behavior and known limitations.

At the host-facing project boundary, AW and W for each host-originated write
share a handshake cycle. The snooper samples the hint page only when both
channels transfer. Held VALID cycles cannot create additional packets.
Independently timed host AW/W handshakes are not supported by the current
integration. The WPPP-generated NCP path handles AW and W independently.

## Quick Start

The board-tested 480-credit variant is on `codex/wppp-v2-read-credits`.
Use P0 for parallel simulation and SPR5 for full Quartus fits. The project
handoff covers the content-matched simulation receipt, placement seeds and
SPR4 validation. [Testing and compilation](WORKFLOW_LOCAL_SPR5.md) ·
[Fresh checkout and IP setup](README_LOCAL_MACHINE.md)

On SPR5 the simulation fallback runs under Slurm with the licensed FPGA Edition
simulator supplied by Quartus 26.1:

```bash
tools/run_spr5.sh simulation sim-smoke
tools/run_spr5.sh simulation sim-integration-atc sim-atc-directed
tools/run_spr5.sh simulation sim-validate
```

The `wppp_sim` targets isolate the production pipeline and retain the known-bug
reproducers. The separate integration targets add the real hint snoop, both
WPPP engines, final HPPB arbiters, an AXI-level fake CXL IP, a device-side fake
MC, and host-side CPU sinks. Their wrapper explicitly selects the historical
direct-PA compatibility mode, so these cases preserve established AXI coverage
but do not verify the new cache. The ATC targets select the production path
and generated RAM/FIFO models. They do not model the CXL wire protocol. See
the [integration simulation guide](wppp_integration_sim/README.md).

Quartus project validation remains on the project-matched 25.3 release:

```bash
module purge
module load quartus/25.3
make quartus-preflight
# Requires a matching successful sim-validate receipt:
tools/run_spr5.sh compile quartus-quick
# Long run, when full implementation and timing evidence are required:
tools/run_spr5.sh compile quartus-full MIN_WNS=-0.799
```

Generated IP is local build collateral. On a fresh checkout, use
`make quartus-ip-check` and `python3 tools/prepare_ip.py --plan` to inventory
and plan project-matched recovery; the runbook gives the Slurm generation step. The current project has 31 IP/QIP assignments. The SPR5
workflow uses four CPUs/16 GB for simulations and 20 CPUs/60 GB for compilation,
in the `def` partition. Compilation submits `sbatch` and hands control back
immediately; the job sends start and completion/error status pings. Validated
source identity and a worktree reservation guard each submission, and reports
are archived per run. Use `tools/run_spr5.sh compile-status` for a one-shot
status check. It does not program or publish a bitstream.

The ATC remains a fixed-offset emulator for one address space, without PASID,
ATS, or downstream drain. Keep mappings and read-only data stable while work
is outstanding. See the [software contract](docs/WPPP_ATC_CSR.md).

The Slurm simulation wrapper is silent. Compile batch jobs send best-effort
start/completion/error pings by default. No credential is stored in the
repository; notification failures do not change the build result.

## Documentation

- [Documentation ownership map](docs/README.md)
- [Engineering handoff](PROJECT.md)
- [Required workflow and acceptance gates](WORKFLOW.md)
- [Per-change simulation, push and SPR5 compile handoff](WORKFLOW_LOCAL_SPR5.md)
- [Local machine setup](README_LOCAL_MACHINE.md)
- [Known issue index](BUG.md)
- [Reverse-chronological change log](CHANGE.md)
- [Standalone WPPP simulation](wppp_sim/README.md)
- [AXI-level WPPP integration simulation](wppp_integration_sim/README.md)
- [Workflow tool reference](tools/README.md)
