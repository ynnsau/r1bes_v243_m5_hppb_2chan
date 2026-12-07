# Known WPPP Bugs and Contract Risks

Last updated 2026-12-06.

This is the issue/status index. Stable behavior belongs in the prefetch module
contract, test definitions belong in the relevant simulation README, and
completed outcomes belong in `CHANGE.md`.

## Issue Index

| Issue | State | Severity | Evidence |
| --- | --- | --- | --- |
| [`WPPP-AR-DEQUEUE-001`](#wppp-ar-dequeue-001-final-hint-can-dequeue-before-ar-handshake) | Fixed; expected-pass regression | High data/protocol | `RUN_AR_LAST_STALL`; `RUN_INT_DB_BACKPRESSURE` |
| [`WPPP-RANGE-HOL-002`](#wppp-range-hol-002-out-of-range-head-blocks-the-hint-queue) | Open; deterministic XFAIL | High liveness | `RUN_RANGE_HEAD_BLOCK_REPRO` |
| [`WPPP-AWUSER-WIDTH-003`](#wppp-awuser-width-003-ncp-awuser-is-truncated-at-the-interface) | Open integration cleanup | Low | Questa elaboration warning |
| [`WPPP-HINT-HANDSHAKE-004`](#wppp-hint-handshake-004-hint-snoop-assumes-paired-aw-and-w) | Accepted project contract | Medium if violated | Integration host driver and README contract |
| [`WPPP-FIFO-METADATA-005`](#wppp-fifo-metadata-005-active-rtl-retains-old-usedw-widths) | Open tooling cleanup | Low | `.ip` descriptor/RTL inspection |
| [`WPPP-V2-SURFACE-006`](#wppp-v2-surface-006-legacy-control-and-filter-surface-is-inactive) | Documented limitation | Low | RTL integration inspection |
| [`WPPP-BUILD-COLLATERAL-007`](#wppp-build-collateral-007-quartus-project-is-missing-generated-ip-and-source-context) | Restored; quick elaboration passed | Build prerequisite | Quartus 25.3 IP inventory and fresh quick-elab report |
| [`WPPP-TCACHE-008`](#wppp-tcache-008-first-translation-cache-rtl-lacks-directed-functional-regression) | Directed coverage added | Verification | Production ATC integration and directed suite |
| [`WPPP-ATC-TIMER-009`](#wppp-atc-timer-009-timer-reuse-loses-new-miss) | Fixed; regression | High liveness | `RUN_ATC_TIMER_REUSE` |
| [`WPPP-ATC-READY-010`](#wppp-atc-ready-010-registered-enqueue-loses-ready-transition) | Fixed; regression | High data | `RUN_ATC_READY_RACE` |
| [`WPPP-ATC-FILL-011`](#wppp-atc-fill-011-in-flight-lookup-can-allocate-duplicate-fill) | Fixed; regression | Cache capacity/correctness | `RUN_ATC_FILL_PHASES` |
| [`WPPP-NCP-OVERFLOW-012`](#wppp-ncp-overflow-012-full-response-fifo-drops-prefetches) | Open; reproduced | Prefetch delivery/measurement | Isolated 512-line NCP-stall characterization |
| [`WPPP-ATC-RAM-013`](#wppp-atc-ram-013-replacement-pointers-expand-into-registers) | Inference corrected | FPGA area/timing | Isolated Quartus 25.3 synthesis comparison |
| [HPPB migration FIFO credits](wppp_integration_sim/axi_contention/README.md) | Open, reproduced before ATC | Migration completion and data | Generated FIFO overflows with concurrent cacheline pushes and an always-ready AXI endpoint |
| [Shared AXI address and response backpressure](wppp_integration_sim/axi_contention/README.md#two-independent-mux-behaviors) | Open, reproduced before ATC | Protocol | Stalled outgoing AR/AW change owner. A synthetic stalled leaf can lose R/B. |

## WPPP-AR-DEQUEUE-001: Final Hint Can Dequeue Before AR Handshake

Status: fixed on 2026-08-18; promoted to standalone and AXI-level integration
expected-pass regressions

Severity: high; a cacheline request can be silently lost under AR backpressure

The former implementation asserted `dequeue_valid` whenever
`cl_counter + 1 == num_cl`, independent of `arvalid && arready`. A one-line
hint could therefore disappear before becoming eligible, and a multi-line
hint lost its final request whenever that AR was backpressured.

The fix transfers a FIFO head exactly once into an active-hint register. The
FIFO may then advance, but the active base/count/index remain stable until the
final AR handshake. A fall-through pending-AR register captures the payload
when READY is low and holds VALID, ID, and address independently of subsequent
enable, abort, range, or LUT-gating changes. Count, ID, LUT insertion, and final
active-hint retirement are all qualified by the same AR handshake.

Verify with:

```bash
module load quartus/26.1
make -C wppp_sim sim-focused WORKFLOW_NOTIFY=0
make -C wppp_integration_sim sim-stress WORKFLOW_NOTIFY=0
```

Required pass markers include:

```text
WPPP_TEST_PASS: RUN_AR_LAST_STALL
WPPP_TEST_PASS: RUN_INT_DB_BACKPRESSURE
```

## WPPP-RANGE-HOL-002: Out-of-Range Head Blocks the Hint Queue

Status: open; reproduced by the standalone expected-fail suite

Severity: high; one bad multi-line hint can stop all later prefetch work

The head hint is issued only when its address is inside the registered range.
There is no invalid-head drop, rejection response, or skip path. For a
multi-line out-of-range hint the cacheline counter remains zero and the entry
never dequeues, so valid hints behind it cannot reach the head.

The correct policy is a software/RTL contract choice: reject/drop with
observability, retain until bounds change, or add a recovery command. The
`WPPP-AR-DEQUEUE-001` fix intentionally preserves this behavior.

Expected marker:

```text
WPPP_REPRODUCED: out-of-range head hint blocks following valid hint
```

## WPPP-AWUSER-WIDTH-003: NCP AWUSER Is Truncated at the Interface

Status: open integration cleanup

Severity: low for the current constant; the intended NCP encoding should still
be confirmed at the CXL AXI boundary

`wppp_ncp_pipe` declares a 7-bit AWUSER and drives `7'b0100010`, while
`axi_ports.awuser` in `common/include/types.sv` is six bits. Questa warns about
the connection at elaboration and truncates the module output to the interface
width. The truncated seventh bit is zero in `7'b0100010`, so the current value
is preserved. Confirm the platform encoding before changing either side;
several other design blocks use the six-bit interface.

## WPPP-HINT-HANDSHAKE-004: Hint Snoop Assumes Paired AW and W

Status: accepted project integration contract; exercised by the AXI-level
integration harness

Severity: medium

`wppp_hint_snoop`, instantiated by `afu_top.sv`, recognizes the hint write with
channel-0 AWVALID/address and captures WDATA in that cycle without independently
pairing the AXI write channels. The project contract is now explicit: AW and W
for a hint-page write are presented and accepted in the same clock cycle. The
integration host driver obeys this rule and reports divergent AWREADY/WREADY
while the paired request is active.

Under that contract this is not classified as an RTL defect. A future source
that permits independently timed hint AW/W handshakes must first add address/
data pairing to the snoop or an adapter; merely relaxing the test driver would
make hint data association ambiguous.

## WPPP-FIFO-METADATA-005: Active RTL Retains Old USEDW Widths

Status: open tooling cleanup

Severity: low for current function; occupancy is debug-only

Both WPPP FIFO `.ip` files now specify depth 256 and an 8-bit `usedw` port.
`wppp_hb_req` retains a 5-bit signal from the former 32-entry hint FIFO, and
`wppp_ncp_pipe` retains a 7-bit signal from the former 128-entry response FIFO.
Full/empty drive functional flow control, so truncation currently affects only
debug visibility. Regenerated IP should be elaborated before adjusting widths.

## WPPP-V2-SURFACE-006: Legacy Control and Filter Surface Is Inactive

Status: documented limitation

Severity: low unless a consumer assumes the named ports are implemented

The v2 wrapper bypasses `wppp_filter_check`, ties abort statistics to zero,
and leaves several state/current-address/filter/next-address outputs unused or
undriven. `addr_seen`, response status fields, and CSR AXI-user inputs do not
control the active data path. Remove or implement these only in a separately
reviewed interface cleanup.

## WPPP-BUILD-COLLATERAL-007: Quartus Project Is Missing Generated IP and Source Context

Status: generated dependencies restored on SPR5 with Quartus 25.3; quick
elaboration passed on 2026-10-15. Full compilation/timing is a separate gate.

Severity: blocks project quick elaboration and full compile; standalone WPPP
simulation is unaffected

A real Quartus 25.3 quick-elaboration attempt on 2026-08-18 returned status 3
and was correctly classified `compile_fail`. That baseline was missing seven
generated QIP files and 36 synthesis/constraint files named by existing QIPs.
The affected set spans 27 descriptors, including the CXL tile, both active WPPP
FIFOs, the ID/address RAM, and the HPPB page table.

The same historical run also reported that AFU-banking sources could not resolve
`cxl_type2_defines.svh.iv` and `mc_axi_if_pkg`. That QSF did not establish their
required include/package context. The current `wppp_atc` baseline includes the
subsequent build-context fix, and fresh elaboration now passes after IP recovery.

Use `make quartus-ip-check` for the read-only inventory and
`make quartus-ip-plan` for the scoped Quartus 25.3 regeneration command. Do not
reuse the reference repository's stale WPPP FIFO output: its generated depths
do not match this branch's depth-256 descriptors. After regeneration, rerun
quick elaboration to expose and fix any remaining QSF file-list issue before a
full compile.

## WPPP-TCACHE-008: First Translation-Cache RTL Lacks Directed Functional Regression

Status: dedicated production-mode integration and directed tests added.

The legacy AXI suite still explicitly bypasses translation. Cache evidence
comes from `sim-integration-atc` and `sim-atc-directed`, which use full geometry
and generated RAM/FIFO models. The directed catalog covers miss/fill/reuse,
coalescing/MSHR saturation, page splitting and maximum count, PA rejection,
replacement, flush, engine/ingress pressure, ABI, and statistics CDC. Current
run evidence is recorded in `CHANGE.md` and per-run JSON. No small-geometry
backend is assumed: generated RAM requires the production geometry.

These tests do not validate PASID, ATS, CXL coherence, board operation, or
physical CDC timing. Those are outside the fixed-offset emulator contract.

## WPPP-ATC-TIMER-009: Timer Reuse Loses New Miss

Status: fixed; baseline reproduced before the change.

Allocation allowed reuse of a slot released on the same cycle, but a later
nonblocking assignment cleared its valid bit. The new MSHR stayed live with
no timer and future references coalesced forever. Allocation now retains slot
ownership while release still retires the old MSHR. `RUN_ATC_TIMER_REUSE`
requires both translations to fill and all outstanding entries to retire.

The 440-cycle service model also uses explicit modulo wrap and an auxiliary
flush index wide enough to clear every timer slot. The regression measures
440 cycles to insertion acceptance and 441 to RAM commit.

## WPPP-ATC-READY-010: Registered Enqueue Loses Ready Transition

Status: fixed; baseline reproduced before the change.

The stage formerly advanced after sampling engine readiness, then presented a
registered enqueue pulse one cycle later. Readiness could be withdrawn before
the engine sampled the pulse, losing the fragment. The stage now supplies an
enqueue strobe from its held fragment and current selected-engine readiness;
both stages transfer ownership on the same edge. Flush/reset suppress the
strobe. `RUN_ATC_READY_RACE` checks exactly one accepted transfer after ready
is withdrawn and restored.

## WPPP-ATC-FILL-011: In-flight Lookup Can Allocate Duplicate Fill

Status: fixed; baseline reproduced before the change.

A lookup accepted one cycle before a due fill can read the old RAM row. By the
time its miss is classified, the old MSHR has been released but the cache write
is only committing. The miss formerly allocated another translation and
inserted a second copy of the same tag, wasting a way and replacement work.
The stage now retains the accepted-fill VPN through the RAM commit cycle and
coalesces a matching in-flight miss against it. `RUN_ATC_FILL_PHASES` tests
seven neighboring timing offsets and requires exactly one admission/insertion
plus a later hit for each VPN.

## WPPP-NCP-OVERFLOW-012: Full Response FIFO Drops Prefetches

Status: preexisting downstream limitation, reproduced on 2026-10-15.

The read-response path always accepts responses, but `wppp_ncp_pipe` enqueues
only while its 256-entry response FIFO is not full. Read issue does not reserve
response-buffer space. Responses that arrive while the FIFO is full are
discarded without a dedicated drop counter. ATC or engine-hint FIFO drop
counters do not account for these losses.

An isolated Slurm simulation warmed eight ATC pages, submitted a 512-line hint
in the production format, and held NCP AW/W readiness low until all read
responses arrived. It observed 512 reads, 512 returned responses, 256 FIFO-full
drops, and 256 correct CPU writes after readiness returned. The other 256
destination lines were absent; no protocol or surviving-data errors occurred.
The existing engine FIFO/LUT behavioral models were used, with generated ATC
RAM/FIFO models. The generated NCP descriptor also specifies depth 256.

Evidence, invocation, source snapshots, and hashes are preserved in
`wppp_integration_sim/logs/atc_long_ncp_baseline_20261015/`. This characterization
is separate from the 29 expected-pass functional cases; it is not a passing
lossless-delivery test. The engine RTL is unchanged by this ATC work.

Maximum-count support therefore describes decoding, translation, and
fragmentation. Delivery is best-effort under downstream pressure. Lossless
delivery requires response backpressure with pipeline headroom or read-admission
credits that correctly survive LUT flush and canceled responses. That downstream
flow-control change is outside the current fixed-offset ATC implementation.

## WPPP-ATC-RAM-013: Replacement Pointers Expand into Registers

Quartus 25.3 rejected all four 16,384x3 `rr_mem` arrays as RAM because of their
read-during-write behavior (Info 276009). The original `ramstyle = "MLAB"`
attribute alone did not prevent expansion into registers and read multiplexers.

The correction adds `no_rw_check` locally. Same-set insertion collisions already
bypass the memory value with `insert_pipe_way + 1`, and flush suppresses pointer
reads. The collision read value is therefore unobservable; this attribute does
not relax a required functional read-during-write guarantee.

An isolated full-size production-bank synthesis comparison under Slurm, using
Quartus 25.3 and identical generated data RAM, changed only this attribute.
Per-bank estimates fell from 38,057 to 2,971 ALMs and from 49,278 to 126
dedicated registers. All 49,152 replacement-pointer bits moved into MLAB RAM;
data RAM was unchanged. These are synthesis estimates, not fitted utilization.
Evidence is in `logs/rr_inference_20261015/`.

The initial full-project attempt was intentionally stopped before fitting once
this correction was established. It is neither a timing pass nor a timing
failure; final compile evidence is recorded separately in `CHANGE.md`.
