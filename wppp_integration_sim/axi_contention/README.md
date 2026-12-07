# Concurrent cacheline push and hot-page migration

The pre-ATC design can stop making migration progress while cacheline pushes finish. The clearest reproducer uses a five-page migration, a 240-cacheline WPPP hint, and a memory endpoint that keeps ARREADY, AWREADY and WREADY high on every traffic cycle.

## Observations on SPR5

| RTL used by Questa | HPPB alone | HPPB with WPPP under the same always-ready policy |
| --- | --- | --- |
| `942641f`, the original WPPP + HPPB Signal Tap debug revision | All 320 lines copied | All 240 WPPP pushes completed. The HPPB FIFO reported overflow. 314 HPPB reads returned, 31 writes completed, and the migration completion count stayed zero. |
| `b4784c1`, the parent of the first ATC commit `0b4f133` | All 320 lines copied | All 240 pushes completed. 315 HPPB reads returned, 32 writes completed and the migration completion count stayed zero. |
| `9d2ac61`, six-cycle ATC branch with the test attached at the engine boundary | All 320 lines copied | Same counts as `b4784c1`. |

At the original debug revision WPPP won 111 write-address grants while HPPB was offering a write. At cycle 560 the generated HPPB FIFO was already full when read response 287 arrived. The model warned of overflow even with a simultaneous dequeue. It makes its output unknown after overflow. All accepted reads returned and the scoreboard observed another 512 cycles without an AXI transfer. The exact counts after overflow describe the vendor model. A board trace would be needed to attribute the historical incident. [Mixed-run transcript](logs/debug_942641f_repro/RUN_MUX_READY_BOTH.vsim.log)

HPPB tests FIFO full and outstanding reads independently before issuing AR. The outstanding counter releases a slot as soon as R arrives, even though that cacheline still needs FIFO space until the write side takes it. HPPB keeps RREADY high. With AW held off and five pages offered, the stalled-write cases isolate the problem further. The 257th return is accepted into a full, 256-entry FIFO with no simultaneous dequeue, even with WPPP idle. [HPPB read admission and enqueue](../../hardware_test_design/common/hot_page_push/hot_page_push.sv) · [Generated FIFO configuration](../../hardware_test_design/common/ip/fifo/fifo_hppb.ip)

A simulation-only trial against `b4784c1` reserved FIFO capacity on AR acceptance and released it when the write side dequeued a line on an accepted AW. With arbitration identical, the trial copied all 320 migration lines and all 240 WPPP lines in the always-ready workload. It also drained both externally stalled-write cases. This gives a bounded regression for the first fix. [Trial results](logs/pre_atc_credit_trial/summary.json) · [Trial RTL diff](b4784c1-credit-trial.patch)

The original debug build also predates the WPPP final-cacheline dequeue fix in `b4784c1`. The FIFO and mux defects reproduce after that fix as well. [Historical WPPP AR issue](../../BUG.md#wppp-ar-dequeue-001-final-hint-can-dequeue-before-ar-handshake)

## Two independent mux behaviors

- **AR and AW can change under stall.** If HPPB is presented with VALID high and READY low, a newly valid WPPP request immediately takes over. Both leaf requests are stable. In the original debug RTL the read changed from address `0x100100`, ID `c04`, to `0x300000`, ID `000`, at cycle 14. The write changed from address `0x200000`, ID `c00`, to the WPPP address and ID at cycle 90. The single-page scoreboard still received every line after READY rose. A grant held from first presentation through handshake, or an elastic output stage, would enforce address stability. [Arbitration RTL](../../hardware_test_design/common/axi_arbiter/axi_arbiter.sv)
- **R and B ignore leaf backpressure.** Each mux always asserts RREADY and BREADY. When a synthetic HPPB leaf withheld its ready, the fabric accepted one response and the leaf received zero, including after it reasserted ready. With ready leaves, three clients with the same local ID `035` correctly received reversed-order replies to wire IDs `035`, `835`, and `c35`. Today's WPPP and HPPB data engines tie their response ready high. A future stallable client requires tagged READY propagation or response buffering. [Response tests](mux_response_tb.sv)

## Running the cases

From the worktree root on SPR5, with the project's HPPB FIFO child HDL restored, run

```bash
tools/run_spr5.sh simulation sim-axi-contention
```

`sim-axi-controls` and `sim-axi-repro` are available individually and are included in `sim-validate`. The first expects exact PASS markers. The second records a separate XFAIL for each observed defect signature. A resolved defect yields XPASS for review. Fresh transcripts and JSON summaries are stored under `wppp_integration_sim/axi_contention/logs/` or in the corresponding validation run directory.

| Case | What it checks |
| --- | --- |
| `RUN_MUX_ENGINES` | One 4 KiB HPPB migration alongside 32 WPPP cachelines, overlapped stalled AR and AW, W stalls, per-ID addresses, all 512 data bits, byte strobes, response counts and both completions. |
| `RUN_MUX_READY_HPPB_ONLY` | Five-page migration with the same memory policy as the concurrent always-ready reproducer. |
| `RUN_MUX_RESPONSE_ROUTING` | Nested tag encoding, ID restoration, payload and exclusive delivery for all three leaves. |
| `RUN_MUX_READY_BOTH` | Five pages and 240 cacheline pushes. Requires full-FIFO write, observed WPPP precedence, successful WPPP completion and 512 quiet cycles with HPPB incomplete to reproduce. |
| `RUN_MUX_AR_STALL`, `RUN_MUX_AW_STALL` | Observe each changed payload at a rising clock edge while READY stays low. Both engines must subsequently drain. |
| `RUN_MUX_FIFO_CREDIT`, `RUN_MUX_FIFO_CREDIT_ALONE` | Hold off writes, delay and then stream read replies for accepted requests. Check the first excess FIFO write with WPPP active and idle. |
| `RUN_MUX_RESPONSE_R_STALL`, `RUN_MUX_RESPONSE_B_STALL` | Withhold one leaf READY for three cycles, then check downstream and leaf handshake counts including the recovery window. |

The engine fixture instantiates one production WPPP v2 engine, one production HPPB engine with its generated show-ahead FIFO, and both production arbiters for one CXL port. It drives physical hints and migration address pairs directly. The AXI memory model returns address-derived data and acknowledges accepted writes. The HPPB control leaf is idle in engine cases. The response tests use controlled leaf drivers. The fixture models 1 ps of settling on request READY between the muxes and at the HPPB leaf. This filters repeated procedural default assignments in zero-delay Questa simulation within the 10 ns test clock. These cases exercise clock-edge behavior and omit the CXL hard IP, ATC and board.

To replay a historical checkout, set `MUX_RTL_ROOT` to its absolute path when invoking `sim-axi-contention`. The test uses that checkout's production RTL and HPPB FIFO. For `942641f`, generate the historical WPPP IP simulation HDL with its original Quartus 24.3 descriptors in an SPR5 allocation, then run the current test harness:

```bash
# From the historical checkout's hardware_test_design, inside SPR5 Slurm
module purge
module load quartus/24.3
for ip in common/ip/fifo/fifo_32w_73d.ip common/ip/fifo/fifo_128w_588d.ip ip/bram/w4096_d64.ip; do
    qsys-generate "$ip" --simulation=VERILOG || exit 1
done
# From the worktree containing this test harness
tools/run_spr5.sh simulation sim-axi-contention MUX_RTL_ROOT=/absolute/path/to/historical-checkout
```

The debug build uses the generated 32-entry hint FIFO and 128-entry WPPP write FIFO. Later revisions use their existing WPPP FIFO/LUT simulation models and the generated HPPB FIFO. The full validation gate always uses RTL from its own worktree.


To repeat the credit experiment, use a disposable `b4784c1` checkout with its HPPB FIFO prepared. From the worktree containing this bench, run

```bash
trial_root=/absolute/path/to/disposable-b4784c1
git -C "$trial_root" apply --unidiff-zero "$PWD/wppp_integration_sim/axi_contention/b4784c1-credit-trial.patch"
tools/run_spr5.sh simulation sim-axi-controls MUX_RTL_ROOT="$trial_root" \
    'CONTROLS=RUN_MUX_READY_BOTH RUN_MUX_FIFO_CREDIT RUN_MUX_FIFO_CREDIT_ALONE'
```
