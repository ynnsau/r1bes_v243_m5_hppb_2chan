# Capturing the missing WPPP read response

The stream-sum stall on the SPR4 FIFO-clear image (41d126f) left an engine waiting for a busy read ID. An accepted external response sequence jumped 512 places. Each CXL shim has a 512-entry read-response RAM. This diagnostic image samples the point where a response enters that RAM, the external AXI handshake, and the WPPP table clear. It uses the release FIFO IP and read admission logic. The Signal Tap instance records both ports on each of 1,024 rising edges of ip2hdm_clk.

## Arm the capture

Pair the SOF from the selected fit with its `hardware_test_design/wppp_response_fifo.stp`. The instance is `wppp_v3_stall`, the signal set is `engine_and_cxl`, and the default trigger is `fifo_pressure`. The older `wppp_v3_stall.stp` pairs with the previous image. The trigger-position setting `post` puts about 88% of samples before the trigger. [Altera trigger positions](https://docs.altera.com/r/docs/683819/25.3/quartus-prime-pro-edition-user-guide/specify-trigger-position)

1. Start from a drained engine. Select the `engine_enqueue` preset for one isolated warm hint on each port. Match the accepted ARID to the registered shim input RID and the accepted external RID. Check that a FIFO write advances its write pointer and a physical pop advances its read pointer. A staged word may transfer on external AXI several clocks after its RAM pop.
2. Arm `fifo_pressure` before starting stream-sum. It fires when the **same port** has a write and bit 9 of its ten-bit native FIFO count set. The first qualifying write after filling from empty occurs at the 512 boundary if the count follows RAM writes minus physical pops. Use both pointers, the staging valids and the preceding counts to verify that accounting. Always include traffic from both AXI owners when counting FIFO activity.
3. On that edge, inspect the pop and both pointer addresses. A write to an occupied slot without a pop exposes overwrite. A simultaneous pop and write at the same address needs the subsequently accepted RID to tell which word survived. The trigger alone establishes pressure.
4. If the engine has stopped with no FIFO capture, rearm using `engine_stop`. This preset triggers on either engine's unmatched WPPP return or on 128 consecutive qualified clocks waiting for the busy next ID. The wait requires an active in-range request with lines remaining, prefetch enabled, ARREADY high, and a clear abort and pending-request condition. Both witnesses are registered. Inspect the preceding edge for the event that set them.

Generate an alternate session from the **same checkout** and select the trigger named on the command line. The files share the same taps, memory and comparator wiring. Save each acquisition before rearming.

```bash
python3 tools/make_response_probe.py engine_enqueue /tmp/wppp_engine_enqueue.stp
python3 tools/make_response_probe.py engine_stop /tmp/wppp_engine_stop.stp
```

## Read one response through the capture

| Sample | Signals on the same port | Interpretation |
| --- | --- | --- |
| RAM write | `axi_r_din_rvalid_clkd`, `axi_r_din_clkd.rid[11:0]`, `fifo_w_ptr` | The registered response presented on the write edge. Bit 11 identifies the AXI owner. |
| RAM pop | `fifo_read`, `fifo_r_ptr`, `fifo_count[9:0]`, `valid[1:0]` | The physical FIFO state and its output staging. |
| AXI transfer | `axi*_rvalid && axi*_rready`, `axi*_rid`, `axi*_rresp` | An accepted reply. Owner bit 11 is zero for WPPP. |
| Table allocation | `hb_req_inst\|ar_fire`, `curr_arid`, external ARID | The accepted request allocates a slot. The next internal ID advances after the edge. |
| Table clear | `hb_resp_inst\|read_lut`, `lut_valid`, `debug_last_clear_rid` | The captured clear index updates on the following sample and holds between clears. `debug_unmapped_r` pulses after a WPPP return accepted without a valid slot. |
| ID still busy | `lut_in_use`, `id2addr_valids[614]` on port 0, `[621]` on port 1 | Observe the stored watched bit one sample after its clear. Check for a later allocation of the same ID before concluding that a clear was lost. |
| Writer pressure | `ncp_inst\|curr_fifo_size`, writer FIFO `full_dff`, external AW/W handshakes | Shows the queued writes when WPPP withholds RREADY. |

The pressure trigger is independent of ID. IDs 614 and 621 came from separate hardware failures. An event older than the circular window needs a fresh acquisition. The engine regression exercises allocation of 1,024 IDs, interrupted and sustained waits, release of the blocked ID, and an unmatched return after a flush.

## Check recovery on the 480-credit image

Run the checked 128-line stream and arm `engine_stop`. A busy-ID trigger
identifies a wait. Check whether a subsequent R handshake releases that ID
and the next AR transfer reuses it. On SPR4 seed 2, port 0 waited for ID 641
at sample 897, accepted the reply at 931 and issued ID 641 again at 932.
For per-port verification, replay the isolated port-1 8,192-line request,
then run exact-count bursts on each port and on both together. Capture both
engines after drain with push still enabled and no new hints. Check the two
FIFO occupancies, read issue state and pending AW/W signals. The archived
captures include a full 1,024-clock idle observation and the original burst
replay. [SPR4 evidence](wppp_shared480_spr4.md) · [Host procedure](https://github.com/MeanPaper/fpga_cacheline_push/blob/wppp-v3/docs/WPPP_SPR4.md)
