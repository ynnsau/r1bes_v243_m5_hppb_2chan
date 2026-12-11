# Two-port fitted-response FIFO regression

These are the inputs to the 45-case P0 experiment for the shared 480-read credit limit. Eighteen cases change endpoint readiness and response delay. Twelve replay the cold burst, 128-line stream and 8,192-line burst from SPR4 at different phases and response orderings. Fifteen combine WPPP and migration traffic with address-list reads. Both physical ports check the request ID and data. The traffic generator leaves read admission to the DUT. The maintained 61-case gate and this supplemental replay have separate result directories. [Measured results and scoreboards on SPR5](/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/p0_shared480_rtl.8GM4556Z/RESULTS.md)

Use a separate, IP-prepared checkout of the RTL under test. The staging commands below reproduce the directory structure used by the original P0 run. The two Quartus-derived FIFO models are build artifacts. They are retained on P0 in the original fitted bench and on SPR5 under `/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/p0_d92856c_credit_bw.EPOqTRE6/wppp_integration_sim/read_id/`. The SHA-256 manifest records those models, the production sources, waveforms, and the five test-driver files as executed.

On P0, from the root of the separate checkout containing this package:

```bash
set -e
case_dir="$PWD/wppp_integration_sim/read_id"
models=/home/yans3/Documents/wppp_p0/analysis/v2-shared480.7Rx1qNLc/bench-final/wppp_integration_sim/read_id
mkdir "$case_dir"
cp verification/shared480/{run_cases.py,parallel_runner.py,run.tcl,traffic_tb.sv,shared_tb.sv,port_fifo.sv,*.ready} "$case_dir/"
cp "$models"/fitted_fifo_{0,1}.sv "$case_dir/"
python3 - "$case_dir" <<'PY'
import hashlib, json, sys
from pathlib import Path
case = Path(sys.argv[1])
expected = json.loads(Path('verification/shared480/sources.json').read_text())
for section in ('test_drivers', 'fitted_baseline_inputs'):
    for name, digest in expected[section].items():
        if hashlib.sha256((case / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f'Input differs from the recorded fit: {name}')
PY
git fetch origin codex/wppp-read-id-edge-sim
mkdir -p .workflow
launcher=$(mktemp .workflow/p0-sim.XXXXXXXX.py)
git show 9179bfec2d574a22a43f72814e40030b3b4dd1fa:tools/run_p0_sim.py > "$launcher"
python3 "$launcher" read-id --jobs 32
```

The runner allocates private Questa libraries and records a transcript for each worker, a 45-row `summary.tsv` and worker exit statuses. For a byte-for-byte replay of the December 11 result, use RTL `b7adf4d` and check the `production_sources` section of `sources.json` as well. For a new RTL revision, record its SHA and production input hashes with the new summary. The separate checkout keeps these fitted models and bench files outside each SPR5 compilation reservation. [Full simulation and compile handoff](../../WORKFLOW_LOCAL_SPR5.md)
