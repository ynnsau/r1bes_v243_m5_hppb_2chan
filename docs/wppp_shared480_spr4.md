# SPR5 fit and SPR4 stream-sum result, December 11, 2026

SPR4 completed the previous failing 8,192-cacheline port-1 request and both long 1 GiB stream sums on RTL `b7adf4d222f083d1a4566c47a70c52ab7a62f93b`, seed 2. The old bitstream stopped at 1,196 pushes in that port-1 replay. The RTL now reserves a slot for each accepted external read until the corresponding AXI reply transfers, with a shared limit of 480 outstanding reads per physical port. [Credit logic and issue history](../BUG.md#cxl-read-response-ram-overwrite)

| SPR5 job | Placement seed | Core setup WNS |
| --- | ---: | ---: |
| 417404 | 1 | −0.903 ns |
| 417405 | 2 | −0.872 ns |
| 417406 | 3 | −1.091 ns |

All three Quartus flows assembled the design and exited zero. Each missed the −0.799 ns compile gate. The outer wrapper also reported `compile_fail` because Quartus rewrote `LAST_QUARTUS_VERSION` in the QSF from 25.3.1 SP1.02 to 25.3.0 SP0.27. All other validated input bytes and all file modes matched. Seed 2 had the best WNS. Its TNS was −18,037.946 ns. It was released under the separately approved **shortfall under 1 ns**, meaning WNS > −1.000 ns. The 400 MHz closure target remains open. [Release and source-audit record on SPR5](/research/yans3/gitdoc/m5_wppp_compile_runs/runs/20261211T023514-0600_shared480_seed2_b7adf4d/pof-publish.48nf3ssy/wppp_spr5_seed2_b7adf4d_20261211.md)

The selected POF is `wppp_spr5_seed2_b7adf4d_20261211.pof` (SHA-256 `adfb558aac2ef4bc436b3ffd304ca31dd4e5d1508808b552e609c31682aba6bc`). Use its matching fitted STP (SHA-256 `5c003ce9b7664bf831f479d204653103bfa69406c698f3376653a5ce663c6e5f`). Both are in `/fast-lab-share/yans3/bitstreams/wppp_bitstream/`. The saved CDF and programmer receipt identify the flashed image. Several images share the same SignalTap fabric signature.

After a confirmed power cycle, the 8 GiB buffer was on NUMA node 2 and the 21 Type 2 checks passed. The stock 128-line stream reached 7,897–7,900 MiB/s in three trials, compared with 4,751 MiB/s with push disabled. The two longer 60-sample ramp runs each matched the independently computed sum. Together they completed 8,493,372,672 accepted pushes and made progress on all 302 consecutive enabled observation intervals. The second run crossed two underlying counter wraps. No engine ingress drops, invalid hints or PA rejects were observed. The upstream optional hint queues recorded drops under load.

Seven per-port and dual-port burst tests checked exact counts. After each long stream, both ports together completed another 2,097,152 expected pushes. The final 1,024-clock trace showed both engines idle with push still enabled and both response and writer queues empty. Across the suite, nine stream invocations produced their expected 155 timed samples. The replay script and raw traces are retained on SPR5. [Board report and offline verification](/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/spr4_b7adf4d_stream_sum.RyMAxA2r/RESULTS.md) · [Repeat the checked workload](https://github.com/MeanPaper/fpga_cacheline_push/blob/wppp-v3/docs/WPPP_SPR4.md)


The committed host runner was rebuilt on SPR4 at `20a364b`. Its two repeat 60-sample streams produced 4,243,922,048 and 4,243,871,616 accepted pushes. Both numerical checks passed and every timed counter interval progressed (149/149 and 148/148). One run crossed two port-counter wraps. CPU-only and 8-line controls also passed. An earlier checker flagged a 200 ms interval containing cold misses before the first push. The published checker uses the benchmark’s explicit timed window after warm-up and retains the full counter history. [Repeat-run evidence on SPR5](/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/spr4_checked_host_20a364b.8yjPDjB5/summary.json) · [Tested host commit](https://github.com/MeanPaper/fpga_cacheline_push/commit/20a364b61d68c362b504de680ad08114d5247411)
