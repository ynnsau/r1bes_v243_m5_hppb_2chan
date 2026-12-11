# Concurrent cacheline push and hot-page migration

## Current behavior

HPPB reserves one of 256 FIFO slots each time its AXI read address is accepted. The slot stays reserved while the reply is in flight and while the returned line waits in the FIFO. An accepted write address moves the line to the W data register and frees the slot. A read and dequeue on the same edge leave the reservation count unchanged. A common AXI reset clears the reservations and cancels fabric transactions. HPPB drains any old data in its resetless FIFO before issuing reads for the next migration. [Migration RTL](../../hardware_test_design/common/hot_page_push/hot_page_push.sv)

Each arbiter keeps the selected AR or AW owner through a stall. New requests use the existing port 0 priority. W follows the owner of the accepted AW until its single beat transfers. The R and B channels select their READY independently from the corresponding response ID. The final CXL merge buffers one selected address so its W owner can transfer even while external AWREADY is low. Continuous higher-priority requests can still delay a new lower-priority grant. [Mux RTL](../../hardware_test_design/common/axi_arbiter/axi_arbiter.sv)

## Historical observations on SPR5

| RTL used by Questa | HPPB alone | HPPB with WPPP under the same always-ready policy |
| --- | --- | --- |
| `942641f`, the original WPPP + HPPB Signal Tap debug revision | All 320 lines copied | All 240 WPPP pushes completed. The HPPB FIFO reported overflow. 314 HPPB reads returned, 31 writes completed, and the migration completion count stayed zero. |
| `b4784c1`, the parent of the first ATC commit `0b4f133` | All 320 lines copied | All 240 pushes completed. 315 HPPB reads returned, 32 writes completed and the migration completion count stayed zero. |
| `9d2ac61`, six-cycle ATC branch with the test attached at the engine boundary | All 320 lines copied | Same counts as `b4784c1`. |

At the original debug revision WPPP won 111 write-address grants while HPPB was offering a write. At cycle 560 the generated HPPB FIFO was already full when read response 287 arrived. The model warned of overflow even with a simultaneous dequeue. It makes its output unknown after overflow. All accepted reads returned and the scoreboard observed another 512 cycles without an AXI transfer. The exact counts after overflow describe the vendor model. A board trace would be needed to attribute the historical incident. [Mixed-run transcript](logs/debug_942641f_repro/RUN_MUX_READY_BOTH.vsim.log)

The old HPPB checked FIFO full and outstanding reads independently. It stopped counting a read when R arrived, while the returned line still needed a FIFO slot. With AW held off and five pages offered, HPPB accepted a 257th return into the full FIFO even with WPPP idle. [HPPB read admission and enqueue](../../hardware_test_design/common/hot_page_push/hot_page_push.sv) · [Generated FIFO configuration](../../hardware_test_design/common/ip/fifo/fifo_hppb.ip)

A simulation-only trial against `b4784c1` reserved FIFO capacity on AR acceptance and released it when the write side dequeued a line on an accepted AW. With arbitration identical, the trial copied all 320 migration lines and all 240 WPPP lines in the always-ready workload. It also drained both externally stalled-write cases. This gives a bounded regression for the first fix. [Trial results](logs/pre_atc_credit_trial/summary.json) · [Trial RTL diff](b4784c1-credit-trial.patch)

The original debug build also predates the WPPP final-cacheline dequeue fix in `b4784c1`. The FIFO and mux defects reproduce after that fix as well. [Historical WPPP AR issue](../../BUG.md#wppp-ar-dequeue-001-final-hint-can-dequeue-before-ar-handshake)

In a separate single-page test on `942641f`, the mux changed a stalled HPPB read from address `0x100100`, ID `c04`, to WPPP address `0x300000`, ID `000`. It also changed the stalled AW. Both engines eventually drained in that case. A controlled leaf that withheld RREADY or BREADY lost its response because the mux tied both signals high. The original capture and historical replay instructions are in Git commit `13e34f2`.

## Running the regression

From this worktree with the project IP restored, run

```bash
tools/run_spr5.sh simulation sim-axi-contention
```

The 14 `sim-axi-controls` cases and seven `sim-axi-repro` cases require a functional PASS. Both targets are part of `sim-validate`. A failure, timeout or missing PASS marker fails validation.

| Cases | Required behavior |
| --- | --- |
| `RUN_MUX_READY_BOTH`, `RUN_MUX_READY_HPPB_ONLY` | All 320 migration lines reach their destinations with memory always ready. The mixed test also requires all 240 cacheline pushes and observed write contention. |
| `RUN_MUX_ENGINES`, `RUN_MUX_AR_STALL`, `RUN_MUX_AW_STALL` | Both engines overlap while memory stalls. Address, ID and user bits hold through acceptance on AR and AW. All 64 migration lines and 32 cacheline pushes drain. |
| `RUN_MUX_FIFO_CREDIT`, `RUN_MUX_FIFO_CREDIT_ALONE` | Hold writes off, delay read replies, then stream them back. The FIFO must stay within capacity with WPPP active and idle. |
| `RUN_MUX_CREDIT_BOUNDARY` | Accept 256 reads, return every line, hold off AW and confirm the FIFO is full. Change the AW user CSR during a stall and verify its old value on the pending transfer and its new value on the next. Accept one AW with W still blocked and require exactly one additional read. Then drain all 320 lines. |
| `RUN_MUX_CXL_READ_CREDITS` | Fill the shared 480-read window with all three clients. Stall an error reply at full, hold AR under a competing offer, accept AR and R together, drain out of order and reset at full. The scoreboard checks handshakes and routing on each side of the final merge. |
| `RUN_MUX_FIFO_RESET` | Apply a one-clock common reset with data queued, reads outstanding and AW stalled. Submit fresh page pairs on the first cycle out of reset. Verify the new destinations and every byte. |
| `RUN_MUX_REPEAT_BATCH` | Finish a full five-page batch, immediately submit a second migration without reset, and reuse the IDs of two pages with new addresses and data. Both completion counts must advance. |
| `RUN_MUX_RANDOM_1`, `RUN_MUX_RANDOM_2`, `RUN_MUX_RANDOM_3` | Each fixed seed drives all 16 HPPB slots (1,024 lines) and 97 WPPP lines with independent channel stalls and out-of-order R and B. Require full credit occupancy, simultaneous reserve/release and reordered returns for both engines. |
| `RUN_MUX_RESPONSE_ROUTING`, `RUN_MUX_RESPONSE_R_STALL`, `RUN_MUX_RESPONSE_B_STALL` | Three leaves reuse the same local ID. Reversed-order replies must reach the selected leaf exactly once, including after it withholds READY. |
| `RUN_MUX_REQUEST_NESTED` | Introduce all three contenders after HPPB has been presented. Release AR ahead of AW, then stall W for each owner. Verify payload and exclusive handshakes through both arbiters. |
| `RUN_MUX_REQUEST_RESET` | Reset while AR/AW are stalled and again with W pending. A fresh owner must complete a read and a write after each reset. |
| `RUN_MUX_CXL_WRITE_PAIR` | Contend at the final CXL merge with an AW-first HPPB client and a WPPP client. Check both handshake orders, full data and strobes, nested address tags, and reset after W. |
| `RUN_MUX_RESPONSE_SPLIT` | R and B target different leaves concurrently. Rotate the blocked client, change unrelated READY signals, exercise local IDs zero through `3ff`, and transfer back-to-back replies. |

The bench connects the production engines and two production arbiters directly on one CXL port. Its memory model generates 512-bit data from each accepted read address. The scoreboard checks source and destination addresses, IDs, data, byte enables, handshakes and completion counts. The HPPB FIFO is the generated project IP. Tests enter at physical hints and migration page pairs; simulation scope ends at the AXI port.

To replay the pre-fix expected-failure suite, use its harness from commit `13e34f2` in a separate worktree. Its README describes how to supply original hardware sources through `MUX_RTL_ROOT` and prepare historical IP. The maintained full gate always selects RTL from its own worktree.
