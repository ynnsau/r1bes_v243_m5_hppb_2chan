"""Read-only SPR5 WPPP compile dashboard, behind Tailscale Serve."""

import argparse
import json
import logging
import math
import threading
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from estimate_time import (
    CENTRAL, chicago_time, duration, estimate, estimated_end, history, instant,
)
from runs import ACTIVE, read, snapshot, utc
from p0_feed import combined

PREFIX = "/wppp-jobs"
HERE = Path(__file__).resolve().parent
REFRESH = 30


def h(value):
    return escape(str(value), quote=True)


def local_iso(value):
    dt = instant(value)
    return dt.astimezone(CENTRAL).isoformat() if dt else None


def dashboard_view(data):
    """Prepare the public view while keeping the collected receipts intact."""
    rows = data["runs"]
    samples = history(rows, site="spr5")
    typical = estimate(samples) if samples else None
    public_rows = []
    for row in rows:
        site = row.get("site", "spr5")
        public = dict(row, site=site, typical_seconds=None, estimated_end=None)
        for key in ("started", "ended", "phase_at", "seen", "sort_time"):
            public[key] = local_iso(row.get(key))
        if row["mode"] == "full" and not row.get("retained") and not row.get("ended"):
            if row["status"] == "Queued":
                recent = history(rows, site=site)
                public["typical_seconds"] = estimate(recent) if recent else None
            elif row["status"] == "Running":
                start = instant(row.get("started"))
                prior = history(rows, start, site=site) if start else []
                if prior:
                    seconds = estimate(prior)
                    public["typical_seconds"] = seconds
                    public["estimated_end"] = estimated_end(start, seconds)
        public_rows.append(public)
    public_data = dict(
        data, runs=public_rows, checked=local_iso(data.get("checked")),
        refreshed=local_iso(data.get("refreshed")), timezone=CENTRAL.key,
        typical_seconds=typical, sample_count=len(samples),
    )
    if "p0" in data:
        public_data["p0"] = {**data["p0"], **{
            k: local_iso(data["p0"].get(k)) for k in ("last_success", "checked")
        }}
    return public_data


def forecast(row, checked):
    if row.get("estimated_end"):
        end = row["estimated_end"]
        now = instant(checked)
        label = "Past typical finish" if now and now > instant(end) else "Typical finish"
        return (label, chicago_time(end, round_minute=True))
    if row.get("typical_seconds") is not None:
        return ("Typical compile time", duration(row["typical_seconds"]) + " from start")
    return None


def ns(value):
    return (
        f"{value:,.3f}"
        if isinstance(value, (int, float)) and math.isfinite(value)
        else "—"
    )


def badge(state):
    tone = {
        "Running": "live",
        "Queued": "waiting",
        "Finalizing": "live",
        "Passed": "good",
        "Timing failed": "warning",
        "Compile failed": "bad",
        "Interrupted": "bad",
    }.get(state, "neutral")
    return f'<span class="status {tone}"><i></i>{h(state)}</span>'


def sim(r):
    if not r["simulation"]:
        return "Unrecorded"
    return "Passed" if r["simulation"] == "pass" else h(r["simulation"].title())


def page(title, body, checked):
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="{REFRESH}"><title>{h(title)}</title><link rel="stylesheet" href="{PREFIX}/app.css"></head>
<body><header><nav aria-label="Breadcrumb"><a href="/" class="brand"><i class="mark" aria-hidden="true"></i>SPR5</a><span class="divider">/</span><a href="{PREFIX}/">WPPP Jobs</a></nav></header>
<main>{body}</main><footer><span>SPR5 · WPPP</span><span>Checked {h(chicago_time(checked))} · Refreshes every {REFRESH}s</span></footer></body></html>'''


def issues(data):
    notes = data.get("issues", [])
    if notes:
        return (
            '<aside class="notice" role="status">'
            + h(" ".join(notes))
            + "</aside>"
        )
    return ""


def job_label(r):
    if r.get("site") == "p0":
        mode = "Full fit" if r["mode"] == "full" else "Quick elaboration"
        return f"P0 · {r['slot']} · {mode}"
    return "SPR5 · " + ("Job " + r["job"] if r["job"] else r["name"])


def row_markup(r, checked):
    source = r["branch"] or "Branch unrecorded"
    if r["commit"]:
        source += f" · {r['commit'][:9]}"
    retained = (
        f"<small>Last seen {h(chicago_time(r.get('seen')))}</small>"
        if r.get("retained")
        else ""
    )
    scheduler_status = (
        f"<small>Slurm {h(r['slurm'].lower())}</small>" if r["slurm"] else ""
    )
    prediction = forecast(r, checked)
    timing = f"<small>{h(prediction[0])} · {h(prediction[1])}</small>" if prediction else ""
    return f'''<tr><td data-label="Job"><a class="job" href="{PREFIX}/runs/{h(r["id"])}">{h(job_label(r))}</a>
<small class="source" title="{h(source)}">{h(source)}</small></td><td data-label="Status">{badge(r["status"])}{scheduler_status}{retained}</td>
<td data-label="Stage">{h(r["phase"])}</td><td data-label="Simulation">{sim(r)}</td><td data-label="WNS (ns)" class="num">{ns(r["wns"])}</td>
<td data-label="TNS (ns)" class="num">{ns(r["tns"])}</td><td data-label="Started (Chicago)">{h(chicago_time(r["started"]))}{timing}</td></tr>'''


def board(data, view):
    rows = data["runs"]
    active = [r for r in rows if r["status"] in ACTIVE and not r.get("retained")]
    filtered = {
        "all": rows,
        "active": active,
        "finished": [
            r
            for r in rows
            if r["status"]
            in {"Passed", "Timing failed", "Compile failed", "Interrupted"}
        ],
    }
    view = view if view in filtered else "all"
    tabs = "".join(
        f'<a class="tab" {"aria-current=page" if key == view else ""} href="{PREFIX}/?view={key}">{label} <b>{len(filtered[key])}</b></a>'
        for key, label in (
            ("all", "All runs"),
            ("active", "Active"),
            ("finished", "Finished"),
        )
    )
    table = (
        "".join(row_markup(r, data.get("checked")) for r in filtered[view])
        or '<tr><td colspan="7" class="empty">No runs in this view.</td></tr>'
    )
    summary = ""
    if data.get("typical_seconds") is not None:
        count = data["sample_count"]
        builds = "build" if count == 1 else "builds"
        summary = (
            f"<p>SPR5 typical full compile time <strong>{duration(data['typical_seconds'])}</strong>"
            f" · median of {count} completed {builds}</p>"
        )
    p0 = data.get("p0", {})
    if p0.get("last_success"):
        summary += f"<p>P0 last updated {h(chicago_time(p0['last_success']))} · every {p0['poll_seconds']}s</p>"
    body = f"""<div class="heading"><h1>WPPP Jobs</h1><span class="device">m5_hppb_2chan</span></div>{issues(data)}{summary}
<nav class="tabs" aria-label="Compile filters">{tabs}</nav><div class="surface"><table><thead><tr><th>Job / source</th><th>Status</th><th>Compile stage</th><th>Simulation</th><th class="num">WNS <em>ns</em></th><th class="num">TNS <em>ns</em></th><th>Started <em>Chicago</em></th></tr></thead><tbody>{table}</tbody></table></div>"""
    return page("WPPP Jobs", body, data.get("checked"))


def detail(data, r):
    def fields(items):
        return (
            "<dl>"
            + "".join(
                f"<div><dt>{h(label)}</dt><dd>{h(value if value not in ('', None) else '—')}</dd></div>"
                for label, value in items
            )
            + "</dl>"
        )

    run_details = [
        ("Execution site", r.get("site", "spr5").upper()),
        ("Run directory", r["folder"]),
        ("Worktree", r["worktree"]),
        ("Branch pointing to commit", r["branch"]),
        ("Commit", r["commit"]),
        ("Compile mode", r["mode"]),
        ("Toolchain", r["quartus"]),
        ("Started", chicago_time(r["started"])),
    ]
    if r.get("site") == "p0":
        run_details.extend([("Compile slot", r["slot"]), ("User service", r["unit"]),
                            ("Service state at observation", r["unit_state"]),
                            ("Last observed", chicago_time(r.get("seen")))])
    else:
        run_details.extend([("Slurm job", r["job"]), ("Current Slurm state", r["slurm"]),
                            ("Allocated node", r["nodes"])])
    prediction = forecast(r, data.get("checked"))
    if prediction:
        run_details.append(prediction)
    if r["ended"] or not prediction:
        run_details.append(("Finished", chicago_time(r["ended"])))
    meta = fields(run_details)
    tests = r["tests"]
    if r["simulation"]:
        sim_text = f"{sim(r)} · {tests['PASS']} functional passes, {tests['XFAIL']} expected failures"
    else:
        sim_text = "No validation receipt for this compile"
    metrics = fields(
        [
            ("Worst setup slack (ns)", ns(r["wns"])),
            ("Total negative slack (ns)", ns(r["tns"])),
            ("Required WNS (ns)", ns(r["gate"])),
            ("Clock", r["clock"]),
            ("Simulation", sim_text),
        ]
    )
    title = job_label(r)
    notes = "".join(f"<p>{h(msg)}</p>" for msg in r["reasons"])
    if r.get("retained"):
        notes += f"<p>Historical snapshot last seen {h(chicago_time(r['seen']))}.</p>"
    body = f'''<a class="back" href="{PREFIX}/">← All WPPP runs</a><div class="heading"><h1>{h(title)}</h1>{badge(r["status"])}</div>
<p class="run-name">{h(r["name"])}</p>{issues(data)}<section class="phase"><h2>Compile stage</h2><strong>{h(r["phase"])}</strong>{notes}</section>
<div class="detail-grid"><section class="panel"><h2>Timing and validation</h2>{metrics}</section><section class="panel"><h2>Run details</h2>{meta}</section></div>'''
    return page(title + " · WPPP Jobs", body, data.get("checked"))


class Catalog:
    def __init__(self, repo, state):
        self.repo, self.path = repo, state
        try:
            old = read(state)
        except (ValueError, OSError):
            old = {}
        self.data = (
            old
            if isinstance(old.get("runs"), list)
            else {"runs": [], "issues": [], "refreshed": None}
        )

    def refresh(self):
        try:
            data = snapshot(self.repo, self.data)
            self.data = data
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(self.path)
        except Exception:
            logging.exception("WPPP refresh failed")
            self.data = {
                **self.data,
                "checked": utc(),
                "issues": ["Latest refresh failed. Showing the previous snapshot."],
            }

    def background(self):
        while True:
            time.sleep(REFRESH)
            self.refresh()


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.serve(head=True)

    def do_GET(self):
        self.serve(head=False)

    def serve(self, head):
        url = urlsplit(self.path)
        path = url.path
        local = self.server.catalog.data
        if self.server.p0_state:
            try:
                cache = read(self.server.p0_state)
            except (ValueError, OSError):
                cache = {"error": "Cannot read the cached P0 status."}
            local = combined(local, cache)
        data = dashboard_view(local)
        code = 200
        content = "text/html; charset=utf-8"
        if path == "/":
            args = parse_qs(url.query)
            body = board(data, args.get("view", ["all"])[0])
        elif path == "/app.css":
            body = (HERE / "app.css").read_text()
            content = "text/css; charset=utf-8"
        elif path in {"/healthz", "/api/runs"}:
            content = "application/json; charset=utf-8"
            body = json.dumps(
                data
                if path == "/api/runs"
                else {
                    "status": "degraded" if data["issues"] else "ok",
                    "runs": len(data["runs"]),
                    "checked": data.get("checked"),
                    "refreshed": data.get("refreshed"),
                    "timezone": data["timezone"],
                    "p0": data.get("p0"),
                    "issues": data["issues"],
                }
            )
        elif path.startswith("/runs/") and (
            run := next((r for r in data["runs"] if r["id"] == path[6:]), None)
        ):
            body = detail(data, run)
        else:
            code = 404
            body = page(
                "Run not found",
                f'<h1>Page not found</h1><a href="{PREFIX}/">Return to WPPP Jobs</a>',
                data.get("checked"),
            )
        payload = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.end_headers()
        if not head:
            try:
                self.wfile.write(payload)
            except (ConnectionResetError, BrokenPipeError):
                pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--p0-state", type=Path)
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    catalog = Catalog(args.repo, args.state)
    catalog.refresh()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.catalog = catalog
    server.p0_state = args.p0_state
    threading.Thread(target=catalog.background, daemon=True).start()
    server.serve_forever()
