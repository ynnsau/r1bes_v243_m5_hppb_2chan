# WPPP AXI read-ID stall simulation

Each WPPP port cycles through 1,024 read IDs. An accepted AR reserves the ID and records the physical address. An accepted R releases the ID. A good response with a valid entry sends data and the recorded address to the push writer. If the next ID stays busy, the allocator waits even when both external channels are ready. This state sits downstream of the translation cache.

## Running on SPR5

Run from the repo root with the generated simulation collateral for the fitted revision. The same IP files serve the maintained integration tests. Each invocation creates a private Questa library in a new output directory. The simulator exits with an error if any named case fails to finish exactly once.

```bash
srun -A def -p def -w janux-spr5.csl.illinois.edu -c 2 --mem=6G --time=00:50:00 \
  bash -lc 'module load quartus/26.1 && make sim-read-id'
```

Set `READ_ID_GROUP=bounded` for the 149 shorter cases, or use a group in the table for a focused run. The default runs all 150 cases. To run named cases inside a Slurm allocation, use the Python entry point. The output directory must be new. Each run writes the case list, simulator log and a tab-separated summary.

```bash
python3 wppp_integration_sim/read_id/run_cases.py --group cause \
  --only extra_boundary_874 miss_clear_874 late_return_874 pair_stale_late_874
```

| Group | Cases | Coverage |
| --- | ---: | --- |
| `table` | 4 | Complete ARID × RID grid for all four set/clear-enable combinations. Checks both lookups and all 1,024 state bits at every edge. Includes same-ID clear priority, all previous values for each pair of touched bits, flush and reset. |
| `replay` | 36 | Both ports of 18 real, 1,024-clock SPR4 captures. Checks the observed next-ID busy, returned-ID valid and accepted-good-response signals each clock. |
| `fabric` | 34 | Two engines with the generated FIFOs, address RAM, inner HPPB/control and outer CXL arbiters. Verifies external reads, returned IDs, push address/data, independent AW/W handshakes and B drain. |
| `soak` | 4 | Four reproducible seeds, 262,144 accepted reads per port per seed. Varies hint length, issue enable, abort, independent channel stalls and response order. |
| `cause` | 53 | Controls and directed one- or two-ID experiments using the released issue, table and response modules. Checks separate external and internal ledgers, stall position, recovery, and address/data association. |
| `clear` | 18 | Drives CSR 18 through an entire WPPP port and the final CXL arbiter. An independent sink pairs actual external AW and W, compares source data with destination address and acknowledges each write. |
| `long-stream` | 1 | 12,582,912 reads per port without reset or table clear, 128-line fragments, 80-clock minimum read latency, reordered replies and independent write stalls. Reuses a 1 GiB arena across the ports with different data on its next pass. |

The fabric cases use 1, 8, 63, 64, 65, 127 and 128 cachelines per fragment, fill all 1,024 IDs, delay a reply past reuse, drive the response FIFO to its headroom boundary, and exercise all four AXI RRESP codes. They also hold an offer across an issue pause, reset both ends with requests outstanding and interleave competing owners with the same low ID. The end-of-case checks require the advertised coverage to occur.

## Diagnosing a busy ID

| Stimulus | Distinguishing observation |
| --- | --- |
| Delay a genuine reply | The external ledger still has that ID outstanding. The allocator waits on reuse. Delivering the reply resumes issue. |
| Suppress a local clear on a genuine reply | All external reads can finish. The local bit remains busy until reuse, and clearing the quiescent table resumes issue. |
| Add one reservation during a bubble or aborted launch | The engine immediately waits for an ID it never issued on that turn. Check the preceding AR handshake. The tests include 128-line fragment boundaries. |
| Add one reservation while an AR offer is held | The held offer still transfers when the endpoint becomes ready. Its genuine return clears the ID. |
| Suppress one reservation | The genuine reply has no valid entry and one push is lost. Issue continues. |
| Inject a duplicate R or clear a live entry, then reuse its ID | An old reply may take the newer physical address and consume the newer entry. The response scoreboard checks both generations. The `clear` group also checks the resulting external write address and data. |

Pair cases model the first SPR4 port-1 stall. The primary ID is 874. ID 0 was issued after 874 as the allocator wrapped. The cases hold genuine replies, suppress local clears, or add a false reservation for 874 at its next turn. Each case must produce 1,024 consecutive idle-channel clocks with both bits busy, independently establish the number of actual outstanding reads and finish all queued pushes after recovery. Injected local faults and duplicate replies are controlled hypotheses. A normal endpoint in the fabric suite returns each accepted read once.

## Replaying SPR4 captures

The fixtures contain accepted handshakes and observed flags at the original clock cadence. Successive identical records use a repeat count. The first line gives a preset next ID (`-1` means none), a preset for ID zero, and the expected AR and R counts. Active runs start with an empty modeled table. Six quiet port windows begin after a stall. For these, the generator cross-checks the held physical line against the following recovery's first accepted AR and explicitly seeds the visible busy entries. Those six windows constrain the already-stalled state. The board history before the window is unknown. The other 30 port windows use no presets.

The source CSV hashes are in [SOURCES.tsv](replay/SOURCES.tsv). With the original acquisition files in one directory, run `python3 wppp_integration_sim/read_id/prepare_replay.py OUTPUT CAPTURE_DIR/*.csv` and compare the generated traces with the fixtures. The two recovery files must accompany the three stalled captures. Per-fit timing reports, annotated path experiments and Slurm results are in the [SPR5 investigation](/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/spr5_41d126f_read_id_edges.LJHtgVgV/RESULTS.md). The board observations are in the [SPR4 hardware report](/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/spr4_41d126f_f9208c93.YQQktZyu/RESULTS.md).
