"""Collect WPPP compile receipts from the linked worktrees on SPR5."""

import csv
import getpass
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

PHASES = {
    "ipgenerate": "IP generation",
    "syn": "Synthesis",
    "tlg": "Logic generation",
    "fit": "Fitting",
    "sta": "Timing analysis",
    "asm": "Assembly",
    "sh": "Starting Quartus",
}
RESULTS = {
    "pass": "Passed",
    "timing_fail": "Timing failed",
    "compile_fail": "Compile failed",
}
ACTIVE = {"Running", "Queued", "Finalizing"}
SCHEDULER_END = {
    "CANCELLED",
    "TIMEOUT",
    "OUT_OF_MEMORY",
    "NODE_FAIL",
    "FAILED",
    "PREEMPTED",
}


def utc(ts=None):
    return (
        datetime.now(timezone.utc)
        if ts is None
        else datetime.fromtimestamp(ts, timezone.utc)
    ).isoformat(timespec="seconds")


def read(path):
    if not path.is_file():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path.name}")
    return data


def command(*args):
    return subprocess.run(
        args, check=True, capture_output=True, text=True, timeout=8
    ).stdout


def worktrees(repo):
    records = command(
        "git", "-C", str(repo), "worktree", "list", "--porcelain", "-z"
    ).split("\0\0")
    trees = {}
    for record in records:
        fields = dict(line.partition(" ")[::2] for line in record.split("\0") if line)
        if "worktree" in fields and "bare" not in fields:
            trees[Path(fields["worktree"])] = fields.get("branch", "").removeprefix(
                "refs/heads/"
            )
    return trees


def branches(repo):
    out = command(
        "git",
        "-C",
        str(repo),
        "for-each-ref",
        "--format=%(objectname) %(refname:short)",
        "refs/heads",
    )
    refs = {}
    for line in out.splitlines():
        sha, branch = line.split(" ", 1)
        refs.setdefault(sha, []).append(branch)
    return refs


def scheduler():
    output = command(
        "squeue", "--noheader", "--user", getpass.getuser(), "--format=%i|%T|%N"
    )
    return {
        job: (state, nodes)
        for job, state, nodes in csv.reader(output.splitlines(), delimiter="|")
    }


def legacy_job(folder):
    path = folder.with_name(folder.name + ".launch.log")
    if path.is_file():
        with path.open("rb") as stream:
            match = re.search(rb"Slurm job (\d+): compile", stream.read(4096))
            if match:
                return match[1].decode()
    return ""


def observed_phase(path):
    if not path.is_file():
        return "Awaiting Quartus log", None
    # Open once per scan and walk backward to the most recent tool invocation.
    with path.open("rb") as stream:
        pos = stream.seek(0, 2)
        suffix = b""
        while pos:
            size = min(pos, 128 * 1024)
            pos -= size
            stream.seek(pos)
            data = stream.read(size) + suffix
            lines = data.split(b"\n")
            suffix = lines[0] if pos else b""
            for line in reversed(lines[1:] if pos else lines):
                match = re.match(rb"\s*Info: Command: quartus_(\w+)\b", line)
                if match and match[1].decode() in PHASES:
                    phase = PHASES[match[1].decode()]
                    if b"--quick_elab" in line:
                        phase = "Quick elaboration"
                    return phase, utc(path.stat().st_mtime)
    return "Starting Quartus", utc(path.stat().st_mtime)


def inside(worktree, value):
    p = Path(value)
    return p.resolve() if p.is_absolute() else (worktree / p).resolve()


def candidates(tree):
    logs = tree / "logs"
    found = set()
    if logs.is_dir():
        for entry in logs.iterdir():
            if entry.is_dir() and (
                (entry / "submission.json").is_file()
                or (entry / "plan.json").is_file()
                or (entry / "manifest.json").is_file()
            ):
                found.add(entry)
    reservation = read(tree / ".workflow/compile-reservation.json")
    if reservation.get("run_dir"):
        found.add(inside(tree, reservation["run_dir"]))
    return found


def simulation_counts(receipt):
    return {
        k: sum(
            g.get("case_count", 0)
            for g in receipt.get("gates", [])
            if g.get("expected_status") == k and g.get("status") == "pass"
        )
        for k in ("PASS", "XFAIL")
    }


def compile_row(tree, branch, refs, folder, queue):
    manifest, submission = (
        read(folder / "manifest.json"),
        read(folder / "submission.json"),
    )
    modern = bool(manifest.get("expected_results"))
    terminal = read(folder / "job_result.json") if modern else {}
    evidence = {}
    if modern:
        for mode, value in manifest["expected_results"].items():
            target = inside(tree, value)
            evidence[mode] = (
                target.parent,
                read(target.parent / "plan.json"),
                read(target),
            )
    else:
        plan, result = read(folder / "plan.json"), read(folder / "result.json")
        mode = plan.get("mode")
        if mode not in {"full", "quick-elab"} or not plan.get("project"):
            return None
        evidence[mode] = (folder, plan, result)
    job = str(
        submission.get("job_id")
        or terminal.get("slurm_job_id")
        or ("" if modern else legacy_job(folder))
    )
    mode = "full" if "full" in evidence else next(iter(evidence))
    active_mode = next(
        (k for k, (_, p, res) in evidence.items() if p and not res), mode
    )
    run_dir, active_plan, _ = evidence[active_mode]
    _, plan, result = evidence[mode]
    data = {**active_plan, **plan, **result}
    state, nodes = (queue or {}).get(job, ("", ""))
    raw = terminal.get("status") if modern else result.get("status")
    reason = terminal.get("reasons") or result.get("reasons") or []
    if raw in RESULTS:
        status = RESULTS[raw]
    elif state in {"PENDING", "CONFIGURING", "REQUEUED"}:
        status = "Queued"
    elif state in {"RUNNING", "COMPLETING", "SUSPENDED"}:
        status = "Finalizing" if result else "Running"
    elif state in SCHEDULER_END:
        status = "Interrupted"
    elif (
        not modern
        and (
            exit_path := folder.with_name(folder.name + "_sources").joinpath(
                "exit_code.txt"
            )
        ).is_file()
        and exit_path.read_text().strip() in {"130", "137", "143"}
    ):
        status = "Interrupted"
        reason = ["The launcher recorded an interrupted process."]
    else:
        status = "Unconfirmed"
        reason = [
            "Awaiting a submission receipt."
            if modern and not job
            else "No terminal job result or current Slurm state is available."
        ]
    ended = terminal.get("completed_at") or result.get("completed_at")
    started = data.get("started_at")
    sort_time = started or utc(
        (folder / ("manifest.json" if modern else "plan.json")).stat().st_mtime
    )
    commit = data.get("git_commit", "")
    labels = refs.get(commit, [])
    # A checkout may have changed branches since this run. Only show an exact
    # ref for a known commit; a queued run with no plan has no recorded SHA.
    source_ref = branch if branch in labels else ", ".join(labels)
    if status == "Queued":
        phase, log_time = "Waiting for allocation", None
    elif status in {"Passed", "Timing failed"}:
        phase, log_time = (
            ("Elaboration complete" if mode == "quick-elab" else "Flow complete"),
            None,
        )
    else:
        phase, log_time = observed_phase(run_dir / "quartus.log")
    receipt = read(folder / "validation.json") if modern else {}
    key = hashlib.sha256(str(folder).encode()).hexdigest()[:16]
    return dict(
        id=key,
        site="spr5",
        name=folder.name,
        worktree=tree.name,
        tree_path=str(tree),
        folder=str(folder),
        job=job,
        status=status,
        slurm=state,
        nodes=nodes,
        branch=source_ref,
        commit=commit,
        mode=" + ".join(evidence),
        phase=phase,
        phase_at=log_time,
        started=started,
        sort_time=sort_time,
        ended=ended,
        wns=result.get("setup_wns_ns"),
        tns=result.get("setup_tns_ns"),
        gate=data.get("min_wns_ns", manifest.get("min_wns_ns")),
        clock=data.get("clock_name", ""),
        simulation=receipt.get("status"),
        tests=simulation_counts(receipt),
        reasons=reason,
        quartus=data.get("quartus_version", ""),
    )


def snapshot(repo, previous):
    """Keep the last successful observations available across source outages."""
    now = utc()
    issues = []
    try:
        trees = worktrees(repo)
        refs = branches(repo)
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            **previous,
            "checked": now,
            "runs": [{**r, "retained": True} for r in previous["runs"]],
            "issues": [f"Git worktree discovery unavailable ({type(exc).__name__})."],
        }
    try:
        queue = scheduler()
    except (OSError, subprocess.SubprocessError, ValueError):
        queue = None
        issues.append("Slurm is unavailable. Live job state is unconfirmed.")
    rows = {r["id"]: {**r, "retained": True} for r in previous.get("runs", [])}
    for tree, branch in trees.items():
        if not tree.is_dir():
            issues.append(f"Worktree unavailable: {tree.name}.")
            continue
        try:
            found = candidates(tree)
        except (OSError, ValueError) as exc:
            issues.append(f"Cannot scan {tree.name} ({type(exc).__name__}).")
            continue
        # Reservations can also designate a custom run directory.
        found.update(
            Path(r["folder"])
            for r in rows.values()
            if r.get("tree_path") == str(tree) and Path(r["folder"]).is_dir()
        )
        for folder in sorted(found):
            try:
                row = compile_row(tree, branch, refs, folder, queue)
                if row:
                    rows[row["id"]] = {**row, "seen": now, "retained": False}
            except (OSError, ValueError, KeyError, TypeError) as exc:
                issues.append(
                    f"Unable to read {tree.name}/{folder.name} ({type(exc).__name__})."
                )
    return {
        "checked": now,
        "refreshed": now,
        "issues": issues,
        "runs": sorted(rows.values(), key=lambda r: r["sort_time"], reverse=True),
    }
