#!/usr/bin/env python3
"""Run the maintained gates sequentially and issue content-bound PASS evidence."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

from workflow_guard import read_json, require_same, source_manifest, utc_now, write_json

# target, suite output variable, expected case count, summary status/case status
GATES = (
    ("test-tools", None, 0, None, None),
    ("sim-full", "FULL_LOG_DIR", 11, "pass", "PASS"),
    ("sim-repro", "REPRO_LOG_DIR", 1, "pass", "PASS"),
    ("sim-integration-full", "FULL_LOG_DIR", 5, "pass", "PASS"),
    ("sim-integration-stress", "STRESS_LOG_DIR", 4, "pass", "PASS"),
    ("sim-axi-controls", "AXI_CONTROL_LOG_DIR", 14, "pass", "PASS"),
    ("sim-axi-repro", "AXI_REPRO_LOG_DIR", 7, "pass", "PASS"),
    ("sim-integration-atc", "ATC_LOG_DIR", 6, "pass", "PASS"),
    ("sim-shared480", "SHARED480_LOG_DIR", 47, "pass", "PASS"),
    ("sim-atc-directed", "ATC_DIRECTED_LOG_DIR", 17, "pass", "PASS"),
)


def check_summary(path: Path, count: int, status: str, case_status: str) -> dict:
    summary = read_json(path)
    results = summary.get("results", [])
    names = [case.get("name") for case in results]
    if summary.get("status") != status or len(results) != count or len(set(names)) != count or any(not name for name in names) or any(case.get("status") != case_status for case in results):
        raise RuntimeError(f"Unexpected gate evidence in {path}: expected {count} distinct {case_status} cases")
    return summary


def run_validation(repo: Path, run_dir: Path, jobs: int, notify: int) -> int:
    run_dir.mkdir(parents=True, exist_ok=False)
    before = source_manifest(repo)
    write_json(run_dir / "sources.before.json", before)
    receipt = {"schema_version": 1, "status": "running", "started_at": utc_now(),
               "repo": str(repo), "run_dir": str(run_dir), "gates": [], "sources_before": before}
    write_json(run_dir / "validation.json", receipt)
    # Each gate recompiles its libraries; no concurrent suites share them.
    import fcntl
    lock_path = repo / ".workflow" / "validation.lock"
    lock_path.parent.mkdir(exist_ok=True)
    env = dict(os.environ)
    # Historical RTL overrides are for standalone investigations only.
    env["MUX_RTL_ROOT"] = str(repo)
    for key in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES"):
        env.pop(key, None)
    try:
        with lock_path.open("a+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Another full validation owns the simulation libraries") from exc
            for target, variable, count, status, case_status in GATES:
                suite_dir = run_dir / target
                command = ["make", target, f"JOBS={jobs}", f"WORKFLOW_NOTIFY={notify}"]
                if variable:
                    command.append(f"{variable}={suite_dir}")
                log = run_dir / f"{target}.log"
                print(f"Validation: {target} -> {log}", flush=True)
                with log.open("w") as output:
                    result = subprocess.run(command, cwd=repo, env=env, stdout=output, stderr=subprocess.STDOUT, check=False)
                gate = {"target": target, "status": "fail", "returncode": result.returncode, "log": str(log)}
                receipt["gates"].append(gate)
                if result.returncode:
                    raise RuntimeError(f"{target} exited {result.returncode}; see {log}")
                if variable:
                    summary_path = suite_dir / "summary.json"
                    summary = check_summary(summary_path, count, status, case_status)
                    gate.update(summary=str(summary_path), case_count=len(summary["results"]), expected_status=case_status)
                gate["status"] = "pass"
                write_json(run_dir / "validation.json", receipt)
        after = source_manifest(repo)
        receipt["sources_after"] = after
        write_json(run_dir / "sources.after.json", after)
        require_same(before, after, "Validation run")
        receipt["status"] = "pass"
    except (OSError, RuntimeError) as exc:
        receipt["status"] = "fail"
        receipt["reason"] = str(exc)
        try:
            receipt["sources_after"] = source_manifest(repo)
            write_json(run_dir / "sources.after.json", receipt["sources_after"])
        except (OSError, RuntimeError) as capture_exc:
            receipt["capture_error"] = str(capture_exc)
        print(str(exc), file=sys.stderr)
    receipt["completed_at"] = utc_now()
    write_json(run_dir / "validation.json", receipt)
    if receipt["status"] == "pass":
        write_json(repo / "logs/validation/latest.json", receipt)
    print(f"Validation {receipt['status']}: {run_dir / 'validation.json'}")
    return 0 if receipt["status"] == "pass" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--notify", type=int, choices=(0, 1), default=0)
    args = parser.parse_args()
    repo = args.repo.resolve()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    run_dir = args.run_dir or repo / "logs/validation" / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}_{os.getpid()}"
    try:
        return run_validation(repo, run_dir.resolve(), args.jobs, args.notify)
    except (OSError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
