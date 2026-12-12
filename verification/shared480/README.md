# Two-port fitted response FIFO regression

`sim-validate` runs these 47 cases as `sim-shared480`. Each worker uses a
private Questa library. The engine and arbiters come from the current RTL.
The two response FIFO models come from an earlier Quartus fit. The tests
exercise logic and ordering with the fitted FIFO behavior. They cannot
predict timing slack or board performance.

| Cases | Traffic |
| ---: | --- |
| 18 | Six write-readiness patterns at three reply delays |
| 12 | Three SPR4 traces at two phases and two reply orderings |
| 15 | Both engines, HPPB and address-list reads with varying delays and write stalls |
| 2 | Same shared ports driven from the real translation stage, with a write pause or delayed migration |

The translated runs warm 128 pages using one 8,192-line VA request. Each then
sends 17-line hints with a short tail, totaling 8,192 WPPP lines on **each**
port. They use a fixed 4 GiB VA–PA offset. Each port also completes 1,024 HPPB
writes. Port 0 handles four address-list reads. The scoreboard verifies every
AR address and ID, reply routing and uniqueness, AW and W pairing, payload,
destination address, B retirement, and the CSR 95 credit and fault signals.
Each translated run requires 480 outstanding reads on both ports, reordered
returns, overlapping clients, backpressure and complete drain. The integration
suite separately checks the packed host hint path and overload drops.

## Run on SPR5

From a prepared worktree with generated IP, run the suite through Slurm.

```bash
SRUN_ACCOUNT=def WPPP_SIM_CPUS=12 WPPP_SIM_MEMORY=40G tools/run_spr5.sh simulation sim-shared480
```

`tools/run_spr5.sh` selects the archived model directory on SPR5. The runner
checks SHA-256 of `fitted_fifo_0.sv`, `fitted_fifo_1.sv`, `port_fifo.sv` and
the three readiness traces against `fitted_baseline_inputs` in `sources.json`.
To use an identical local copy set `WPPP_FITTED_MODELS` to its directory.
The original P0 location is
`/home/yans3/Documents/wppp_p0/analysis/v2-shared480.7Rx1qNLc/bench-final/wppp_integration_sim/read_id`.
No source staging or copied driver files are needed.

For a focused rerun inside a licensed Slurm allocation, use a fresh output
directory. A subset cannot satisfy the full gate.

```bash
export WPPP_FITTED_MODELS=/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/p0_d92856c_credit_bw.EPOqTRE6/wppp_integration_sim/read_id
python3 -B verification/shared480/run_cases.py --jobs 2 --only translated_pause translated_delayed_migration
```

Check `summary.json`, `summary.tsv`, `workers.tsv` and the per-worker
`questa.log` files in the gate directory. The merged transcript includes
per-port `MIX` lines with maximum pending reads, RAM occupancy, stalls and
reordered returns. The `production_sources` and `test_drivers` sections in
`sources.json` describe the historical 45-case run. Current source hashes
are in the validation manifest.

[Earlier measured results on SPR5](/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/p0_shared480_rtl.8GM4556Z/RESULTS.md) · [Fit handoff](../../WORKFLOW_LOCAL_SPR5.md)
