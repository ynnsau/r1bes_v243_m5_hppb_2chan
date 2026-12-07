#!/usr/bin/env python3
"""Estimate SPR5 WPPP full-build duration from the read-only WPPP Jobs feed."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from statistics import mean, median
from urllib.request import ProxyHandler, build_opener
from zoneinfo import ZoneInfo

FEED = "http://127.0.0.1:8788/api/runs"
CENTRAL = ZoneInfo("America/Chicago")
COMPLETED = {"Passed", "Timing failed"}


def instant(value):
    """Return an absolute instant from an offset-bearing receipt or API time."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None


def chicago_time(value, *, round_minute=False):
    dt = instant(value)
    if dt is None:
        return "—"
    if round_minute:
        dt += timedelta(seconds=30)
    return dt.astimezone(CENTRAL).strftime("%b %d, %Y · %I:%M %p %Z")


def history(rows, cutoff=None, *, site="spr5"):
    # A retained dashboard row can refer to the same Slurm job as a moved run.
    by_job = {}
    for row in rows:
        if row.get("site", "spr5") != site:
            continue
        if row["mode"] != "full" or row["status"] not in COMPLETED:
            continue
        start = instant(row.get("started"))
        end = instant(row.get("ended"))
        if start and end and end > start and (cutoff is None or end <= cutoff):
            job = row.get("job") or row["id"]
            sample = (end, job, (end - start).total_seconds())
            if job not in by_job or end > by_job[job][0]:
                by_job[job] = sample
    return sorted(by_job.values())[-5:]


def estimate(samples, method="typical"):
    seconds = [duration for _, _, duration in samples]
    if method == "recent":
        return mean(seconds[-2:])
    if method == "budget":
        return 300 * math.ceil(max(seconds) / 300)
    return median(seconds)


def duration(seconds):
    hours, minutes = divmod(int(seconds / 60 + 0.5), 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def estimated_end(start, seconds):
    return (start + timedelta(seconds=seconds)).astimezone(CENTRAL).isoformat()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", help="estimate a finish from history available at Quartus start")
    parser.add_argument(
        "--method", choices=("typical", "recent", "budget"), default="typical",
        help="default: typical (median of up to five full builds)",
    )
    args = parser.parse_args()
    try:
        with build_opener(ProxyHandler({})).open(FEED, timeout=5) as response:
            feed = json.load(response)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Cannot read the SPR5 WPPP dashboard at {FEED}: {exc}\n")
    for issue in feed.get("issues", []):
        print(f"Dashboard notice: {issue}")

    start = None
    if args.job:
        matches = (r for r in feed["runs"] if r.get("job") == args.job and r["mode"] == "full")
        job = min(matches, key=lambda r: bool(r.get("retained")), default=None)
        if job is None:
            parser.exit(1, f"No full WPPP compile with job ID {args.job} in the dashboard.\n")
        if job["status"] != "Queued":
            start = instant(job.get("started"))
            if start is None:
                parser.exit(1, f"Job {args.job} has no recorded Quartus start time.\n")
        print(f"Job {args.job} ({job['status']})")
    samples = history(feed["runs"], start)
    if not samples:
        parser.exit(1, "No completed full builds available for this estimate.\n")
    print("History (oldest first): " + ", ".join(f"{job} {duration(sec)}" for _, job, sec in samples))
    seconds = estimate(samples, args.method)
    print(f"{args.method.capitalize()} compile time: {duration(seconds)}")
    if start:
        finish = estimated_end(start, seconds)
        print(f"Estimated finish: {chicago_time(finish, round_minute=True)}")
    elif args.job:
        print("Estimated finish available when Quartus starts.")


if __name__ == "__main__":
    main()
