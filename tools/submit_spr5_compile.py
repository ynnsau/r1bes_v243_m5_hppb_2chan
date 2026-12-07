#!/usr/bin/env python3
"""Submit a content-bound compile once, or inspect/release its reservation."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import uuid

from workflow_guard import (archive_sources, assert_reservation_access, finish_reservation,
                            quartus_lock, read_json, reservation_path, scheduler_state,
                            source_manifest, state_lock, utc_now, validate_receipt, write_json)


def make_manifest(repo: Path, run_dir: Path, args: list[str]) -> dict:
    allowed = {"quartus-full", "quartus-quick", "quartus-preflight", "quartus-ip-check", "quartus-ip-plan"}
    variables = {"MIN_WNS", "CLOCK_NAME", "WORKFLOW_NOTIFY", "WORKFLOW_NOTIFY_CMD", "JOBS", "FULL_COMPILE_LOG_DIR", "QUICK_LOG_DIR"}
    targets, assignments = [], {}
    for arg in args:
        if "=" in arg and not arg.startswith("-"):
            key, value = arg.split("=", 1)
            if key not in variables:
                raise RuntimeError(f"Unsupported compile assignment: {key}; source/build target overrides require a separately validated workflow")
            assignments[key] = value
        elif arg in allowed:
            targets.append(arg)
        else:
            raise RuntimeError(f"Unsupported compile argument: {arg}; use Quartus targets and supported NAME=value assignments")
    if not targets:
        args.insert(0, "quartus-full")
        targets.append("quartus-full")
    if not any(target in {"quartus-full", "quartus-quick"} for target in targets):
        raise RuntimeError("Compile handoff requires quartus-full or quartus-quick; run read-only preflight targets with make")
    try:
        # Reports use 0.001 ns increments and MIN_WNS is inclusive.
        min_wns = float(assignments.get("MIN_WNS", "-0.799"))
    except ValueError as exc:
        raise RuntimeError("MIN_WNS must be numeric") from exc
    if not math.isfinite(min_wns):
        raise RuntimeError("MIN_WNS must be finite")
    notify = assignments.get("WORKFLOW_NOTIFY", os.environ.get("WORKFLOW_NOTIFY", "1"))
    if notify not in {"0", "1"}:
        raise RuntimeError("WORKFLOW_NOTIFY must be 0 or 1")
    notify_tool = Path(assignments.get("WORKFLOW_NOTIFY_CMD", os.environ.get("WORKFLOW_NOTIFY_CMD", "tools/send_workflow_ping.py")))
    if not notify_tool.is_absolute():
        notify_tool = repo / notify_tool
    results = {}
    for target, variable, leaf, mode in (("quartus-full", "FULL_COMPILE_LOG_DIR", "full", "full"), ("quartus-quick", "QUICK_LOG_DIR", "quick", "quick-elab")):
        path = Path(assignments.get(variable, str(run_dir / leaf)))
        if not path.is_absolute():
            path = repo / path
        path = path.resolve()
        if path.exists() and any(path.iterdir()):
            raise RuntimeError(f"Compile result directory must be new or empty: {path}")
        args.append(f"{variable}={path}")
        if target in targets:
            results[mode] = str(path / "result.json")
    args.extend([f"MIN_WNS={min_wns}", "JOBS=20", "WORKFLOW_NOTIFY=0"])
    return {"schema_version": 2, "repo": str(repo), "run_dir": str(run_dir),
            "make_args": args, "expected_results": results, "min_wns_ns": min_wns,
            "notify": notify == "1", "notify_tool": str(notify_tool), "token": uuid.uuid4().hex}


def submit(repo: Path, args: list[str]) -> int:
    if os.environ.get("WPPP_SPR5_COMPILE_JOB") == "1":
        raise RuntimeError("A compile batch job cannot recursively submit another compile")
    raw_dir = os.environ.get("WPPP_COMPILE_RUN_DIR", f"logs/spr5_compile_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}_{os.getpid()}")
    run_dir = (repo / raw_dir).resolve()
    manifest = make_manifest(repo, run_dir, args)
    receipt_path = Path(os.environ.get("WPPP_VALIDATION_RECEIPT", str(repo / "logs/validation/latest.json"))).resolve()
    with state_lock(repo):
        with quartus_lock(repo):
            sources = source_manifest(repo)
            receipt = read_json(receipt_path)
            validate_receipt(receipt, sources)
            run_dir.mkdir(parents=True, exist_ok=False)
            write_json(run_dir / "validation.json", receipt)
            write_json(run_dir / "sources.submitted.json", sources)
            archive_sources(repo, sources, run_dir / "sources.tar.gz")
            manifest.update(validation_receipt=str(run_dir / "validation.json"),
                            source_manifest=str(run_dir / "sources.submitted.json"),
                            source_archive=str(run_dir / "sources.tar.gz"))
            write_json(run_dir / "manifest.json", manifest)
            reservation = {"token": manifest["token"], "run_dir": str(run_dir), "created_at": utc_now(), "state": "submitting"}
            write_json(reservation_path(repo), reservation)
    command = ["sbatch", "--parsable", "--export=ALL", "--partition=def", "--nodelist=janux-spr5.csl.illinois.edu", "--job-name=wppp-compile", "--ntasks=1", "--cpus-per-task=20", "--mem=60G", f"--chdir={repo}", f"--output={run_dir}/slurm-%j.out", f"--error={run_dir}/slurm-%j.err", str(repo / "tools/spr5_compile_job.sh"), str(run_dir / "manifest.json")]
    try:
        response = subprocess.run(command, cwd=repo, capture_output=True, text=True, check=False, timeout=60)
    except OSError:
        finish_reservation(repo, manifest["token"])
        raise
    except subprocess.TimeoutExpired as exc:
        # An accepted request can outlive a broken client connection; fail closed.
        raise RuntimeError(f"sbatch timed out; reservation retained because submission outcome is unknown: {run_dir}") from exc
    (run_dir / "sbatch.stdout").write_text(response.stdout)
    (run_dir / "sbatch.stderr").write_text(response.stderr)
    if response.returncode:
        finish_reservation(repo, manifest["token"])
        raise RuntimeError(f"sbatch submission failed ({response.returncode}); reservation released; see {run_dir}/sbatch.stderr")
    job_id = response.stdout.strip().split(";", 1)[0]
    if not job_id.isdigit():
        raise RuntimeError(f"Unexpected sbatch response; reservation retained because job identity is unknown; see {run_dir}/sbatch.stdout")
    paths = {"job_id": job_id, "manifest": str(run_dir / "manifest.json"), "stdout": str(run_dir / f"slurm-{job_id}.out"), "stderr": str(run_dir / f"slurm-{job_id}.err"), "job_result": str(run_dir / "job_result.json"), "quartus_results": manifest["expected_results"]}
    write_json(run_dir / "submission.json", paths)
    with state_lock(repo):
        path = reservation_path(repo)
        if path.exists() and read_json(path).get("token") == manifest["token"]:
            reservation.update(job_id=job_id, state="submitted")
            write_json(path, reservation)
    print(f"Submitted SPR5 compile job {job_id}; control returned immediately.")
    for label in ("manifest", "stdout", "stderr", "job_result"):
        print(f"{label}: {paths[label]}")
    for mode, path in paths["quartus_results"].items():
        print(f"Quartus {mode} result: {path}")
    print("Notification owner: Slurm batch job; no polling monitor started.")
    return 0


def status(repo: Path, release: bool) -> int:
    with state_lock(repo):
        path = reservation_path(repo)
        if not path.exists():
            print("No compile reservation for this worktree.")
            return 0
        reservation = read_json(path)
        state = scheduler_state(str(reservation.get("job_id", "")))
        print(json.dumps({"reservation": reservation, "scheduler": state}, indent=2))
        if not release:
            return 0 if state["state"] != "unknown" else 1
        if state["state"] not in {"terminal", "absent"}:
            raise RuntimeError("Reservation retained: release requires a confirmed terminal or absent Slurm job")
        with quartus_lock(repo, reservation["token"]):
            path.unlink()
        print("Released completed/cancelled compile reservation; no job was cancelled.")
        return 0


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    try:
        action = sys.argv[1]
        if action == "compile":
            return submit(repo, sys.argv[2:])
        if action in {"compile-status", "compile-release"}:
            if len(sys.argv) != 2:
                raise RuntimeError(f"{action} accepts no additional arguments")
            return status(repo, action == "compile-release")
        raise RuntimeError(f"Unknown action: {action}")
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"SPR5 workflow: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
