# WPPP Prefetch Module Contract

This directory contains several generations of prefetch RTL. The production
top uses the translation-cache hint front end followed by two instances of the
v2 WPPP read/push pipeline.

## Active Hierarchy

```text
wppp_hint_snoop                 (VA/count or feature-ID decode and one-line ingress buffer)
wppp_translation_stage         (FIFO, page splitter, MSHR, delay, PA guard)
  +-- fifo_81b_32d             (81-bit decoded-hint FIFO, depth 32)
  +-- wppp_translation_cache   (4 banks x 16K sets x 8 ways)
        +-- 4 x wppp_translation_cache_bank
              +-- bram_b512_d16384 (one 512-bit x 16K RAM per bank)
  |
  +-- page-local translated fragments to two instances of:
wppprefetch_rw_pipeline_v2
  +-- wppp_hb_req
  |     +-- fifo_73b_256d_sclr (73-bit hint FIFO, configured depth 256)
  +-- wppp_lut
  |     +-- w4096_d64          (ID -> original read address)
  +-- wppp_hb_resp
  +-- one pipeline register
  +-- wppp_ncp_pipe
        +-- fifo_588b_256d_sclr(588-bit response FIFO, configured depth 256)
```

`ed_top_wrapper_typ2.sv` instantiates the pipeline hierarchy twice. The AFU
hint snoop advances the selector through all eight or sixteen physical slots, including
unused slots. The selector also flips at each line capture. The translation stage retains that selector on every page
fragment. HPPB remains a separate AXI client at the final arbiters, but HPPB
migration state has no connection to WPPP hint lookup or cache insertion.

## Module Responsibilities

- `wpprefetch_rw_pipe_v2.sv`: active wrapper. Connects request, ownership,
  response, and NCP stages. The filter is bypassed and `NCP_PIPE_ON` is one.
- `wppp_hint_snoop.sv`: AFU integration block extracted from `afu_top.sv`.
  A write in the configured 4 KiB hint page captures one 512-bit line and
  emits one slot per cycle. ID mode pipelines the slot selection, two
  16-by-5-bit partial products, their sum and the row base addition.
  The buffer holds one packet. Matching writes while busy drop and count.
- `wppp_translation_stage.sv`: queues decoded records in the generated
  registered show-ahead `fifo_81b_32d`, splits them at 4 KiB boundaries, looks
  up each VPN, models miss service with a 32-set/8-way MSHR and 440-cycle
  translation-service timer, applies the translated-PA range guard, and holds each accepted
  fragment until its selected engine FIFO is ready.
- `wppp_translation_cache*.sv`: implement the banked 2 GiB cache.
  Each bank uses one generated 512-bit by 16,384-entry RAM, with eight 64-bit
  ways packed into a row and byte enables selecting one way per insertion. A
  row sweep clears one set in every bank per cycle at POR and CSR flush; there
  is no reset port or reset loop over cache RAM.
- `wppp_csr_snapshot.sv` uses `wppp_stats_cdc.sv` to sample 26 statistics,
  CSR 95 and four 64-bit per-engine counters together every 64
  fast-clock cycles and transfers the held snapshot to the CSR clock with a
  request/acknowledge toggle.
- `wppp_hb_req.sv`: accepts `{count,address}` hints, transfers each FIFO head
  into a stable active-hint context, and issues one device-biased 64-byte read
  per cacheline. A backpressured AR is held independently of live enable,
  abort, range, and LUT gating; IDs and cacheline state advance only on the AR
  handshake.
- `wppp_lut.sv`: records the exact accepted AR address under `arid[9:0]` and
  prevents reuse until the corresponding read response consumes it. Each of 32
  banks checks the next issue ID on the current AR handshake. An accepted
  return for that next ID is forwarded on the same edge. A stalled candidate
  becomes available when its own response transfers.
- `wppp_hb_resp.sv`: accepts out-of-order responses, obtains the original
  address from the LUT RAM, and aligns it with the payload through two stages.
- `wppp_ncp.sv`: contains both the inactive FSM implementation and active
  `wppp_ncp_pipe`. The active module queues response tuples, holds AW and W independently until each transfers,
  and increments `success_count` on W handshake.
- `wppp_filter_check.sv`: implemented source but bypassed by the v2 wrapper.

## Stable Invariants

- A hint describes contiguous 64-byte cachelines.
- An AR handshake and LUT insertion are atomic (`write_lut = arvalid && arready`).
- Each final CXL merge reserves one of 480 response slots per external AR
  handshake and releases it on the external R handshake. The two ports have
  independent limits. WPPP, migration and address-list requests on the same
  port draw from the same count. The registered full flag blocks new reads
  while allowing pending replies and writes to drain. The common bridge reset
  starts a new count. Hint and ID-table controls do not reset the reservations.
- FIFO-head ownership transfers once into the active-hint register. The active
  hint retires on its final AR handshake or when its remaining lines fail the range check.
- Once ARVALID has been sampled with ARREADY low, ARVALID, ARID, ARADDR, and
  attributes remain stable until acceptance.
- A response ID is not reusable while its valid bit is set.
- Response ordering need not match request ordering.
- Each accepted response produces at most one NCP FIFO entry.
- NCP retires one FIFO entry once both AW and W have transferred. The final CXL arbiter buffers a selected address to support either external order.
- `csr_flush_lut` invalidates all outstanding ownership entries; software must
  coordinate it with traffic because late responses are then discarded.

## Integration Assumptions and Limits

- At the host-facing boundary, AW and W are presented and accepted in the same
  clock cycle. `wppp_hint_snoop` captures only on the paired handshake.
  It never drives READY and has no independent address and data buffers.
- Production hint slots use the 48/16 format below. The explicit simulation
  compatibility mode alone retains 50-bit direct addresses and 14-bit counts.
- The translated PA guard uses
  `[cxl_start_pa, cxl_start_pa + csr_addr_ub)` and checks the complete page
  fragment with 65-bit arithmetic. `csr_addr_lb` remains unused.
- A matched SLVERR/DECERR releases the ID and increments the abort counter (CSR 62). It emits no NCP data. Malformed `rlast` is unchecked.
- A successful write statistic means W was accepted, not that B was OKAY.
- The top-level AXI interface carries six AWUSER bits while the NCP module
  declares seven.
- Both generated engine FIFOs have 256 entries and eight-bit `usedw`.
  Admission checks the hint FIFO full flag. The response path throttles R
  when the write FIFO reaches 252 entries.

## Translation-Cache Hint Contract

[Feature mode](../../../docs/WPPP_ATC_CSR.md#merci-feature-ids) expands up to
sixteen nonzero IDs into VA/count records. The reset-default packet supplies
eight records directly using this layout.

```text
63                                               16 15            0
+--------------------------------------------------+---------------+
| virtual byte address VA[47:0]                    | count[15:0]   |
+--------------------------------------------------+---------------+
```

- The address is a 64-byte-aligned, nonzero, unsigned 48-bit VA. Software packs
  a word as `(va << 16) | count`; no C bitfield layout assumption is required.
- Address zero marks an unused slot. A nonzero address with zero count or
  misalignment is invalid. Counts 1 through 65,535 are supported, for a maximum
  of 4 MiB minus 64 bytes. Zero does not encode 65,536 cachelines.
- Translation uses 4 KiB pages and preserves VA `[11:0]`. Each page fragment
  receives a separate lookup. A maximum-sized hint can touch 1,025 pages when
  unaligned to a page; all its fragments are processed before the next hint.
  Hints whose exclusive end exceeds 2^48 are rejected before lookup.
- `PACKED_HINT_FORMAT=1` explicitly selects the old
  `{reserved[5:0], count[15:0], VA[47:6]}` format with zero count unused.
  `LEGACY_HINT_FORMAT=1` retains the older direct-PA regression format. Neither
  compatibility mode is selected in the production top.
- Push eligibility is checked only after translation. The range supplied by
  software is a PA range, and each translated page fragment is accepted only
  when its entire cacheline interval lies in that range. A rejected fragment
  is dropped before WPPP issue and counted independently; it does not reject
  other page fragments from the same original hint.
- Cache fill is independent of push eligibility. A completed translation is
  inserted even when its PA is outside the configured push range. The PA guard
  is applied to the translated result after lookup and before WPPP issue, not
  to the input VA or to cache admission.

## Cache, Miss, and Flush Behavior

- Four banks with 16,384 sets each and eight 64-bit ways per set hold
  524,288 cached 4 KiB translations, representing 2 GiB of virtual coverage.
- VA `[13:12]` selects the bank, VA `[27:14]` selects the set, and VA `[47:28]`
  is the 20-bit tag. Entries contain a 40-bit PPN for 52-bit PA reconstruction.
  Replacement is round-robin independently for every bank/set.
- At fill acceptance each bank reads the per-set MLAB replacement pointer
  and registers an eight-bit victim-way mask. A consecutive fill to the same
  set takes the preceding commit's next pointer. On the following edge the
  registered mask selects the data RAM byte lanes. Flush clears every pointer.
- After lookup acceptance at N, the cache RAM supplies its row after N+1.
  The bank captures the row and tag at N+2, compares all eight ways at N+3,
  and selects a winner per pair at N+4. The cache registers the winning PPN
  at N+5. The translator captures the hit payload and PA range predicates at
  N+6, qualifies the range at N+7, and transfers to a ready engine at N+8.
  Setting `REGISTER_BANK_RESULT` in `wppp_atc_config.sv` adds a register
  for valid, hit and PPN after pair selection and before the global bank mux.
  All later edges shift by one cycle. Engine acceptance becomes N+9.
- The lookup samples the configured PA window and fragment length. While RAM
  is reading, the stage computes the inclusive last byte within the 4 KiB page.
  It compares the translated first byte against the lower bound and the last
  byte against the exclusive upper bound. Zero-span and overflow windows reject.
- The stage registers the MSHR set on lookup acceptance, reads its VPN tags,
  and compares them before miss classification. Classification uses current
  way-valid bits so concurrent fills can free a way. Admission reserves the way
  and starts its timer on the same edge. Registered one-hot set and way masks
  enable its local tag write one edge later. Cache fills broadcast the
  entry data to all ways and use RAM byte enables to select the victim.
- Every absent lookup increments the miss counter. The first miss for a VPN
  allocates one of 256 MSHR entries and one translation timer slot. Further
  misses matching that in-flight VPN increment the coalesced counter. Every
  miss fragment is discarded; no requester is replayed.
- At allocation the timer stores the VPN, translated PPN and releasing set/way
  together. The wheel reads its next slot one edge ahead, so the due register
  drives the cache without a second miss-table lookup. A one-slot wheel forwards
  the allocated record directly.
- When the timer expires, exactly one mapping is inserted and the MSHR entry is
  released. A full hashed MSHR set and a timer-wheel slot collision are distinct
  capacity drops with distinct counters.
- The production service delay is 440 fast-clock cycles (1.1 microseconds at
  the target 400 MHz), measured from miss allocation to cache insertion
  acceptance. The RAM write commits one cycle later. The timer supports
  non-power-of-two lengths and preserves a new allocation when the old slot
  is released in the same cycle. Flush clears every timer slot.
- An outstanding lookup remembers a matching fill through response classification,
  covering the interval between its RAM read and retirement.
  This prevents duplicate admission after its MSHR was released.
- `PA = VA - csr_wppp_translation_offset`. The offset must fit in 52 bits and
  be page aligned. Misalignment, excessive width, and subtraction underflow
  are rejected and counted; no wrapped mapping is inserted.
- CSR flush drops queued or active pre-WPPP records, cancels MSHRs/timers, and
  sweeps 16,384 cache rows. Fragments already handed to an engine FIFO proceed.
  All statistics survive this flush and clear only at power-on reset.

## WPPP-Specific CSR Map

The CSR file has 108 entries. Build A added read-only counters 96 through 104.
CSR 67 is a write-one event implemented as a clock-domain-crossing toggle. See [`../../../docs/WPPP_ATC_CSR.md`](../../../docs/WPPP_ATC_CSR.md)
for the per-register direction, bit fields, counter semantics, and software
programming sequence.

| Index | Meaning |
| ---: | --- |
| 66 | Translation offset, byte address (RW) |
| 67 | Bit 0: trigger full cache flush (write event) |
| 68 | Status: ready, flush busy/done, MSHR occupancy/high-water |
| 69–74 | Hit, miss, coalesced miss, unique allocation, insertion, PA/translation rejection |
| 75–80 | Invalid slot, decoded-FIFO drop, MSHR admission drop, timer-capacity drop, flush record drop, flush MSHR cancellation |
| 81–85 | Decoded/timer full cycles and episodes, packed MSHR occupancy/high-water |
| 86–88 | Busy snoop observations, engine-0 FIFO drops, engine-1 FIFO drops |
| 89–91 | Hint-line, engine-0 FIFO, and engine-1 FIFO full cycles |
| 92–94 | Hint-line, engine-0 FIFO, and engine-1 FIFO full episodes |
| 95 | Image version, coverage, banks, warm latency, sticky faults and port outstanding reads |
| 96–97 | Paired hint-page transfers and accepted packets dropped while busy |
| 98–100, 101–103 | Physical port 0 and 1 W transfers, stall cycles and unused ready cycles with WPPP data waiting |
| 104 | Accepted hint addresses missing a concurrent W transfer |
| 105–107 | FID1 format select, table VA, maximum ID and fixed row length |

The emulator processes all page fragments of one hint to completion. A
future option is page-boundary time slicing: after completing one page
fragment, save the remaining VA, count, and engine selector as a continuation,
place it behind already queued hints, and later resume it. This bounds
head-of-line blocking for larger hints while preserving page-local lookup and
range checks. It is deferred; large hints can occupy the front end long enough
to fill the ingress queue. Ingress drops remain observable through the existing
CSRs.

The 256-entry response FIFO withdraws RREADY at occupancy 252, leaving
space for three response pipeline stages and one slot of margin. Each engine
counts one abort per rejected fragment remainder and one per matching AXI read
error. CSR 62 sums the engine counters. CSR 63 counts accepted W beats.

This is a single-address-space, fixed-offset emulator. It has no PASID, ATS
requester, arbitrary page-mapping backend, or downstream completion drain.
Software must use stable, read-only, uniformly offset mappings while any push
is outstanding. A cache flush alone does not make remapping or writes safe.
The configured hint region remains one 4 KiB page. Cache banks share one
active-fragment FSM and process one lookup at a time.

## Regression Compatibility and Coverage Gap

The maintained `wppp_integration_sim` cases deliberately instantiate
`wppp_hint_snoop` with `LEGACY_HINT_FORMAT=1` and
`wppp_translation_stage` with `LEGACY_DIRECT_MODE=1`. They still verify fake-CXL/fake-MC,
dual-engine WPPP, arbitration, backpressure, response ordering, and inactive
HPPB behavior using the historical direct-PA records. They do not demonstrate
translation-cache correctness. The separate `sim-integration-atc` target uses
the production hint format and translated path. Its end-to-end case checks
POR sweep completion, decoded-FIFO transport, an intentional cold miss,
delayed fill, a later RAM hit, translated-PA device reads, and CPU-side push
writes.

`sim-atc-directed` covers timer reuse, coalescing/MSHR pressure, page splitting,
PA/offset rejection, RR replacement, flush cancellation, ingress pressure,
the hint ABI, maximum counts, and statistics CDC. See the integration README
and current JSON results for the distinction between defined tests and passing
evidence. These tests do not establish CXL protocol correctness or FPGA timing.

## Legacy Source

`prefetch_dummy.sv`, `prefetch_fifo.sv`, `prefetch_hint_fifo.sv`,
`prefetch_one.sv`, `prefetch_read_write*.sv`, `wpprefetch_rw.sv`, and
`wpprefetch_rw_pipe.sv` are not in the active production hierarchy. Preserve
them unless a separate cleanup change proves they are no longer required by
another build configuration.

Behavioral changes to the active hierarchy require an update to this contract,
the relevant standalone or integration test, `BUG.md`, and `CHANGE.md`.
