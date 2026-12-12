# WPPP Engineering Handoff

Updated December 12, 2026.

This is the dense implementation reference for the current WPPP hardware. It
is not the issue ledger or proof that a particular run passed. See
[`docs/README.md`](docs/README.md) for document ownership.

## Very Short Summary

The production top instantiates two `wppprefetch_rw_pipeline_v2` engines, one
per HDM channel. Each 64-byte hint-page write supplies eight VA/count slots
or sixteen feature IDs. The AFU advances the engine selector for every
physical slot. Each valid slot yields a 48-bit VA and a count of 64-byte
cachelines. A translation stage splits it by 4 KiB page, looks up a banked
cache, and passes only translated PA fragments inside the configured PA range.
An engine reads each accepted line using a device-biased AXI request, maps its
rotating 10-bit request ID back to the original address, and issues an NCP
write of the returned data to that same PA.

The operation is a read/writeback used to pull the addressed line toward the
host. It is not a general stream prefetcher and does not place response data in
a software-visible buffer.

## Active Production Path

| Stage | Active source | Contract |
| --- | --- | --- |
| Hint snoop | `common/prefetch/wppp_hint_snoop.sv`, instantiated by `common/afu/afu_top.sv` | On a channel-0 write-address match within the configured 4 KiB hint page, captures one 512-bit line, decodes eight or sixteen slots, and counts an overlapping line write as a drop. |
| Translation front end | `common/prefetch/wppp_translation_stage.sv` | Queues valid hints, splits at 4 KiB, coalesces misses for 440-cycle service, checks translated PA fragments, and holds a hit until the selected engine FIFO is ready. |
| Translation cache | `common/prefetch/wppp_translation_cache*.sv` | Four banks x 16K sets x eight ways, per-set RR, generated RAM, and a 16K-cycle POR/CSR row sweep. HPPB is disconnected. |
| Top integration | `ed_top_wrapper_typ2.sv` | Synchronizes the table configuration, enables WPPP with `csr_prefetch_interval[31]` and arbitrates the two engines with HPPB at the final AXI layer. |
| Read issue | `common/prefetch/wppp_hb_req.sv` | Queues packed hints, transfers each FIFO head into an active context, expands it into 64-byte reads, and allocates a rotating 10-bit request ID when AR handshakes. |
| Address ownership | `common/prefetch/wppp_lut.sv` | Tracks 1024 valid IDs and stores ID-to-address mappings in `w4096_d64`; a response clears its valid bit. |
| Read response | `common/prefetch/wppp_hb_resp.sv` | Throttles R at 252 queued writes, looks up `rid[9:0]`, and pipelines valid response payload plus recovered address. |
| Writeback | `common/prefetch/wppp_ncp.sv` (`wppp_ncp_pipe`) | Queues payloads, handshakes AW and W independently, and counts successful W handshakes. |
| Pipeline wrapper | `common/prefetch/wpprefetch_rw_pipe_v2.sv` | Connects the four stages. `NCP_PIPE_ON=1`; the write-protection filter is bypassed. |

The older `prefetch_*`, `wpprefetch_rw`, and
`wppprefetch_rw_pipeline` implementations are retained source history but are
not instantiated by the active top.

## Hint and Address Contract

[FID1](docs/WPPP_ATC_CSR.md#merci-feature-ids) maps each nonzero 32-bit ID
to a row of 1–16 cache lines with a programmable upper bound. This mode
shares the same ATC. The default packet uses eight records with this layout.

```text
bits [63:16]  virtual byte address VA[47:0], 64-byte aligned
bits [15:0]   cacheline count, 1 through 65535
```

Address zero marks an unused slot. A nonzero VA with zero count or an
unaligned VA is invalid. The translation stage rejects a hint whose end would
exceed the unsigned 48-bit VA domain. The selector advances through all eight
positions even when a position is unused. Explicit `PACKED_HINT_FORMAT=1`
retains the previous 16/42 format for compatibility builds.

At the host-facing boundary, this project explicitly assumes paired AXI write
channels. The hint snoop requires AWVALID, AWREADY, WVALID and WREADY on
the same clock edge to sample WDATA. It does not independently associate AW and
W, so a producer that separates those handshakes is outside the current
integration contract. WPPP's outgoing NCP writer allows either AW/W transfer order.

Translation is `PA = VA - csr_wppp_translation_offset`; the software-supplied
offset is page aligned, changes only at very low frequency, and requires a
cache flush after a change. Every page fragment preserves VA `[11:0]`. The PA
range rule is:

```text
cxl_start_pa <= translated fragment
translated fragment end <= cxl_start_pa + csr_addr_ub
```

The entire fragment is checked in a 65-bit domain after translation. It is
dropped rather than clipped when outside the range. Cache admission does not
depend on this guard. `csr_addr_lb` remains connected but unused, while
`csr_addr_ub` is a span, not an absolute endpoint.

For cacheline index `n`, the read address is `translated_address + n * 64`.

## AXI and Ownership Contract

- Reads are single-beat, 64-byte, fixed bursts: `arlen=0`, `arsize=6`, and
  `arburst=0`.
- The current branch drives `aruser=6'b110000` (device-biased); this intentionally
  differs from the older host-biased implementation.
- Each FIFO head is copied into an active-hint register and popped once. If AR
  is backpressured, a pending register holds VALID, ID, and address stable;
  the engine discards an unissued remainder if its window becomes invalid.
- Only `arid[9:0]` carries WPPP ownership. The LUT blocks reuse while the next
  ID remains valid and naturally supports out-of-order responses.
- `wppp_hb_resp` backpressures R before the response FIFO fills, releases
  each matched ID, and forwards OKAY/EXOKAY payloads. It discards SLVERR/DECERR
  payloads. The design assumes single-beat returns.
- The writer holds the FIFO head until AW and W both transfer. The final
  CXL merge buffers one address so an AW-first HPPB client can present W
  when external AWREADY is low. BREADY stays high.
- NCP writes use all 64 byte strobes and `awuser=7'b0100010`. The local
  `axi_ports.awuser` field is only six bits, so Questa reports a width mismatch
  and the MSB is truncated at this integration boundary. That MSB is zero in
  the current constant, so the numeric value is preserved; the declaration
  mismatch remains an open cleanup/contract issue in `BUG.md`.
- `prefetch_ok_cnt` counts completed W handshakes. It does not prove a
  successful B response. `prefetch_abt_cnt` counts rejected fragment remainders and matched read errors.

## Capacity and Generated IP

The translation cache holds 524,288 4 KiB mappings (2 GiB coverage) across four
banks, 16,384 sets per bank, and eight 64-bit ways. VA `[13:12]` selects bank,
VA `[27:14]` selects set, and VA `[47:28]` is the tag. A 32x8 hashed MSHR
coalesces equal VPNs. A one-entry-per-cycle timing wheel produces the fixed
440-cycle translation service (1.1 us at the target 400 MHz), followed by one
cycle to commit the RAM write. Cache rows use four instances of the existing 512x16K RAM and
are cleared by a row sweep rather than reset flops. Same-cycle timer release
and allocation preserve the new entry. The 440-slot timer uses explicit wrap;
its flush index covers slots above 255.

Per-set round-robin pointers use 196,608 bits of logical RR storage across the four
banks. Their local `no_rw_check` attribute is safe because same-set insertion
collisions bypass the RAM read. Without it, Quartus 25.3 expanded the pointer
arrays into registers; see `WPPP-ATC-RAM-013` for the synthesis comparison.

The hint FIFO is 73 bits wide and the response-to-NCP FIFO is 588 bits wide.
Both checked-in `.ip` descriptors now request depth 256, despite historical
module names that refer to older shapes. Their descriptors expose 8-bit
`usedw`. The engine uses all eight response occupancy bits for R backpressure.
The hint FIFO exposes eight debug occupancy bits and uses its full flag for admission.

The ownership table provides 1024 active ID slots backed by a 4096x64 RAM.
Only the low 1024 entries are addressed. `csr_flush_lut` clears validity but
does not need to erase RAM contents.

## Comparison with the CMD-P Draft

The supplied `hpca2027-paper305-revision.pdf` describes the interface on
pp. 7–8 and the FPGA configuration on pp. 8 and 10. The selected scope here is
a fixed-offset translation-cache emulator, with the following boundaries:

| Draft feature | Current implementation and remaining difference |
| --- | --- |
| Eight 64-bit hints per line, 48-bit VA and 16-bit count; zero-address sentinel (pp. 7–8, Code 1) | Implemented. Maximum count is 65,535 lines, or 4 MiB minus 64 bytes. The draft's rounded 4 MiB statement needs an explicit encoding rule if zero is intended to mean 65,536. |
| Two 64 KiB command regions with private 64-byte thread slots (p. 8) | WPPP snoops one globally configured 4 KiB page; no process association or per-source isolation. |
| PASID-tagged ATC and ATS over CXL.io (p. 7) | One fixed-offset address space, `PA = VA - offset`; no PASID, ATS requester, or arbitrary page mappings. |
| Four banks, 16K sets per bank, eight ways, 2 GiB reach (p. 8) | The four-bank builds match this geometry. Tags omit PASID. Round-robin replacement and 256 MSHRs are implementation choices. |
| Three-cycle hit and average 1.1 us ATS service (p. 8) | With engine ready, accepted lookup at edge N reaches engine acceptance at N+8 or N+9. Miss service is fixed at 440 cycles plus one RAM commit cycle; it does not model ATS variability. The shared FSM is not four concurrent lookup lanes. |
| Per-process drain and invalidation protecting writes/remapping (p. 7) | Global ATC flush cancels translation work and sweeps cache; already-issued engine work continues. No end-to-end drain acknowledgement or selective invalidation. |
| Forward read responses as NCP writes (p. 8) | Successful returns flow through a backpressured response FIFO. Matched read errors are counted and discarded. |
| 400 MHz implementation and workload ATC hit rates (pp. 8, 10) | Frequency requires fresh timing evidence. Directed functional simulation does not establish workload hit rates or speedups. |

For a warm, in-range fragment with a ready engine, N is the accepted cache
lookup. The RAM returns its row after N+1. Each bank captures its row at N+2,
compares tags at N+3, and selects a winner per pair of ways at N+4. In the N+8 build the
cache registers the winning bank response at N+5. At N+6 the stage saves the hit
payload and range checks and advances the cursor. The checks qualify the
payload at N+7. A ready engine accepts at N+8. A continuation can start its
next lookup at N+9, or a queued new hint at N+10. The N+9 build registers
each bank result at N+5 and shifts the remaining stages one edge later.
The only RTL selection is `REGISTER_BANK_RESULT` in `wppp_atc_config.sv`.
[CSR 95](docs/WPPP_ATC_CSR.md#csr-95-diagnostics) reports the selected latency.
The fixed miss service still
accepts the fill at allocation+440 and commits it one cycle later.

## Active Gaps

- Separate hot-page migration timing follow-up. The two-bank five-cycle fit
  (410528) measured −2.337 ns from the migration counter to the destination
  address capture enable. Pipeline the availability indication together with
  its source/destination addresses, then check consecutive migration events
  for loss or duplication. See the [measured path](logs/timing_1g_2bank_410528.xqd37d/expanded/non_atc.rpt)
  and [address handler](hardware_test_design/common/hot_page_push/hot_page_addr_handler.sv).
- Production-mode end-to-end and directed cache tests are maintained separately
  from the legacy AXI tests; see `WPPP-TCACHE-008` and current regression JSON.
- This remains a fixed-offset, single-address-space emulator. There is no
  PASID, ATS requester, arbitrary mapping backend, or downstream drain.
- A 65,535-line hint can occupy the single front end for 1,025 page lookups;
  ingress pressure can cause counted drops. Bank count is not lookup width.
- The paired AW/W hint-write behavior is an explicit project integration
  assumption, not general AXI-channel support. The AXI integration simulation
  drives and checks that contract, but the RTL has no recovery if a future
  producer violates it.
- The v2 filter path and several legacy status/control ports are bypassed,
  ignored, or undriven. Do not infer behavior from their names without tracing
  the active connections.

See [`BUG.md`](BUG.md) for issue states and
[`wppp_sim/README.md`](wppp_sim/README.md) for verification coverage.

## AXI-Level Integration Harness

`wppp_integration_sim` wraps the extracted production hint snoop, the explicit
legacy/direct branch of `wppp_translation_stage`, both v2 engines, and both
final WPPP/HPPB arbiters. An
AXI-level fake CXL IP forwards device-biased WPPP reads to two queued ports on
a shared fake device MC and terminates NCP writes in separate host/CPU sinks.
Ordinary host traffic traverses the same fake CXL IP, DUT pass-through, and MC.

HPPB remains deliberately inactive: its AXI requester ports use the production
inactive stubs, and the testbench fails on any HPPB request activity. This
boundary verifies the historical 14/50 direct-PA hint path through read/push
completion without simulating CXL link/protocol behavior or an active migration
engine. The separate `wppp_atc_integration_tb` selects the production 48/16
cache mode, and `wppp_atc_directed_tb` exercises the translation subsystem. See
[`wppp_integration_sim/README.md`](wppp_integration_sim/README.md) for the
topology, maintained tests, and extension points.

The active HPPB contention suite drives one WPPP engine and one migration engine through both arbitration levels. It checks FIFO reservation limits, stalled requests and responses, reset recovery and destination data. [Contention tests](wppp_integration_sim/axi_contention/README.md)

## Workflow Migration Boundary

The simulation tiering, JSON evidence, fresh-report compile checks,
documentation ownership, and best-effort notification behavior were adapted
from `/research/yans3/r1bes_v243_remap`. Its remap-specific RTL tests,
multi-repository launch/publish flow and incident history were not copied.
`tools/run_spr5.sh` allocates SPR5 through Slurm and invokes the existing
single-project runners: four CPUs/16 GB with Quartus 26.1 FPGA Edition for
simulation, 20 CPUs/60 GB with Quartus 25.3 for compilation. Compilation uses
`sbatch` and immediately returns the job ID and evidence paths. The batch job
sends start and terminal status pings; no polling agent remains attached.
The complete `sim-validate` gate records a validation receipt and source hashes.
Compilation verifies that receipt, reserves the worktree, checks inputs again
in the batch job, and archives fresh reports with hashes. This makes the
simulation-to-compilation handoff recoverable from tracked workflow tools.
For the 2 GiB comparison use `codex/wppp-2g-c8` and `codex/wppp-2g-c9`
with one seed 2 fit and a separate passing receipt for each branch.
Follow the [SPR5 runbook](README_LOCAL_MACHINE.md) for clean-checkout setup,
one-shot status checks, and failure recovery. No board programming or bitstream
publication is part of this workflow.
