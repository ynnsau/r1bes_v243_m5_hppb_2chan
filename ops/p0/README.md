# WPPP compilation on P0

Run new WPPP simulations on P0 by default. From a prepared checkout, use `python3 tools/run_p0_sim.py validate --jobs 4` for the release gate and `python3 tools/run_p0_sim.py read-id --group bounded` for read-ID diagnostics. The wrapper selects P0's licensed Questa Starter Edition, holds the WPPP/Remap simulation lock and pins the job to CPUs 0–15. Read-ID cases run in eight private Questa libraries in parallel by default. [WPPP simulation guide](https://github.com/ynnsau/r1bes_v243_m5_hppb_2chan/blob/9179bfec2d574a22a43f72814e40030b3b4dd1fa/wppp_integration_sim/read_id/README.md)

After the simulation passes and the design commit is pushed, the SPR5 controller can hand the same inputs to P0 at `/home/yans3/Documents/wppp_p0`. P0 runs Quartus in a detached user service that survives SSH disconnects. The two hosts can run different patch releases of Quartus. The deployed P0 tool is Quartus Prime Pro 25.3.1 Build 100. Record the tool version from the Quartus log when comparing fits with SPR5.

## Submit a fit from SPR5

Start in the validated design worktree. The [simulation and publication steps](../../WORKFLOW_LOCAL_SPR5.md) produce the Git commit, generated IP and `logs/validation/latest.json` used here. The controller also accepts `--receipt /path/to/validation.json` for archived simulation evidence.

```bash
handoff=/research/yans3/gitdoc/m5_wppp_compile_runs/p0-handoff
run_id="$(TZ=America/Chicago date +%Y%m%dT%H%M%S%z)_wppp_$(git rev-parse --short HEAD)"
"$handoff" stage "$run_id" --repo "$PWD"
"$handoff" submit "$run_id" --slot v2
```

Choose `v2` for logical CPUs `0-7,16-23` or `v3` for `8-15,24-31`. WPPP and Remap use the same host and slot locks. A simulation reserves both compile slots. If submission reports a busy slot before creating a dispatch record, retry the staged run when the slot becomes available or choose the other free slot. Each successful dispatch reserves its run ID for that attempt.

Use `--seed 1` and `--seed 2` on two submissions of the same SHA to try two initial placements. The design must consume `WPPP_FITTER_SEED` in its Quartus assignments. Each worker reads the project setting back before starting the fit and records it in `fitter-seed.json`. Omitting `--seed` uses the project settings as supplied.

The default mode starts a full Quartus fit, requires reported `coreclkout_hip` setup WNS above -0.800 ns (inclusive minimum -0.799 ns at 0.001 ns report precision), and sends start and terminal status pings through the configured P0 notifier. For elaboration only, append `--mode quick`. Append `--quiet` to suppress pings for that run. Each attempt gets its own source checkout and Quartus database.

## Inspect or collect a run

The [WPPP Jobs dashboard](https://janux-spr5-yans3.taild9b448.ts.net/wppp-jobs/) pulls P0 status once per minute. To read the same summary directly from SPR5, run `"$handoff" report`. On P0 the read-only reporter is `/home/yans3/Documents/wppp_p0/control/dashboard/p0_report.py`. It reads local receipts, Quartus logs and the user service state.

```bash
"$handoff" status "$run_id"
"$handoff" collect "$run_id" --dest /research/yans3/gitdoc/m5_wppp_compile_runs/p0-results
```

On P0, the live directory is `/home/yans3/Documents/wppp_p0/runs/<run_id>/`. Collection copies the evidence to `<dest>/<run_id>/` on SPR5 and leaves the source checkout and Quartus database on P0.

| File | What to look for |
| --- | --- |
| `design.json`, `validation.json`, `sources.submitted.json` | Published commit, passing simulation gates and validated file hashes |
| `license-check.json` | Quartus Pro checkout result from the compile worker before Quartus starts |
| `dispatch.json`, `execution.json` | Requested mode, user service, slot, actual UID and CPU affinity |
| `worker.log` | Live output, including a worker startup or slot error |
| `compile-*.ping.json`, `timing-error.ping.json` | Notifier exit code per attempted delivery, with Chicago timestamp |
| `job_result.json`, `source_audit.json` | Final classification and source checks before and after Quartus |
| `full/result.json`, `full/reports/fresh/` | Fitted timing and reports from this invocation |

After a disconnect, inspect `status` using the same ID. A completed systemd unit normally shows `inactive`. Read `job_result.status` for the outcome. If a staged or dispatched attempt is interrupted, preserve its directory. Check its unit and any `dispatch_error.json` before starting another attempt under a fresh ID.

When the fitter succeeded and the license failed at timing signoff, stage a continuation under a fresh run ID. Use the parent's slot and effective placement seed for submission.

```bash
"$handoff" postfit "$new_run_id" --from-run "$parent_run_id"
"$handoff" submit "$new_run_id" --slot "$parent_slot" --seed "$parent_seed"
```

The new run uses the parent's fitted database in its original project directory. It records separate results, start and terminal pings, and a new dashboard entry. The worker rechecks the validated inputs, license and seed, then runs Quartus with `-resume -print_only`. When the remaining tasks are timing signoff and assembly, it executes `-resume` and applies the usual fresh-report and WNS checks. The parent attempt's archived reports and failure receipt retain their original contents.

## Publish a WPPP bitstream

1. Select the **run ID and slot**. In the P0 run directory, confirm the source commit in `design.json`, the effective seed in `fitter-seed.json`, simulation in `validation.json`, and the timing result in `full/result.json`. The assembler report in `full/reports/fresh/cxltyp2_ed.asm.rpt` identifies the fitted SOF. The run's QSF identifies the associated SignalTap file with `USE_SIGNALTAP_FILE`.
2. On P0, make a fresh conversion directory under `/home/yans3/Documents/wppp_p0/pof/`. Place the [WPPP conversion recipe](convert.pfg) in it as `convert.pfg`. Use the selected run's SOF and STP. Both P0 slots use the same flash layout. The following commands run from that conversion directory with `run_id` set to the selected ID.

   ```bash
   set -euo pipefail
   design_dir="/home/yans3/Documents/wppp_p0/runs/$run_id/source/hardware_test_design"
   mkdir -p output_files
   cp "$design_dir/output_files/cxltyp2_ed.sof" output_files/
   cp "$design_dir/wppp_v3_stall.stp" .
   /home/yans3/Documents/remap_dev/tools/local/remap_env.sh quartus_pfg -c convert.pfg > conversion.log 2>&1
   sha256sum output_file.pof output_file_pof.map output_files/cxltyp2_ed.sof wppp_v3_stall.stp > from-p0.sha256
   ```

3. On SPR5, copy that conversion directory into `/research/yans3/gitdoc/m5_wppp_compile_runs/p0-results/<run-id>/`. Run `sha256sum -c from-p0.sha256` there. Confirm PFG succeeded and the map places option bits at `0x00010000` and P1 at `0x00020000`. The PFG recipe selects AVST x8 and `CFI_2Gb`.
4. Publish the POF, SOF, and map under `/fast-lab-share/yans3/bitstreams/wppp_bitstream/` as `wppp_p0_<slot>_<short-sha>_<YYYYMMDD>.{pof,sof,map}`, using the Chicago build date. Verify their bytes and the shared `wppp_v3_stall.stp` against the P0 checksums. For a new STP, archive its predecessor and publish the one from this fit. Record the run, seed, timing and hashes beside the POF in a Markdown file with the same basename.
5. Save the active `wppp_atc.cdf` as `previous.cdf` in the release archive. Create `next.cdf` by replacing only the existing `PFLPath("…")` value with the absolute shared POF path. The MAX 10 `10M50DAF256` entry uses `QSPI_2GB` and the JTAG chain runs at 16 MHz. Stage the new CDF in the shared directory. After the payloads pass verification, rename it over `wppp_atc.cdf` and read back the path and POF hash.

The December 10, 2026 publication used design `41d126f`. The filenames, hashes and archive paths are recorded in `/fast-lab-share/yans3/bitstreams/wppp_bitstream/wppp_p0_v2_41d126f_20261210.md`. [P0 v2 seed-1 build](https://janux-spr5-yans3.taild9b448.ts.net/wppp-jobs/runs/p0-20261210T144746-0600_fifo_clear_seed1_41d126f)

## Host setup

The SPR5 controller uses the pinned P0 SSH host key through the local Tailscale SOCKS proxy on port 1055. The bare cache at `/home/yans3/Documents/wppp_p0/source.git` fetches the published SHA from the WPPP Git origin. Staging transfers the validated build files and generated IP companions, checks the commit and receipt again on P0 and runs `make quartus-ip-check`.

P0 needs its existing Remap slot configuration, user systemd manager with lingering enabled, and `/home/yans3/Documents/remap_dev/tools/local/remap_env.sh` for Quartus, licensing and the notification environment. The WPPP worker adds `csl.illinois.edu` to its resolver search list so FlexNet can resolve the short server name `janux-a0`. It verifies a `quartus_pro` checkout before sending the start ping. The deployed unprivileged worker is `/home/yans3/Documents/wppp_p0/control/worker.py`. Install `read_fitter_seed.tcl` alongside it for seeded fits.

On P0 only, the root-owned `/usr/local/sbin/wppp-p0-enter` and `/etc/sudoers.d/wppp-p0` install the narrow sudo rule. Their versioned sources are [enter-slot](enter-slot) and [wppp-p0.sudoers](wppp-p0.sudoers). The helper moves its own process into the named compile cgroup and drops to `yans3` before loading the project environment or running Quartus. Routine handoffs work noninteractively. To inspect the installation from a P0 shell, run

```bash
stat -c '%U %G %a %n' /usr/local/sbin/wppp-p0-enter /etc/sudoers.d/wppp-p0
sudo -n -l /usr/local/sbin/wppp-p0-enter v2 check
loginctl show-user yans3 -p Linger
```

The expected ownership is `root root`, with modes `755` and `440` respectively.
