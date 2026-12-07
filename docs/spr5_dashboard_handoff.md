# SPR5 compilation dashboards

Open the [dashboard home](https://janux-spr5-yans3.taild9b448.ts.net/) on the tailnet. It links to [Remap Jobs](https://janux-spr5-yans3.taild9b448.ts.net/remap-jobs/) and [WPPP Jobs](https://janux-spr5-yans3.taild9b448.ts.net/wppp-jobs/).

| Browser route | SPR5 user service | Loopback port | Source or installation |
| --- | --- | ---: | --- |
| `/` | `spr5-dashboards-home.service` | 8789 | Static page and server in `~/.local/share/spr5-dashboards/main/` |
| `/wppp-jobs/` | `wppp-jobs.service` | 8788 | Python application in `~/.local/share/spr5-dashboards/wppp/` |
| `/remap-jobs/` | `remap-job-hub.service` | 8787 | Existing Remap hub in `/research/yans3/gitdoc/remap_l2_eight/tools/compile_hub` |

Tailscale Serve proxies each path on the same HTTPS origin. SPR5's unprivileged Tailscale operator can publish loopback HTTP backends. Direct publication of the landing file requires additional privileges, so the home page has an independent loopback service. Both new units are enabled under the `yans3` systemd user manager with linger. The WPPP dashboard source and the home page are in [tools/wppp_dashboard](../tools/wppp_dashboard/).

## What WPPP Jobs reads

Every 30 seconds the service enumerates linked worktrees of `/research/yans3/gitdoc/r1bes_v243_m5_hppb_2chan`, checks their compile receipts under `logs/<run>/` and reads the user's Slurm queue. An active worktree reservation can also identify a custom run directory. The service reads the most recent Quartus invocation in the run-specific log for the active stage. Browser pages refresh every 30 seconds. The list, filters, and run bookmarks work without JavaScript.

SPR5 also pulls P0 once per minute. The `wppp-p0-status.timer` user timer runs `p0-handoff report` over the existing SSH connection. On P0, `control/dashboard/p0_report.py` under `/home/yans3/Documents/wppp_p0/` reads each dispatched run's receipts, Quartus log and local user service state. The same reporter covers quick and full builds, including builds started before deployment.

Each execution has its own row and bookmark. SPR5 rows show the Slurm job and P0 rows show the compile slot and mode. A P0 terminal receipt supplies the outcome, with WNS and TNS from its Quartus result. SPR5 caches compact summaries in `~/.local/state/wppp-jobs/p0.json`. A failed pull or more than two minutes without a successful update marks live P0 observations as last seen, with their Chicago timestamp. A completed run keeps its recorded outcome. The next successful pull reconciles changes. The health and runs endpoints report the P0 polling interval, last attempt and last successful pull.

The terminal job receipt supplies the outcome, and the Quartus result supplies WNS and TNS for its reported clock. The simulation column uses the validation receipt attached to that compile. Older runs can have a Quartus plan/result and a launcher log but no validation receipt. These show **Unrecorded** for simulation. A missing Slurm entry without terminal evidence yields **Unconfirmed**. Branch labels come from local branches pointing to the recorded commit. The SHA is the source identifier when branch pointers move.

The latest snapshot is retained in `~/.local/state/wppp-jobs/snapshot.json`. Refresh problems appear in the UI and at `/wppp-jobs/healthz`. The run list is also available at `/wppp-jobs/api/runs`. All endpoints are read-only.

WPPP Jobs displays Chicago time with CST or CDT according to the date. The API and health response identify `America/Chicago` and include the numeric offset on timestamps. Source receipts keep their original timestamps.

The board summary shows the median of up to five distinct, recently completed SPR5 full builds. Each job's estimate uses history from its own site. A P0 job gets a forecast once a completed full P0 build exists at its start time. Builds that finish with a timing failure count. A queued job shows a duration from start. Once Quartus starts, its estimated finish uses only builds completed by that start time, so another job finishing later cannot move its estimate. The API exposes the median and sample count as `typical_seconds` and `sample_count`, and each active full run has an `estimated_end` once it has a start and eligible history. Run `tools/wppp_dashboard/estimate_time.py --job JOB_ID` on SPR5 for the same estimate.

## Install or update on SPR5

Run in Bash from the WPPP dashboard worktree. The development checkout used for the first deployment was `/research/yans3/gitdoc/wppp_spr5_dashboard`, branch `codex/wppp-spr5-dashboard`.

```bash
src=tools/wppp_dashboard
dest="$HOME/.local/share/spr5-dashboards"
units="$HOME/.config/systemd/user"
python3 -m unittest discover -s "$src" -v
install -d "$dest/wppp" "$dest/main" "$units"
install -m 0644 "$src/server.py" "$src/runs.py" "$src/p0_feed.py" "$src/app.css" "$dest/wppp/"
install -m 0755 "$src/estimate_time.py" "$dest/wppp/"
install -m 0644 "$src/index.html" "$src/home.py" "$dest/main/"
install -m 0644 "$src/wppp-jobs.service" "$src/spr5-dashboards-home.service" "$units/"
install -m 0644 "$src/wppp-p0-status.service" "$src/wppp-p0-status.timer" "$units/"
systemctl --user daemon-reload
systemctl --user enable --now wppp-jobs.service spr5-dashboards-home.service
systemctl --user restart wppp-jobs.service spr5-dashboards-home.service
curl -fsS http://127.0.0.1:8788/healthz
curl -fsS http://127.0.0.1:8789/
```

### Deploy the read-only P0 reporter

The controller shortcut `/research/yans3/gitdoc/m5_wppp_compile_runs/p0-handoff` must point to the version of `ops/p0/handoff.py` with the `report` command from the `codex/wppp-p0-handoff` branch. From the dashboard worktree on SPR5, deploy the reporter modules to P0 and start the timer.

```bash
p0=(ssh -i "$HOME/.ssh/id_ed25519" -o BatchMode=yes -o StrictHostKeyChecking=yes
    -o ConnectTimeout=10 -o 'ProxyCommand=ncat --proxy 127.0.0.1:1055 --proxy-type socks5 %h %p'
    yans3@100.83.114.29)
"${p0[@]}" 'install -d /home/yans3/Documents/wppp_p0/control/dashboard'
tar -C tools/wppp_dashboard -cf - runs.py p0_report.py |
  "${p0[@]}" 'tar -C /home/yans3/Documents/wppp_p0/control/dashboard -xf -'
/research/yans3/gitdoc/m5_wppp_compile_runs/p0-handoff report
systemctl --user enable --now wppp-p0-status.timer
systemctl --user start wppp-p0-status.service
systemctl --user list-timers wppp-p0-status.timer
curl -fsS http://127.0.0.1:8788/healthz
```

For collector or SSH errors, inspect `journalctl --user -u wppp-p0-status.service`. The dashboard serves its last cached observation while the next scheduled pull retries. P0's compile worker, licenses and slot locks operate independently of the dashboard.

The operator shortcut at `/research/yans3/gitdoc/m5_wppp_compile_runs/estimate_time.py` points to the installed executable at `~/.local/share/spr5-dashboards/wppp/estimate_time.py`.

For first publication, inspect the current Serve handlers and listeners before claiming a route. Existing handlers persist across service updates.

```bash
ts() { "$HOME/.local/opt/tailscale/tailscale" --socket="/run/user/$(id -u)/tailscale-userspace/tailscaled.sock" "$@"; }
ts serve status
ts serve --bg --https=443 --set-path=/wppp-jobs http://127.0.0.1:8788
ts serve --bg --https=443 --set-path=/ http://127.0.0.1:8789
ts serve status
```

Test through the tailnet origin. Follow both home links, a WPPP job detail, and a saved Remap run bookmark. The WPPP API and health endpoints should return JSON. The two interfaces have distinct titles.

```bash
origin=https://janux-spr5-yans3.taild9b448.ts.net
tailget() { curl -fsSL --max-time 12 --noproxy '' --proxy socks5h://127.0.0.1:1055 "$@"; }
tailget "$origin/"
tailget "$origin/wppp-jobs/healthz"
tailget "$origin/wppp-jobs/api/runs"
tailget "$origin/remap-jobs/healthz"
systemctl --user is-active wppp-jobs.service spr5-dashboards-home.service remap-job-hub.service
```

For service diagnostics use `journalctl --user -u wppp-jobs.service` or `journalctl --user -u spr5-dashboards-home.service`. To back out these two routes, verify their current owners with `ts serve status`, then run the scoped commands below.

```bash
ts serve --bg --https=443 --set-path=/ off
ts serve --bg --https=443 --set-path=/wppp-jobs off
systemctl --user disable --now spr5-dashboards-home.service wppp-jobs.service
tailget "$origin/remap-jobs/healthz"
```
