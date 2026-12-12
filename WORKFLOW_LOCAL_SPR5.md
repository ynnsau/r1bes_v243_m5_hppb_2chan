# WPPP simulation, SPR5 fits and board handoff

## Two GiB SPR5 comparison

Use `codex/wppp-2g-c8` and `codex/wppp-2g-c9` in their own prepared worktrees.
Both descend from the 480-credit baseline at `9674a8c`. They share the four-bank
geometry, RAM and FIFO IP, HPPB logic, counters, and tests. The N+9 build
registers the local winner in each bank before selecting one of four results.
The branch difference should be a single bit in
`hardware_test_design/common/prefetch/wppp_atc_config.sv`.
Keep seed 2 for this pair. Check each branch independently on SPR5.

Run the following from each new worktree. Reuse the existing ignored generated
inputs from a prepared checkout as in the multi-seed example below. The wrapper
selects the verified [response FIFO models](verification/shared480/README.md)
on SPR5. If moving those models, export `WPPP_FITTED_MODELS` first.

```bash
set -eu
make quartus-ip-check
SRUN_ACCOUNT=def WPPP_SIM_CPUS=12 WPPP_SIM_MEMORY=40G tools/run_spr5.sh simulation sim-validate
```

The original pair covered **112 cases**. Build A covered **114 cases**.
The FID1 gate adds the two feature-ID tests for **116 cases** plus the workflow unit tests. Check all suites,
then commit and push the tested revision. Verify the remote SHA. Use the
matching validated checkout for the fit, with private Quartus outputs.
Submit each branch only once.

```bash
set -eu
case "$(git branch --show-current)" in
    codex/wppp-2g-c8) change=atc2g_c8 ;;
    codex/wppp-2g-c9) change=atc2g_c9 ;;
    *) exit 2 ;;
esac
base=/research/yans3/gitdoc/m5_wppp_compile_runs
stamp=$(TZ=America/Chicago date +%Y%m%dT%H%M%S%z)
id="${stamp}_${change}_seed2_$(git rev-parse --short HEAD)"
rel="logs/spr5_compile_$id"
SBATCH_ACCOUNT=def WPPP_FITTER_SEED=2 WPPP_VALIDATION_RECEIPT="$(realpath logs/validation/latest.json)" \
    WPPP_COMPILE_RUN_DIR="$rel" tools/run_spr5.sh compile quartus-full \
    MIN_WNS=-0.799 WORKFLOW_NOTIFY=1
ln -s "$PWD/$rel" "$base/runs/$id"
```

Confirm the start ping and synthesis in each job log. After completion check
the seed, 400 MHz setup WNS/TNS, hold and unconstrained paths. Check four
cache RAM instances and the absence of SignalTap in fitted hierarchy.
Both builds disable SignalTap and global debug preservation in the QSF. No STP belongs
to these images. Keep the existing probes for the older debug fits only.

[Acceptance rules](WORKFLOW.md) · [Machine setup and recovery](README_LOCAL_MACHINE.md) · [Compile-run index](docs/spr5_compile_runs.md) · [CSR 95](docs/WPPP_ATC_CSR.md#csr-95-diagnostics)

## Validate the exact inputs

1. Start from the intended RTL commit in an unreserved worktree. Prepare the project's generated IP before simulation. Run `make quartus-ip-check` and confirm all 31 assignments and their referenced files are ready. For changed IP, regenerate from that checkout's descriptors using the machine runbook.
2. On P0, use the unprivileged lab account and the existing simulation resource lock. The published P0 launcher sets CPU affinity, loads the licensed Questa environment and executes this checkout's validation runner. Place it one directory below the selected checkout's root so it resolves that checkout. From the prepared P0 worktree:

   ```bash
   git fetch origin codex/wppp-read-id-edge-sim
   mkdir -p .workflow
   launcher=$(mktemp .workflow/p0-sim.XXXXXXXX.py)
   git show 9179bfec2d574a22a43f72814e40030b3b4dd1fa:tools/run_p0_sim.py > "$launcher"
   export WPPP_FITTED_MODELS=/home/yans3/Documents/wppp_p0/analysis/v2-shared480.7Rx1qNLc/bench-final/wppp_integration_sim/read_id
   python3 "$launcher" validate --jobs 32
   ```

   Suites run in order. Each suite can use up to 32 case workers. On SPR5 the equivalent full gate runs in a Slurm allocation:

   ```bash
   SRUN_ACCOUNT=def tools/run_spr5.sh simulation sim-validate
   ```

3. Retain the immutable validation directory, its `validation.json` and before/after manifests. The 2 GiB gate folds the 45 historical replay cases and two translated mixed-traffic cases into the required case list. [Fitted FIFO suite](verification/shared480/README.md) · [Earlier 1 GiB data on SPR5](/research/yans3/gitdoc/m5_wppp_compile_runs/sim_v3_debug/engine_stall/p0_shared480_rtl.8GM4556Z/RESULTS.md)
4. Commit and push the tested sources. Verify the remote branch tip with `git ls-remote origin "refs/heads/$(git branch --show-current)"`. For a P0 validation, transfer the entire validation run to SPR5 and select its `validation.json`. The submitter compares the complete receipt against each fit worktree, including the hashes and modes of ignored generated inputs. A mismatch requires correcting the checkout or validating the changed inputs.

## Separate multi-seed example for the 1 GiB baseline

Use one published SHA and receipt. Seed selection comes from the environment exported through Slurm to the constraints Tcl. The inclusive setting `MIN_WNS=-0.799` implements the project target of better than −0.800 ns at the report's three-decimal precision. The default full-closure threshold is 0 ns.

From a prepared SPR5 worktree with the published source and verified generated collateral, set `receipt` to the local path of the successful receipt. The example creates fresh slots under the existing WPPP run tree. Previously prepared slots can be used after checking their SHA, reservation and receipt, with a fresh run ID and a private database for each seed.

```bash
set -e
base=/research/yans3/gitdoc/m5_wppp_compile_runs
source_tree=$(git rev-parse --show-toplevel)
sha=$(git rev-parse HEAD)
change=shared480
receipt=$(realpath "${WPPP_VALIDATION_RECEIPT:-$source_tree/logs/validation/latest.json}")
stamp=$(TZ=America/Chicago date +%Y%m%dT%H%M%S%z)
for seed in 1 2 3; do
    id="${stamp}_${change}_seed${seed}_${sha:0:7}"
    slot="$base/worktrees/spr5_$id"
    git worktree add --detach "$slot" "$sha"
    for tree in hardware_test_design/common hardware_test_design/ip intel_rtile_cxl_top_cxltyp2_ed; do
        rsync -a --ignore-existing "$source_tree/$tree/" "$slot/$tree/"
    done
    (
        cd "$slot"
        make quartus-ip-check
        rel="logs/spr5_compile_$id"
        SBATCH_ACCOUNT=def WPPP_FITTER_SEED="$seed" WPPP_VALIDATION_RECEIPT="$receipt" \
            WPPP_COMPILE_RUN_DIR="$rel" tools/run_spr5.sh compile quartus-full \
            MIN_WNS=-0.799 WORKFLOW_NOTIFY=1
        ln -s "$slot/$rel" "$base/runs/$id"
    )
done
```

Use `tools/run_spr5.sh compile-status` from the slot or check WPPP Jobs. The batch job sends the start and terminal pings. For a synthesis handoff, check once for the full-flow `quartus_syn` invocation in `full/quartus.log` and hand off the Slurm ID, SHA, seed, receipt and run path. Preserve the slot while the job owns it. The SPR5 dashboard also shows P0 fits from its one-minute status pull. [WPPP Jobs](https://janux-spr5-yans3.taild9b448.ts.net/wppp-jobs/)

## Read the result and release a selected fit

Read `job_result.json` for the wrapper classification and `full/result.json` for the Quartus exit status, clock, WNS and TNS. Confirm the actual seed in the archived fitter report:

```bash
rg 'Fitter Initial Placement Seed' "$base/runs/$id/full/reports/fresh/cxltyp2_ed.fit.rpt"
```

For a source-audit failure, compare `sources.submitted.json`, `sources.started.json` and `sources.finished.json`. Use the submitted `sources.tar.gz` to inspect changed content. Keep the original classification. For future builds using another Quartus patch release, review its version stamp before simulation so submission and completion use the same validated QSF. The December 11 fits have a documented version-stamp difference and a separate board-release decision. [Fit results and SPR4 acceptance](docs/wppp_shared480_spr4.md)

To publish an authorized fit, verify successful assembly, the selected SOF, the agreed signed WNS cutoff and the matching STP for debug-enabled fits only. Convert with the WPPP AVST x8/CFI 2 Gb recipe. Check the map for OPTIONS at `0x10000` and P1 at `0x20000`. Place the versioned POF, SOF, map, optional STP and checksums in `/fast-lab-share/yans3/bitstreams/wppp_bitstream/`. Save the previous CDF, update only its `PFLPath`, then install the CDF after checking the payloads. Preserve the fitter, assembler, conversion and programmer transcripts with the run. [Conversion recipe and CDF procedure](https://github.com/ynnsau/r1bes_v243_m5_hppb_2chan/blob/codex/wppp-p0-handoff/ops/p0/README.md#publish-a-wppp-bitstream)

After programming and an authorized board power cycle, verify the new boot ID, run the node-2 Type 2 preflight, test a CPU-only reference and two long WPPP streams, then check each engine with the fitted probes. The host runbook gives the build command, counter-wrap handling and pass criteria. [SPR4 stream-sum procedure](https://github.com/MeanPaper/fpga_cacheline_push/blob/wppp-v3/docs/WPPP_SPR4.md) · [Two-port SignalTap guide](docs/wppp_response_fifo_signaltap.md)

The archived Remap workflows describe the original handoff convention. [Remap development workflow](docs/reference/remap/WORKFLOW.md) · [Remap SPR5 handoff](docs/reference/remap/WORKFLOW_LOCAL_SPR5.md)

## Historical N+6 timing experiments

| Fit | Starting point | Change and check |
| --- | --- | --- |
| AXI baseline | `a5dded4`, Slurm 410555 | Six-cycle, two-bank 1 GiB L1 with the WPPP/HPPB AXI fixes. Compare fit 1 against this baseline. |
| 1. Miss allocation | AXI baseline | Reserve a live miss-table way at admission. Register its write selection and payload for the next edge. Check coalescing, set saturation, simultaneous release/allocation, flush at the write boundary and exact service latency. |
| 2. Timer return | Published fit 1 commit | Store the resolved fill record at allocation and prefetch the next due slot through a synchronous RAM read. Check pointer wrap, release/reuse of the same timer slot, the shortest legal delay, flush at expiry and exact returned VPN/PPN. Compare against fit 1. |

Both fits target the 2.500 ns core period, a ready-engine warm hit at N+6, fill acceptance at allocation+440 and RAM commit at +441. On completion compare core WNS, TNS, failing endpoints and post-fit paths for miss-table writes and timer-to-cache control. Hot-page tracker reset and migration have separate timing paths.
