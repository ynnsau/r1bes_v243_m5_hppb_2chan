#!/usr/bin/env python3
"""Record and notify one asynchronous SPR5 compile from gated Quartus results."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from workflow_guard import (finish_reservation, quartus_lock, read_json, require_same,
                            source_manifest, utc_now, validate_receipt, write_json)


def notify(manifest: dict, event: str, priority: str, status: str, body: str) -> None:
    if not manifest["notify"]:
        return
    run_dir = Path(manifest["run_dir"])
    job_id = os.environ.get("SLURM_JOB_ID", "unknown")
    try:
        subprocess.run(
            [sys.executable, manifest["notify_tool"],
             "--event", event, "--priority", priority,
             "--name", f"SPR5 compile {run_dir.name}", "--status", status,
             "--detail", f"slurm_job_id={job_id}",
             "--log", str(run_dir / f"slurm-{job_id}.out"),
             "--log", str(run_dir / f"slurm-{job_id}.err"),
             "--log", str(run_dir / "job_result.json"), "--body", body],
            cwd=manifest["repo"], check=False, timeout=45,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"warning: compile notification unavailable: {exc}", file=sys.stderr)


def execute(manifest: dict) -> int:
    repo, run_dir = Path(manifest["repo"]), Path(manifest["run_dir"])
    audit = {"status": "fail", "started_at": utc_now(), "token": manifest["token"]}
    rc = 1
    try:
        with quartus_lock(repo, manifest["token"]) as lock_fd:
            expected = read_json(Path(manifest["source_manifest"]))
            before = source_manifest(repo)
            write_json(run_dir / "sources.started.json", before)
            require_same(expected, before, "Batch start")
            validate_receipt(read_json(Path(manifest["validation_receipt"])), before)
            audit["start"] = "pass"
            env = dict(os.environ)
            for key in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES"):
                env.pop(key, None)
            env.update(WPPP_COMPILE_TOKEN=manifest["token"], WPPP_QUARTUS_LOCK_FD=str(lock_fd))
            try:
                rc = subprocess.run(["make", *manifest["make_args"]], cwd=repo, env=env,
                                    pass_fds=(lock_fd,), check=False).returncode
            finally:
                after = source_manifest(repo)
                write_json(run_dir / "sources.finished.json", after)
                require_same(expected, after, "Batch completion")
            audit.update(status="pass", finish="pass")
    except (OSError, RuntimeError) as exc:
        audit["reason"] = str(exc)
        print(f"Compile source/lock guard: {exc}", file=sys.stderr)
        rc = rc or 1
    finally:
        audit["completed_at"] = utc_now()
        write_json(run_dir / "source_audit.json", audit)
    return rc


def finish(manifest: dict, started_ns: int, make_rc: int) -> int:
    reasons, timing_reasons, results = [], [], {}
    try:
        audit_path = Path(manifest["run_dir"]) / "source_audit.json"
        if audit_path.stat().st_mtime_ns < started_ns:
            raise RuntimeError("Source audit predates this batch job")
        audit = read_json(audit_path)
        if audit.get("token") != manifest["token"]:
            raise RuntimeError("Source audit reservation token does not match this submission")
        if audit.get("status") != "pass":
            reasons.append("Source/lock guard failed: " + audit.get("reason", "incomplete audit"))
    except (RuntimeError, OSError) as exc:
        reasons.append(str(exc))
    for mode, raw_path in manifest["expected_results"].items():
        path = Path(raw_path)
        try:
            if path.stat().st_mtime_ns < started_ns:
                raise ValueError("result predates this batch job")
            result = read_json(path)
            if result.get("mode") != mode:
                raise ValueError("result mode does not match requested target")
            status = result.get("status")
            if status not in {"pass", "compile_fail", "timing_fail"}:
                raise ValueError("unrecognized gated result status")
            results[mode] = {"path": str(path), "status": status,
                             "setup_wns_ns": result.get("setup_wns_ns"),
                             "min_wns_ns": manifest["min_wns_ns"] if mode == "full" else None}
            if status == "compile_fail" or result.get("returncode") != 0:
                reasons.append(f"{mode}: " + "; ".join(result.get("reasons") or ["Quartus compile failed"]))
                continue
            if mode == "full":
                wns = result.get("setup_wns_ns")
                if not isinstance(wns, (int, float)) or not math.isfinite(wns):
                    raise ValueError("full compile has no finite measured setup WNS")
                threshold = manifest["min_wns_ns"]
                if wns < threshold or status == "timing_fail":
                    timing_reasons.append(f"full: setup WNS {wns:.3f} ns missed the {threshold:.3f} ns gate")
            elif status != "pass":
                reasons.append(f"{mode}: unexpected result status {status}")
        except (OSError, ValueError, TypeError, RuntimeError, AttributeError) as exc:
            reasons.append(f"{mode}: no usable fresh gated result at {path}: {exc}")
    if make_rc and not reasons and not timing_reasons:
        reasons.append(f"make/setup exited with status {make_rc}")
    status = "compile_fail" if reasons else "timing_fail" if timing_reasons else "pass"
    all_reasons = reasons + timing_reasons
    final = {
        "schema_version": 1, "status": status, "make_returncode": make_rc,
        "slurm_job_id": os.environ.get("SLURM_JOB_ID"),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "results": results, "reasons": all_reasons,
        "source_audit": str(Path(manifest["run_dir"]) / "source_audit.json"),
        "validation_receipt": manifest["validation_receipt"],
    }
    destination = Path(manifest["run_dir"]) / "job_result.json"
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(final, indent=2) + "\n")
    temporary.replace(destination)
    timing = "; ".join(
        f"{mode}: setup WNS={row['setup_wns_ns']} ns, gate={row['min_wns_ns']} ns"
        for mode, row in results.items() if mode == "full"
    )
    body = f"SPR5 Quartus {status}. {timing}"
    if all_reasons:
        body += " " + " | ".join(all_reasons)
    print(body)
    print(f"Batch result: {destination}")
    event, priority = {
        "pass": ("compile-finish", "mid"),
        "timing_fail": ("timing-error", "high"),
        "compile_fail": ("compile-error", "high"),
    }[status]
    notify(manifest, event, priority, status.upper(), body)
    return 0 if status == "pass" else 1


def main() -> int:
    action, raw_manifest = sys.argv[1:3]
    manifest = json.loads(Path(raw_manifest).read_text())
    if action == "start":
        notify(manifest, "compile-start", "mid", "START",
               "SPR5 allocation started; loading Quartus 25.3 and running the requested compile. "
               f"Full-compile setup WNS gate: {manifest['min_wns_ns']:.3f} ns.")
        return 0
    if action == "execute":
        return execute(manifest)
    if action == "finish":
        try:
            return finish(manifest, int(sys.argv[3]), int(sys.argv[4]))
        finally:
            try:
                finish_reservation(Path(manifest["repo"]), manifest["token"])
            except RuntimeError as exc:
                print(f"warning: reservation retained for compile-release: {exc}", file=sys.stderr)
    raise ValueError(f"unknown action: {action}")


if __name__ == "__main__":
    raise SystemExit(main())
