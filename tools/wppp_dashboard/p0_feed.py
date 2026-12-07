"""Pull P0's read-only summary once, and merge its cached rows into the board."""
import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import subprocess
import sys
import tempfile

from estimate_time import chicago_time, instant
from runs import ACTIVE, branches, read, utc

POLL_SECONDS = 60


def pull(path, handoff, repo):
    try:
        old = read(path)
    except (ValueError, OSError) as exc:
        logging.warning("Cannot reuse cached P0 data: %s", exc)
        old = {}
    checked = utc()
    cache = dict(old, checked=checked)
    try:
        response = subprocess.run([handoff, "report"], check=True, capture_output=True,
                                  text=True, timeout=30)
        report = json.loads(response.stdout)
        if (report["version"] != 1 or report["site"] != "p0"
                or not isinstance(report["runs"], list) or not isinstance(report["issues"], list)
                or not instant(report["observed"])):
            raise ValueError("invalid P0 status report")
        rows = {r["id"]: dict(r, retained=True) for r in old.get("runs", [])}
        try:
            refs = branches(repo)
        except (OSError, subprocess.SubprocessError):
            refs = {}
        for row in report["runs"]:
            if row["site"] != "p0" or row["id"] != "p0-" + row["name"]:
                raise ValueError("invalid P0 run identity")
            rows[row["id"]] = dict(row, retained=False, seen=report["observed"],
                                   branch=", ".join(refs.get(row["commit"], [])))
        cache.update(runs=list(rows.values()), last_success=checked,
                     error=None, issues=report["issues"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        logging.error("P0 status pull: %s", getattr(exc, "stderr", None) or exc)
        cache["error"] = "P0 status pull failed."
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        json.dump(cache, tmp)
    Path(tmp.name).replace(path)
    return not cache["error"]


def combined(local, cache, now=None):
    now = now or datetime.now(timezone.utc)
    last = instant(cache.get("last_success"))
    error = cache.get("error")
    if not error and (not last or (now - last).total_seconds() > 2 * POLL_SECONDS):
        error = "P0 status updates are overdue." if last else "Awaiting the first P0 update."
    issues = list(local.get("issues", [])) + list(cache.get("issues", []))
    if error:
        issues.append(error + (f" Last successful P0 pull {chicago_time(cache['last_success'])}." if last else ""))
    rows = list(local["runs"])
    for saved in cache.get("runs", []):
        row = dict(saved)
        if error or row.get("retained"):
            row["retained"] = True
            if row["status"] in ACTIVE:
                row["status"] = "Last seen " + row["status"].lower()
        rows.append(row)
    rows.sort(key=lambda r: instant(r["sort_time"]) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return dict(local, runs=rows, issues=issues, p0={
        "poll_seconds": POLL_SECONDS, "checked": cache.get("checked"),
        "last_success": cache.get("last_success"),
        "status": "unavailable" if error else ("degraded" if cache.get("issues") else "ok"),
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--handoff", required=True, type=Path)
    parser.add_argument("--repo", required=True, type=Path)
    args = parser.parse_args()
    sys.exit(0 if pull(args.state, args.handoff, args.repo) else 1)
