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
afu_top / wppp_hint_snoop: unpack eight {VA[47:0], 16-bit count} slots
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

The active implementation adds a 2 GiB-coverage, four-bank/eight-way
translation cache in front of two `wppprefetch_rw_pipeline_v2` instances. A
cold page miss is dropped, serviced for 440 cycles, and inserted; a later hint
can hit and reach WPPP. Each engine issues cacheline reads with 10-bit rotating
request IDs, restores the original address when responses return out of order,
and sends payloads back as NCP requests. Delivery is best-effort: a full NCP
response FIFO can drop prefetches (see `WPPP-NCP-OVERFLOW-012` in `BUG.md`).
HPPB no longer participates in
WPPP lookup or admission.
See the [WPPP module contract](hardware_test_design/common/prefetch/README.md)
and [engineering handoff](PROJECT.md) for exact behavior and known limitations.

At the host-facing project boundary, AW and W for each host-originated write
are assumed to be presented and accepted synchronously. The hint snoop relies
on this contract: it qualifies on AWVALID and samples WDATA in that same cycle.
Independently timed host AW/W handshakes are not supported by the current
integration. (The WPPP-generated NCP path has its own AW-then-W behavior.)

## Quick Start

On SPR5, run simulation in Slurm with the full FPGA Edition simulator supplied
by Quartus 26.1. The wrapper selects it ahead of the module's Starter Edition:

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
make quartus-preflight
tools/run_spr5.sh compile quartus-quick
# Long run, when full implementation and timing evidence are required:
tools/run_spr5.sh compile quartus-full MIN_WNS=0
```

Generated IP is local build collateral. On a fresh checkout, use
`make quartus-ip-check` and `make quartus-ip-plan` to inventory and plan
project-matched recovery. The current project has 29 IP assignments. The SPR5
workflow uses four CPUs/16 GB for simulations and 20 CPUs/60 GB for compilation,
in the `def` partition. Compilation submits `sbatch` and hands control back
immediately; the job sends start and completion/error status pings. It does not
program or publish a bitstream.

The ATC remains a fixed-offset emulator for one address space, without PASID,
ATS, or downstream drain. Keep mappings and read-only data stable while work
is outstanding. See the [software contract](docs/WPPP_ATC_CSR.md).

Regression and compile targets send best-effort start/completion/error pings by
default. Use `WORKFLOW_NOTIFY=0` for a deliberately silent local run. No
credential is stored in the repository.

## Documentation

- [Documentation ownership map](docs/README.md)
- [Engineering handoff](PROJECT.md)
- [Required workflow and acceptance gates](WORKFLOW.md)
- [Local machine setup](README_LOCAL_MACHINE.md)
- [Known issue index](BUG.md)
- [Reverse-chronological change log](CHANGE.md)
- [Standalone WPPP simulation](wppp_sim/README.md)
- [AXI-level WPPP integration simulation](wppp_integration_sim/README.md)
- [Workflow tool reference](tools/README.md)
