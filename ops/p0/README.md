# WPPP compilation on P0

Run simulation on SPR5 under Slurm. After the simulation passes and the design commit is pushed, the SPR5 controller can hand the same inputs to P0 at `/home/yans3/Documents/wppp_p0`. P0 runs Quartus in a detached user service that survives SSH disconnects. The two hosts can run different patch releases of Quartus. The deployed P0 tool is Quartus Prime Pro 25.3.1 Build 100. Record the tool version from the Quartus log when comparing fits with SPR5.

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
