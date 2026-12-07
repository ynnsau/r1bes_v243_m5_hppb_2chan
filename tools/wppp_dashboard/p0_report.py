"""Report WPPP executions from P0 receipts and its local user manager."""
import json
from pathlib import Path
import subprocess

from runs import RESULTS, observed_phase, read, simulation_counts, utc

ROOT = Path("/home/yans3/Documents/wppp_p0/runs")


def unit_state(name):
    result = subprocess.run(
        ["systemctl", "--user", "show", "--property=ActiveState", "--value", "--", name],
        capture_output=True, text=True, timeout=4, check=True,
    )
    return result.stdout.strip()


def row(folder, dispatch):
    design = read(folder / "design.json")
    execution = read(folder / "execution.json")
    terminal = read(folder / "job_result.json")
    dispatch_error = read(folder / "dispatch_error.json")
    mode = {"quick": "quick-elab", "full": "full"}[dispatch["mode"]]
    build = folder / dispatch["mode"]
    plan = read(build / "plan.json")
    result = read(build / "result.json")
    receipt = read(folder / "validation.json")
    unit = dispatch["unit"]
    reasons = terminal.get("reasons") or result.get("reasons") or []
    status = RESULTS.get(terminal.get("status"))
    state = ""
    if not status:
        state = unit_state(unit)
        if dispatch_error or state == "failed":
            status = "Interrupted"
            reasons = [dispatch_error.get("error") or "The user service failed before writing a final result."]
        elif state in {"active", "activating", "deactivating"}:
            status = "Finalizing" if result else ("Running" if execution else "Queued")
        else:
            status = "Unconfirmed"
            reasons = ["No active P0 service or terminal receipt."]
    if status in {"Passed", "Timing failed"}:
        phase, phase_at = ("Flow complete" if mode == "full" else "Elaboration complete"), None
    elif status == "Queued":
        phase, phase_at = "Waiting for worker", None
    else:
        phase, phase_at = observed_phase(build / "quartus.log")
    started = plan.get("started_at") or execution.get("started")
    return dict(
        site="p0", id="p0-" + folder.name, name=folder.name, slot=dispatch["slot"],
        unit=unit, unit_state=state, worktree="source", tree_path=str(folder / "source"),
        folder=str(folder), job="", slurm="", nodes="P0", commit=design["commit"], branch="",
        mode=mode, status=status, reasons=reasons, phase=phase, phase_at=phase_at,
        started=started, sort_time=started or dispatch["submitted"],
        ended=terminal.get("finished") or terminal.get("completed_at"),
        wns=result.get("setup_wns_ns"), tns=result.get("setup_tns_ns"),
        clock=plan.get("clock_name"), gate=plan.get("min_wns_ns") if mode == "full" else None,
        quartus=plan.get("quartus_version"), simulation=receipt.get("status"),
        tests=simulation_counts(receipt),
    )


def report(root):
    rows, issues = [], []
    for folder in sorted(root.iterdir()):
        try:
            dispatch = read(folder / "dispatch.json")
            if dispatch:
                rows.append(row(folder, dispatch))
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            issues.append(f"P0 could not read {folder.name} ({type(exc).__name__}).")
    return dict(version=1, site="p0", observed=utc(), runs=rows, issues=issues)


if __name__ == "__main__":
    print(json.dumps(report(ROOT)))
