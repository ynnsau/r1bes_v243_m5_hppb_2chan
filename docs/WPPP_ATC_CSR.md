# WPPP Address-Translation Cache CSR Reference

This document is the software-visible register contract for the 2 GiB WPPP
address-translation cache (ATC). The CSR block runs at 125 MHz and the ATC
runs at 400 MHz.

In the table, **Input** means software supplies configuration or a control
event to the ATC. **Output** means software reads state produced by the ATC.
Register indices are `address[21:3]`; byte offsets are relative to the CSR
window.

## Register Map

| Index | Byte offset | Name | Direction / access | Purpose |
| ---: | ---: | --- | --- | --- |
| 7 | `0x038` | `HPFN_OVERFLOW_COUNT` | Output, RO | Full 64-bit PFN buffer overflow count. CSR 6 keeps the low 16 bits at [63:48] and the write index at [41:32]. |
| 62 | `0x1f0` | `PREFETCH_ABORT_COUNT` | Output, RO | Sum of both engines’ rejected fragment remainders and matched error responses. |
| 63 | `0x1f8` | `PREFETCH_OK_COUNT` | Output, RO | Sum of both engines’ accepted W beats. Successful completion on B is separate. |
| 66 | `0x210` | `WPPP_ATC_TRANSLATION_OFFSET` | Input, RW | Constant byte offset used as `PA = VA - offset`. Bits `[51:0]` are used; bits `[63:52]` must be zero and bits `[11:0]` must be zero for 4 KiB alignment. Software must keep the value stable while WPPP is active and flush the ATC after changing it. |
| 67 | `0x218` | `WPPP_ATC_FLUSH` | Input, write-one event | Writing one to bit 0, with byte lane 0 enabled, requests a full ATC flush. The register reads as zero. One request toggles the CSR-domain event bit; do not issue another request until the current flush completes. |
| 68 | `0x220` | `WPPP_ATC_STATUS` | Output, RO | ATC readiness, flush state, and live MSHR occupancy; see the field table below. |
| 69 | `0x228` | `WPPP_ATC_HIT_COUNT` | Output, RO | Number of page-fragment lookups that hit. |
| 70 | `0x230` | `WPPP_ATC_MISS_COUNT` | Output, RO | Number of page-fragment lookups that miss. Every miss is counted, including coalesced and dropped misses. |
| 71 | `0x238` | `WPPP_ATC_COALESCED_MISS_COUNT` | Output, RO | Misses matching the same VPN in an MSHR or an accepted fill awaiting RAM commit. They are dropped and share that insertion. |
| 72 | `0x240` | `WPPP_ATC_UNIQUE_MISS_COUNT` | Output, RO | Misses that successfully allocated a new MSHR and timer slot. |
| 73 | `0x248` | `WPPP_ATC_INSERTION_COUNT` | Output, RO | Translation-cache writes that committed after modeled translation service. |
| 74 | `0x250` | `WPPP_ATC_PA_REJECT_COUNT` | Output, RO | Fragments rejected by the PA guard, plus translations rejected for an unaligned/overwide offset or subtraction underflow. |
| 75 | `0x258` | `WPPP_ATC_INVALID_HINT_COUNT` | Output, RO | Malformed hints: unaligned/out-of-width VA, zero count for a nonzero address, or a range extending above 2^48. In FID1 mode also counts nonzero IDs with invalid configuration or outside the table bound. |
| 76 | `0x260` | `WPPP_ATC_DECODED_FIFO_DROP_COUNT` | Output, RO | Valid decoded hint records dropped because the 32-entry ATC ingress FIFO could not accept them. |
| 77 | `0x268` | `WPPP_ATC_MSHR_ADMISSION_DROP_COUNT` | Output, RO | Unique misses dropped because all eight MSHR ways in the selected hashed set were occupied. |
| 78 | `0x270` | `WPPP_ATC_TIMER_DROP_COUNT` | Output, RO | Unique misses dropped because the selected translation timer slot could not be reused. Production service delay is 440 cycles. |
| 79 | `0x278` | `WPPP_ATC_FLUSH_HINT_DROP_COUNT` | Output, RO | Queued, active, or newly arriving pre-WPPP hint records discarded by a CSR flush. |
| 80 | `0x280` | `WPPP_ATC_MSHR_FLUSH_CANCEL_COUNT` | Output, RO | In-flight unique translations canceled by a CSR flush. |
| 81 | `0x288` | `WPPP_ATC_DECODED_FIFO_FULL_CYCLES` | Output, RO | 400 MHz cycles during which the decoded-hint FIFO reported full. |
| 82 | `0x290` | `WPPP_ATC_TIMER_FULL_CYCLES` | Output, RO | 400 MHz cycles during which the current timer-wheel slot was occupied and could not be released. |
| 83 | `0x298` | `WPPP_ATC_DECODED_FIFO_FULL_EPISODES` | Output, RO | Transitions into the decoded-FIFO-full condition. |
| 84 | `0x2a0` | `WPPP_ATC_TIMER_FULL_EPISODES` | Output, RO | Transitions into the timer-slot-full condition. |
| 85 | `0x2a8` | `WPPP_ATC_MSHR_OCCUPANCY` | Output, RO | Packed current MSHR occupancy and lifetime high-water mark; see the field table below. |
| 86 | `0x2b0` | `WPPP_HINT_LINE_DROP_COUNT` | Output, RO | Matching AWVALID cycles while the snoop is occupied, including stalled cycles. Use CSR 97 for accepted packet drops. |
| 87 | `0x2b8` | `WPPP_ENGINE0_FIFO_DROP_COUNT` | Output, RO | Translated fragments rejected at WPPP engine 0's ingress FIFO. Under the ready/valid integration this should remain zero. |
| 88 | `0x2c0` | `WPPP_ENGINE1_FIFO_DROP_COUNT` | Output, RO | Translated fragments rejected at WPPP engine 1's ingress FIFO. Under the ready/valid integration this should remain zero. |
| 89 | `0x2c8` | `WPPP_HINT_LINE_FULL_CYCLES` | Output, RO | 400 MHz cycles for which the one-line hint snoop buffer was occupied. |
| 90 | `0x2d0` | `WPPP_ENGINE0_FIFO_FULL_CYCLES` | Output, RO | 400 MHz cycles for which engine 0's ingress FIFO reported full. |
| 91 | `0x2d8` | `WPPP_ENGINE1_FIFO_FULL_CYCLES` | Output, RO | 400 MHz cycles for which engine 1's ingress FIFO reported full. |
| 92 | `0x2e0` | `WPPP_HINT_LINE_FULL_EPISODES` | Output, RO | Captured packets that entered the one-line snoop buffer. |
| 93 | `0x2e8` | `WPPP_ENGINE0_FIFO_FULL_EPISODES` | Output, RO | Transitions into engine 0 FIFO full. |
| 94 | `0x2f0` | `WPPP_ENGINE1_FIFO_FULL_EPISODES` | Output, RO | Transitions into engine 1 FIFO full. |
| 95 | `0x2f8` | `WPPP_DIAGNOSTICS` | Output, RO | Image configuration, sampled shared read credits in use, and sticky faults. |
| 96 | `0x300` | `WPPP_HINT_ACCEPTED` | Output, RO | Hint-page packets transferred on both AW and W, including busy drops. |
| 97 | `0x308` | `WPPP_HINT_BUSY_DROPS` | Output, RO | Accepted hint packets discarded while the unpacker was occupied. |
| 98 | `0x310` | `PORT0_W_TRANSFERS` | Output, RO | Port 0 physical W handshakes. |
| 99 | `0x318` | `PORT0_W_STALL_CYCLES` | Output, RO | Port 0 WVALID with WREADY low. |
| 100 | `0x320` | `PORT0_W_UNUSED_READY` | Output, RO | Port 0 WREADY with no physical WVALID while WPPP offers data. |
| 101 | `0x328` | `PORT1_W_TRANSFERS` | Output, RO | Port 1 physical W handshakes. |
| 102 | `0x330` | `PORT1_W_STALL_CYCLES` | Output, RO | Port 1 WVALID with WREADY low. |
| 103 | `0x338` | `PORT1_W_UNUSED_READY` | Output, RO | Port 1 WREADY with no physical WVALID while WPPP offers data. |
| 104 | `0x340` | `WPPP_HINT_UNPAIRED_AW` | Output, RO | Accepted hint-page AW without a same-cycle W transfer. Expected zero. |
| 105 | `0x348` | `WPPP_FEATURE_MODE` | RW bit 0 | Read-only signature `0x46494431` (FID1) in bits 63–32. Bit 0 selects 16 feature IDs when set. Reset selects eight VA/count records. Bits 31–1 read zero. |
| 106 | `0x350` | `WPPP_FEATURE_BASE` | RW | Unsigned, nonzero, cacheline-aligned 48-bit **virtual** address of embedding row zero. Upper bits must be zero. |
| 107 | `0x358` | `WPPP_FEATURE_ROW` | RW | Bits 63–32 hold the largest valid ID inclusive. Bits 31–0 hold both row stride and push length in 64-byte lines, any integer from 1 through 16. Both fields reset to zero. |

## MERCI feature IDs

The 64-byte write carries sixteen little-endian unsigned 32-bit IDs. Slot
`i` is `WDATA[32*i +: 32]`. The MERCI sender layout puts up to eight samples
from query A in slots 0–7 and up to eight from query B in slots 8–15. Zero
pads each half independently, including a missing last query. Keep the
original eight strided samples per query. This changes the number of stores
to `ceil(queries / 2)` per worker per pass. Duplicate IDs remain separate
hints. Hardware consumes slots independently and has no query state.

This C++17 reference packs one pair for the existing 64-byte doorbell
store on a little-endian host. Use a zero-length second query for an odd
tail. Each query points to its own validated feature list.

```cpp
#include <cstddef>
#include <cstdint>

struct alignas(64) FeaturePacket { std::uint32_t id[16]; };
static_assert(sizeof(FeaturePacket) == 64);

inline FeaturePacket pack_pair(const int *a, std::size_t na,
                               const int *b, std::size_t nb) {
    FeaturePacket packet{};
    auto sample = [&](const int *ids, std::size_t n, std::size_t start) {
        const auto stride = n < 8 ? 1 : n / 8;
        for (std::size_t i = 0; i < 8 && i < n; ++i)
            packet.id[start + i] = std::uint32_t(ids[i * stride]);
    };
    sample(a, na, 0);
    sample(b, nb, 8);
    return packet;
}
```

With a four-query lead, prime pairs (0,1) and (2,3) within each worker.
At the start of query 0 send (4,5), at query 2 send (6,7), and continue
every other query relative to the worker’s first query. Skip pairs past
the worker’s end. The effective steady-state leads are four and five.

For example, with row zero at `0x2000_0040`, maximum ID 100 and four lines per
row, program CSR 106 to `0x2000_0040` and CSR 107 to `0x0000_0064_0000_0004`.
ID 3 becomes a four-line hint at `0x2000_0340`. If CSR 66 is `0x1000_0000`,
its first translated PA is `0x1000_0340`. The table base can be inside the
mapped allocation. CSR 66 describes the mapping of the whole allocation.

```text
VA = CSR106 + uint64(id) * lines * 64
PA = VA - CSR66
```

ID zero consumes a slot silently. A nonzero ID above the limit, invalid
configuration or VA range crossing 2^48 increments CSR 75 and produces no
lookup. A zero limit therefore rejects every nonzero ID. Software must
allocate rows 0 through max ID and set the bound to the actual table size.
The usual page split, miss policy and translated PA guard still apply.

The decoder accepts one packet at edge N, extracts slots at N+1 through
N+16, and can accept another ID packet at N+17. The four registered stages
select an ID, multiply its halves by the row size, combine them and add the
base. With no padding the ATC input samples the rows at N+5 through N+20.
The warm N+9 interval starts at **cache lookup acceptance**. FIFO waiting,
decoding and splitting precede that interval. After draining ID-only traffic
expect `Δ89 = 16 × Δ92`. With VA/count packets the multiplier is eight.
A busy drop can lose both queries’ hints. Check CSR 97 and the
downstream record drops in CSR 76 separately.

## Build A bandwidth checks

The host memory bridge couples AW and W on a shared ready signal. The
passive channel-0 snooper requires both handshakes on the same clock to
accept a packet. A matching AW handshake without a W handshake increments
104 and contributes no packet. The last lane occupies the buffer through its final clock. An accepted write while busy drops as a whole packet.

Take differences of settled 64-bit readings before and after the workload.
After the input and write queues drain, wait for the counters to stabilize
across several snapshots. Check that `Δ96 = Δ92 + Δ97` and `Δ104 = 0`.
For an exact-count sender also compare Δ96 to the host packet total. CSR 76
counts individual decoded hint drops downstream of the packet buffer.

The W monitors sample the shared physical ports. The queued condition is
the corresponding WPPP NCP WVALID at the input of the final merge. The
monitors register each event for one cycle before incrementing. With no
HPPB or address-list writes, expect `Δ98 + Δ101 = Δ63` after drain. Stalls
measure endpoint backpressure. Unused READY counts opportunities to study
in arbitration, including cycles when the address is still pending.
Successful W beats do not establish B completion or CPU cache residency.

The CSR 95 layout remains version 1. Identify Build A using the fit receipt
before accessing 96–104. The earlier 2 GiB N+9 image has only 96 registers.

## CSR 95 diagnostics

Wait for a snapshot after reset. Interpret this format only if bits [63:40] are
`0x575001`. A quiet N+8 image reads `0x5750010248000000`. A quiet N+9 image
reads `0x5750010249000000`. The identifier describes the configuration.
Use the archived commit and bitstream hash to identify the exact fit.

| Bits | Meaning |
| --- | --- |
| 63:48 | Magic `0x5750` |
| 47:40 | Diagnostic format version 1 |
| 39:32 | Coverage in GiB, currently 2 |
| 31:28 | Number of banks, currently 4 |
| 27:24 | Warm hit cycles from accepted lookup to ready engine |
| 23, 22 | Sticky credit fault, port 1 then port 0 |
| 21, 20 | Sticky WPPP return without a live ID, port 1 then port 0 |
| 19:10 | Port 1 outstanding reads, normally 0–480 |
| 9:0 | Port 0 outstanding reads, normally 0–480 |

The outstanding counts include WPPP, HPPB and address-list reads at the
physical port. A count of 480 means the port is applying backpressure.
A credit fault records an over-limit count or a response retired at zero
without a simultaneous issue. An unmatched reply is checked at the WPPP
engine after routing. Both faults persist until the AXI reset. A cache flush
keeps them. A reply that never returns may leave outstanding reads with both
flags clear. Stop traffic, allow writes to drain and compare repeated samples
with CSRs 62, 63 and 86–88. The read count alone cannot prove write completion.

## Status Fields

`WPPP_ATC_STATUS` at index 68 has the following fields:

| Bits | Name | Meaning |
| ---: | --- | --- |
| 0 | `ready` | One when no cache sweep is active and lookups may proceed. |
| 1 | `flush_busy` | One while the 16,384-row POR or CSR sweep is active. |
| 2 | `flush_complete` | Set when the most recent sweep completes; cleared when the next flush request reaches the ATC. |
| 16:8 | `mshr_occupancy` | Current number of valid MSHR entries, 0 through 256. |
| 32:24 | `mshr_high_water` | Highest MSHR occupancy observed since power-on reset. |
| all others | Reserved | Read as zero in the current implementation. |

`WPPP_ATC_MSHR_OCCUPANCY` at index 85 contains the same occupancy information
inside the coherent statistics snapshot:

| Bits | Name | Meaning |
| ---: | --- | --- |
| 8:0 | `mshr_occupancy` | Snapshot of current MSHR occupancy. |
| 40:32 | `mshr_high_water` | Snapshot of the lifetime high-water mark. |
| all others | Reserved | Zero. |

## Counter and Clock-Domain Semantics

- All counters are unsigned 64-bit values and wrap modulo 2^64. They clear
  only on the corresponding power-on reset; an ATC flush never clears them.
- CSRs 62, 63 and 69 through 104 share one source snapshot. The two engines
  now count independently at 64 bits. The CSR domain adds the sampled port
  values modulo 2^64. Read each register as one 64-bit word and subtract
  modulo 2^64 for these images. Older images can wrap at each 32-bit source.
  Multiple software reads may span snapshots. Sampling occurs every 64 fast-clock
  cycles when the previous request has been acknowledged. At 400 MHz, a new
  source snapshot is attempted every 160 ns. CSR visibility also includes the
  request/acknowledge clock-domain crossing, so software must not treat these
  registers as cycle-current values.
- CSR 68 is a separately synchronized live status bus, not part of the
  coherent counter snapshot. Software should poll stable level fields rather
  than infer an exact fast-clock transition time.
- CSR 66 crosses to the fast domain through a three-stage bit synchronizer.
  The design assumes this rarely changed multi-bit value is held stable;
  software must not update it during active translation traffic.

## Related Existing CSRs

The ATC consumes these established WPPP/project registers; they were not added
as part of the ATC range:

| Index | Name | Relationship to the ATC |
| ---: | --- | --- |
| 10 | `CXL_START_PA` | Start of the permitted translated-PA push range. |
| 16 | `CSR_ADDR_UB` | Size of that range. The guard accepts the half-open interval `[CXL_START_PA, CXL_START_PA + CSR_ADDR_UB)`. |
| 60 | `PREFETCH_INTERVAL` | Bit 31 enables WPPP hint admission. |
| 64 | `HINT_MECH_ADDR` | Identifies the 4 KiB host hint page. |

## Programming Sequence

1. Clear `PREFETCH_INTERVAL[31]` so new hints are not admitted. Serialize
   software access to the flush control and wait, with a bounded timeout, for
   any POR/previous sweep to reach `flush_busy == 0`, `ready == 1`, and
   `flush_complete == 1` before issuing a new request.
2. Program `CXL_START_PA`, `CSR_ADDR_UB`, and the page-aligned
   `WPPP_ATC_TRANSLATION_OFFSET`. On a confirmed FID1 image, read the
   signature in CSR 105, write CSR 106 and CSR 107, then write CSR 105 bit 0
   last. Read back all three before the flush. For VA/count, write zero to
   CSR 105 and check bit 0. Writes to CSRs 105–107 are ignored while
   admission is enabled. Stop senders and drain earlier work before switching
   formats or changing mappings. Keep these settings stable across the
   clock crossing, flush and workload. CSR 95 alone cannot identify FID1.
3. Write one to `WPPP_ATC_FLUSH[0]`.
4. With a bounded timeout, observe acknowledgement of this request:
   `flush_busy == 1` or `flush_complete == 0` after the write. Serialize flush
   requests so the observed transition cannot belong to another requester.
   A preexisting `flush_complete == 1` does not acknowledge the new write;
   the request takes time to cross into the ATC clock domain.
5. After that acknowledgement, poll with a bounded timeout until
   `flush_busy == 0`, `ready == 1`, and `flush_complete == 1`.
6. Set `PREFETCH_INTERVAL[31]` only after the acknowledged sweep completes.

If polling misses both the busy interval and completion-clear interval, the
returned idle/complete level cannot distinguish the old sweep from the new
one. Treat this as an unacknowledged/unknown outcome and leave admission
disabled; a delay or a stale high completion level is not proof of acceptance.
The present CSR has no request/completion sequence number. Robust software
that may stop polling for longer than the sweep needs a future tagged
completion interface (or another independently verified acknowledgement), not
an assumption that the final level refers to its write. Timeout handling must
preserve this distinction.

The POR sweep also holds `ready` low for 16,384 fast-clock cycles, approximately
40.96 microseconds at 400 MHz. A flush discards pre-WPPP queued and active
fragments and cancels translations in flight. Fragments already accepted by a
WPPP engine FIFO continue normally.

## Emulator Software Contract

The reset-default command is eight 64-bit words in a 64-byte line. Each word is
`(va << 16) | count`, where VA is an unsigned 48-bit, 64-byte-aligned address
and count is 1 through 65,535. Address zero marks an unused word. The maximum
hint is 4 MiB minus 64 bytes; zero count does not encode 4 MiB. The exclusive
end of a hint must not exceed 2^48. This matches the draft's Code 1 field order
without relying on implementation-defined C bitfields.

Translation is a single global, page-aligned, nonnegative offset. Each target
mapping must satisfy `PA = VA - offset`; this is not a host page-table walker
or PCIe ATS implementation. The modeled miss service is 440 cycles (1.1 us at
400 MHz) before cache insertion acceptance, followed by one RAM-write cycle.
The missed page fragment is dropped; future hints may hit the filled entry.

Each physical CXL port accepts up to 480 device reads awaiting an AXI response.
WPPP, HPPB and the address-list reader share this limit. Each accepted response,
including an error, frees one credit. At the limit an active warm hint keeps its
next cacheline until read issue resumes. The engine throttles replies at 252 used
push-write slots. During sustained pressure, CSR 76 counts new decoded hints
dropped at the 32-entry input FIFO and CSR 97 counts whole host hint lines
dropped by the occupied unpacker. See the [credit-pressure regression](../wppp_integration_sim/README.md).

The hint region remains one 4 KiB page and no process ID is carried. Regions
must stay read-only with unchanged mappings while any downstream read/push is
outstanding. Disabling hints and flushing the ATC does not acknowledge an
end-to-end drain. The draft's PASID/ATS and OS revocation protocol remain
outside this emulator.
