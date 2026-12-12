# WPPP AXI-Level Integration Simulation

This directory verifies the full WPPP data path at the AXI boundary without
modeling the CXL wire protocol. It is separate from `wppp_sim`, so the existing
standalone pipeline cases and known-defect reproducers remain unchanged.

The [active WPPP/HPPB contention suite](axi_contention/README.md) drives both engines through the nested production arbiters on one CXL port.

## Wrapping Level

The DUT wrapper keeps the production logic that determines WPPP behavior:

- `wppp_hint_snoop`: observes a host write to the configured hint page and
  emits its eight packed hints in explicit legacy format;
- `wppp_translation_stage`: instantiated with `LEGACY_DIRECT_MODE=1`, making
  the old direct-PA regression path explicit without claiming cache coverage;
- both `wppprefetch_rw_pipeline_v2` engines, including their hint FIFOs,
  request-ID LUTs, response paths, and NCP writers;
- both final production `axi_arbiter` instances.

The wrapper deliberately excludes the CXL hard IP, full `afu_top`, CSR fabric,
memory-controller IP, and active HPPB engines. Their relevant AXI behavior is
represented by small behavioral endpoints:

```text
host AXI agent
      |
      v
fake_cxlip host ingress -> WPPP integration wrapper -> fake_mc host port
                                  |
                 hint snoop -> legacy stage -> two WPPP engines
                                              |              |
                         device-biased AR ---+              +--- NCP AW/W
                                             v                  v
                                      fake_cxlip           fake_cxlip
                                             |              CPU sinks
                                             v
                                      fake_mc DB ports
```

This is the intended level for injecting hint-page writes and ordinary memory
requests, then checking the resulting device-side reads and host-side push
writes. It validates the AXI contract and production WPPP stages while keeping
simulation fast and deterministic.

## Endpoint Responsibilities

`fake_cxlip` is an AXI router/sink, not a CXL protocol model. It:

- passes ordinary host AXI reads and writes through the wrapper to the MC;
- forwards each WPPP device-biased AR to the corresponding fake-MC DB port;
- terminates each WPPP NCP write in a channel-specific host/CPU memory sink;
- checks the NCP request shape, full-line byte strobes, and six-bit AXI-user
  value after the production interface truncation.

`fake_mc` provides one shared sparse device-memory image. Its host port accepts
ordinary full AXI reads/writes, and its two queued DB ports return WPPP reads
with fixed latency. It checks address range, one-beat 64-byte request shape,
and `aruser=6'b110000`. The CPU sinks are intentionally separate: a WPPP read
comes from device memory, while the final NCP write goes to host memory.

The integration file list uses the generated 256-entry engine FIFOs and read-ID RAM. The standalone engine suite also provides behavioral models.

The production translated-path top compiles the generated simulation wrappers
and cores for `fifo_81b_32d` and `bram_b512_d16384`. The load step uses the
`altera_mf_ver` and `altera_lnsim_ver` libraries supplied by the required
Quartus 26.1 module, so the tested FIFO latency, byte enables, `OLD_DATA`
collision behavior, and two-cycle RAM read come from the vendor models.

## Legacy Compatibility Boundary

The maintained vectors were written before the translation-cache format and
encode each slot as `{count[13:0], direct_PA[49:0]}`. The wrapper therefore
sets both compatibility parameters explicitly:

```systemverilog
wppp_hint_snoop #(.LEGACY_HINT_FORMAT(1'b1)) ...
wppp_translation_stage #(.LEGACY_DIRECT_MODE(1'b1)) ...
```

This mode bypasses cache lookup, translation latency, page splitting, PA-side
range guarding, MSHR behavior, and cache flush. It exists solely so changes to
the production front end do not silently reinterpret old cases. Production
supports VA/count and feature-ID formats, exercised by the separate
ATC integration and directed test targets.

## Explicit Contracts

- Host-originated writes present AW and W together and both handshakes complete
  in the same clock cycle. The snoop captures only on the paired handshake.
  The WPPP-generated NCP path supports independent AW and W stalls.
  `RUN_INT_ATC_HELD_HINT` holds a cold write for 19 clocks and a warm
  write for 38 clocks. It checks two captures and four exact output lines.
  `RUN_ATC_HINT_ACCEPT` checks 400 transactions against an eight-slot
  reference queue, including identical requests, long stalls, unrelated
  pages, unpaired addresses, busy drops and reset during serialization.
  `RUN_INT_CSR64` also checks counters 96–104 across the clock boundary.
- The legacy test top uses eight direct-PA records. The production ATC
  tests use eight VA/count records by default or sixteen 32-bit IDs with
  [FID1 enabled](../docs/WPPP_ATC_CSR.md#merci-feature-ids).
- `RUN_INT_ATC_FEATURE_IDS` drives the CSR slave, tests byte enables and
  admission locking, then sends two eight-ID queries in one held write.
  The cold packet coalesces 17 fragments into two insertions. A warm
  replay checks all 64 read addresses and matching CPU lines, including
  a split row. Out-of-table IDs and a row ending above 2^48 count as
  invalid. The test wires settled CSR outputs directly to the decoder.
- `RUN_ATC_FEATURE_IDS` drives 256 packets at 17-cycle spacing, with a
  second write on each last busy slot. It checks all row lengths, the
  32-bit ID extremes, arithmetic carries, duplicates, zero padding, bad
  configurations, selector continuity, mode transitions and reset.
- WPPP database reads originate on the device side and reach the fake MC.
- WPPP NCP writes terminate in the host/CPU-side sinks and do not modify the
  fake-MC device-memory image.
- HPPB is inactive. Its AXI request ports are stubbed inactive, and the
  testbench treats any HPPB request activity as an error while WPPP runs. No
  HPPB page-table filter exists in the WPPP wrapper.

## Maintained Tests

| Test | Tier | What it proves |
| --- | --- | --- |
| `RUN_INT_HOST_RW` | Smoke | An ordinary paired host write/read passes through fake CXL IP, the wrapper, and fake MC without creating WPPP or HPPB traffic. |
| `RUN_INT_SINGLE_HINT` | Smoke | One four-cacheline hint causes four device DB reads and four matching CPU NCP writes on engine 0. |
| `RUN_INT_HINT_BATCH` | Focused | All eight packed legacy hints survive serialization, alternate across both engines, and copy 16 cachelines to the correct CPU sinks. |
| `RUN_INT_HOST_AND_HINT` | Focused | Ordinary host memory traffic completes while WPPP DB reads and NCP writes are active. |
| `RUN_INT_HPPB_INACTIVE` | Full | The dual-engine batch completes with zero HPPB request activity or interference. |
| `RUN_INT_DB_BACKPRESSURE` | Stress | Holds the first and final AR, disables new prefetch work during the final stall, and verifies stable delivery plus exact end-to-end copies. |
| `RUN_INT_NCP_BACKPRESSURE` | Stress | Independently holds NCP AW and W, checks stable payloads, holds BVALID low through the transfer while checking BREADY, and verifies exact CPU writes. |
| `RUN_INT_OUT_OF_ORDER` | Stress | Captures four requests from each engine, returns each channel in reverse ID order, and checks LUT-based address/data restoration. |
| `RUN_INT_HINT_SEQUENCE` | Stress | Checks an off-page write, sparse/zero slots, two safely separated hint lines, selector continuity, both engines, and exact copied data. |
| `RUN_INT_CSR64` | ATC | Prime counter state just below 2^32. Use actual W handshakes, rejected addresses, matched read errors and PFN overflows. Check BAR reads, byte masks, sticky errors, sum, CDC, read-only writes and reset. |
| `RUN_INT_ATC_FEATURE_IDS` | ATC | Configure CSRs 105–107, replay a two-query packet through the ATC and verify 32 lines on each engine. |
| `RUN_INT_ATC_VECTOR_STREAM` | ATC | Warm two 18-page spans, then decode 16 full packets of 17-line hints. Check 160 hits, zero drops, alternating packet selectors and 1,088 exact reads and pushes per port with one blocked sink. |
| `RUN_INT_ATC_COLD_HIT` | ATC | Uses the production 48/16 record: the first reference misses and is dropped, delayed service inserts one translation, and a repeated reference hits and completes exact fake-MC-to-CPU copies. |
| `RUN_INT_ATC_ENGINE_STALL` | ATC | Both sinks take W first and stall AW until both engines throttle R. After release, check 320 distinct cachelines per port and ten cold/warm pages. |
| `RUN_INT_ATC_CREDIT_PRESSURE` | ATC | Offer 512 warm lines per port with all replies delayed. Both ports stop at 480 while the endpoints remain ready. Submit 96 extra hints through the host, check the ingress drop counter, toggle engine enable and flush the ATC. Check each admitted address and pushed payload after replies resume. |
| `RUN_INT_ENGINE_FIFO_RESET` | ATC | Reset an engine with a pending read, a queued hint, and a queued push. Check the first fresh address, data, and handshake latency with both generated FIFOs. |

`wppp_atc_directed_tb` uses full production cache geometry, generated RAM/FIFO
models, the translation stage, hint snoop, and statistics CDC. It drives public
ports; hierarchical read-only observations confirm that requested corner cases
were reached. No internal cache/MSHR state is forced.

| Test | What it checks |
| --- | --- |
| `RUN_ATC_CAPACITY` | Each bank retains 16 pages spaced 128 MiB apart, checks the seventeenth victim, then flushes and remaps. |
| `RUN_ATC_VECTOR_SPLITS` | Every starting line in every bank for 9- and 17-line vectors, including wrap from bank 3 to bank 0 and all four hit/miss combinations. |
| `RUN_ATC_BANK_STREAM` | Consecutive same-set fills, alternating same-bank sets, independent replacement wrap and forwarding, duplicate-tag priority, and back-to-back alternating bank results with a bubble. |
| `RUN_ATC_HIT_LATENCY` | Accepted warm lookup to engine transfer at the configured N+8 or N+9 edge for every bank and engine, with flush cancellation at each age. |
| `RUN_ATC_TIMER_REUSE` | Simultaneous old-miss completion/new-miss allocation, eventual fill and MSHR release, and exact 440-cycle request / 441-cycle RAM-commit latency. |
| `RUN_ATC_READY_RACE` | Ready withdrawn at the transfer edge; no unaccepted enqueue pulse and exactly one eventual accepted fragment. |
| `RUN_ATC_FILL_PHASES` | Sweep lookup timing around a due fill, including a request already in the RAM pipeline. Require exactly one unique admission/insertion and an eventual hit. |
| `RUN_ATC_PAGES` | One-, two-, and three-page hints, selector retention, mixed hit/miss continuation, and fill/lookup overlap. |
| `RUN_ATC_MIN_LATENCY` | A one-slot timer accepts four distinct mappings at a one-cycle service delay and returns each translated address on a warm lookup. |
| `RUN_ATC_MSHR` | Same-VPN coalescing, eight-way hashed-set saturation, counted rejection, reuse of a way freed during an outstanding lookup, and flush between reservation and payload write. |
| `RUN_ATC_REPLACEMENT` | Nine competing tags in one eight-way set, round-robin eviction/reinsertion, separate bank and high VA-tag bits. |
| `RUN_ATC_RANGE` | Full-page exact fit, one-byte-short rejection at a page end, zero/overflow windows, invalid offset, malformed VA, and the 2^48 endpoint. |
| `RUN_ATC_FLUSH` | Pending misses in timer slots above 255, arriving hints during sweep, blocked/queued fragments, cancellation accounting, flush at timer read-ahead and at expiry, and subsequent cache miss. |
| `RUN_ATC_PRESSURE` | Selected-engine backpressure, 32-entry decoded FIFO overflow/drop counts, ordered recovery, and independent other-engine readiness. |
| `RUN_ATC_STATS_CDC` | Held multiword snapshots across unrelated clocks, bit/word coherence, and actual hit/miss/fill counters. |
| `RUN_ATC_FEATURE_IDS` | Check all 16 row sizes, two-query layout, bounds, arithmetic, mode changes, busy drops and reset. |
| `RUN_ATC_HINT_ABI` | Paper field order, zero-address slots, maximum count, unaligned/zero-count rejection, overlapping/off-page writes, and explicit packed-format compatibility. |
| `RUN_ATC_MAX_HINT` | Unaligned 65,535-line hint spanning 1,025 pages: all 1,025 due edges and VPN/PPN pairs across wheel wrap, then exact translated fragments on repeat. |

Timer-admission drops are currently unreachable during normal processing:
the cache accepts every due insertion outside flush, making its slot reusable.
The suite verifies simultaneous reuse instead of forcing an impossible stall.
Tests establish digital CDC behavior, not physical metastability/MTBF.

The request stage now transfers each FIFO head into an active-hint register.
One-cacheline hints and final cachelines therefore remain owned by the request
stage until their AR handshakes, including while enable is deasserted after a
stalled request has already been presented.

## Commands and Evidence

Run from the repository root through Slurm on SPR5:

```bash
tools/run_spr5.sh simulation sim-integration-smoke
tools/run_spr5.sh simulation sim-integration-atc
tools/run_spr5.sh simulation sim-atc-directed
tools/run_spr5.sh simulation sim-shared480
tools/run_spr5.sh simulation sim-validate
```

Inside an existing appropriately sized Slurm allocation, equivalent targets are:

```bash
make -C wppp_integration_sim sim-full JOBS=4 WORKFLOW_NOTIFY=0
make -C wppp_integration_sim sim \
  SIM_PLUSARGS='+RUN_INT_SINGLE_HINT +WPPP_INT_TRACE' \
  WORKFLOW_NOTIFY=0
```

Tier targets compile once, schedule cases in parallel, require the exact
`WPPP_TEST_PASS: <test>` marker, reject integration/Questa error markers,
compress passing transcripts, rerun failures verbosely, and write `plan.json`,
per-test results, and `summary.json` beneath `wppp_integration_sim/logs/`.
They send one best-effort aggregate start and finish/error ping by default;
set `WORKFLOW_NOTIFY=0` for a silent local run.

## Natural Next Cases

The next useful extensions at this same wrapping level are:

1. randomized translated traffic with concurrent engine stalls and repeated
   reset/flush, extending the directed production-geometry cases;
2. error-response injection once the expected WPPP policy for RRESP/BRESP is
   specified;
3. an optional deeper hint-line ingress queue if the measured whole-line drop
   rate is too high. The current drop-on-busy policy is explicit and tested.

Activating HPPB, modeling migration updates concurrently, or checking the CXL
protocol itself requires a broader wrapper and is intentionally outside this
suite.
