# Capturing the SPR4 stream-sum stall

SPR4 recorded 517 warm hits, one sustained full episode on each engine's hint FIFO, and zero accepted push data beats. On v3 RTL, three different endpoint behaviors reproduced those counters in simulation: the endpoint never accepted a read address, or it accepted one or 63 reads per engine and returned no data. The first read address and its matching response distinguish these cases. The archived P0 v3 fit of `70ef830` reports `ENABLE_SIGNALTAP Off`. The image identity on SPR4 was inferred from the deployment, without a board-side hash.

## Analyzer and build setup

The `codex/wppp-v3-engine-fixes-stp` project enables the focused analyzer on the repaired engines. On the December 9 fresh SPR4 boot, a cold one-line hint filled the ATC and a warm hint to each engine produced zero pushes. With one warm fragment already assigned to engine 0, its FIFO first filled on the 256th additional one-line hint. On original v3, SPR5 reproduced that threshold when zero read addresses transferred. A model accepting one read before stalling filled on the 257th additional hint. For the first capture, arm on enqueue before sending the warm hint and compare the engine and external port ARVALID/ARREADY on the same clock edge.

The production project lists `m5_impl.stp`. Its existing WPPP instance has 2,659 data bits, 38 trigger bits and 4,096 samples, with several names from an older request stage. The separate `mig_merge.stp` targets migration. The [focused analyzer](../hardware_test_design/wppp_v3_stall.stp) captures both WPPP engines and both external CXL ports on `ip2hdm_clk`. Its 278 data bits and 10 trigger bits capture 1,024 clocks (2.56 µs at 400 MHz). Each address bus shows bits 51 through 6. Append six zero bits to read it as an aligned byte address.

To prepare another instrumented worktree, use the steps below. For the original v3 datapath, branch from `70ef830` and bring over the analyzer and switch. For the repaired datapath, branch from `9328c70` and skip the restore command. The debug branch named above already includes the switch.

```bash
# In the separate v3 debug worktree
git restore --source=codex/wppp-v3-engine-fixes -- hardware_test_design/wppp_v3_stall.stp hardware_test_design/debug/enable_wppp_v3_stall.patch
git apply --check hardware_test_design/debug/enable_wppp_v3_stall.patch
git apply hardware_test_design/debug/enable_wppp_v3_stall.patch
git diff -- hardware_test_design/cxltyp2_ed.qsf
```

The switch sets `ENABLE_SIGNALTAP ON` and selects the focused file in both `USE_SIGNALTAP_FILE` and `SIGNALTAP_FILE`. Commit the debug inputs, restore the generated IP and follow the regular simulation and compilation handoff for that worktree. Quartus stores the trigger expressions in XML CDATA. After editing them, check the full synthesis log for successful generation of `sld_ela_trigger`. Both `quartus_stp --enable` and quick elaboration passed with the invalid trigger in the first P0 attempt. Inspect the fit's SignalTap results for the sampling clock, both engine instances and all probes, and check WNS. Hardware capture requires the SOF from that instrumented fit and its matching STP. [SPR5 workflow](../README_LOCAL_MACHINE.md)

## Trigger and interpretation

1. Warm a known in-range page and allow the translation to be inserted. Arm the analyzer, then repeat the same hint with push enabled. The default basic OR triggers when either engine accepts a fragment (`hb_req_inst|enq_ok`).
2. If the system is already wedged, force a capture or set the trigger high on the affected engine's `queue_full`. An engine that filled seconds before the other needs its own capture. To catch the onset, re-arm at that repetition or trigger on its first `queue_full` rising edge.
3. Inspect successive VALID/READY pairs on clock edges. On AR and R, bit 11 of the external ID selects WPPP (zero) or the HPPB subtree (one). Match the WPPP read's ID on the **same port**. After a good matched return inspect AW and W, which can transfer on different edges. External W has no ID. Correlate it with the corresponding write address in issue order.

| Trace | Interpretation |
| --- | --- |
| Active engine, `active_addr_in_range=0`, no engine AR | Check the head physical address and the programmed base/span. Original v3 can retain this head indefinitely. The repaired engine discards the unissued remainder and increments CSR 62. |
| In-range, push enabled, no engine AR, `lut_in_use=1` | The next read ID is still occupied. Look for the matching earlier read and return, using a second capture if necessary. |
| Engine AR offered, final ARVALID high, ARREADY stays low | The endpoint is blocking read admission. Compare the engine and final-port traces to locate the stall and use ARID to identify the owner. |
| Final AR accepted, no R with the matching ID | The read is outstanding throughout the captured interval. Re-arm on the engine's RVALID for a later return. |
| R transfers with a matching LUT entry and RRESP 2 or 3 | The endpoint returned SLVERR or DECERR. Repaired RTL releases the ID, discards the data and increments CSR 62. |
| A successful WPPP return is forwarded, then AW or W stalls | Inspect both write handshakes. CSR 63 counts accepted W beats. Completion of a write pair at the sink also requires its address. Sustained write pressure in repaired RTL eventually lowers RREADY. |

The engine probe `active_base_addr` holds the active fragment's base on original v3 and the current cacheline address on the repaired RTL. The final ARADDR shows the actual read offer in both builds. A short trace can establish which handshakes occurred within that window. The recorded board counters alone cannot select a root cause.
