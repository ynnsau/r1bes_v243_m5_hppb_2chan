#!/usr/bin/env python3
"""Content identity and per-worktree exclusion shared by SPR5 workflows."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile

SOURCE_ROOTS = ("hardware_test_design", "intel_rtile_cxl_top_cxltyp2_ed", "wppp_sim", "wppp_integration_sim", "tools", "verification")
SOURCE_SUFFIXES = {".v", ".sv", ".vh", ".svh", ".vhd", ".vhdl", ".iv", ".qsf", ".qpf", ".qip", ".ip", ".qsys", ".sdc", ".tcl", ".mif", ".hex", ".mem", ".dat", ".srf", ".qdf", ".f", ".py", ".sh", ".stp", ".sld", ".qprs", ".ready"}
EXCLUDED_DIRS = {".git", ".workflow", ".qsys_edit", ".bpad", "xcelium.d", "INCA_libs", "WAVE", "__pycache__", "logs", "build", "qdb", "db", "incremental_db", "output_files", "support_logic", "dni", "tmp-clearbox", "work", "libraries"}
# This table is produced during compilation, rather than supplied to it.
EXCLUDED_FILES = {"hardware_test_design/cxltyp2_ed_ioaux_right_param_table.hex"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
        if not isinstance(value, dict):
            raise ValueError("expected JSON object")
        return value
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Cannot read {path}: {exc}") from exc


def source_paths(repo: Path) -> list[Path]:
    """Include ignored generated HDL too; additions/deletions change identity.

    Hash relevant source/constraint/IP/tool bytes, not git status or timestamps.
    Build databases/reports are deliberately pruned before walking.
    """
    paths = [path for path in repo.iterdir() if path.is_file() and
             (path.name == "Makefile" or path.suffix.lower() in SOURCE_SUFFIXES)]
    for name in SOURCE_ROOTS:
        root = repo / name
        if not root.is_dir():
            continue
        for directory, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS)
            for name in dirs:
                if (Path(directory) / name).is_symlink():
                    raise RuntimeError(f"Source directory symlinks are unsupported: {Path(directory) / name}")
            for filename in sorted(files):
                path = Path(directory) / filename
                if path.relative_to(repo).as_posix() in EXCLUDED_FILES:
                    continue
                if filename in {"Makefile", "sources.json"} or path.suffix.lower() in SOURCE_SUFFIXES:
                    paths.append(path)
    # Follow the active project's generated QIP dependencies as well, including
    # unusual memory/init extensions that a suffix-based walk would miss.
    qsf = repo / "hardware_test_design/cxltyp2_ed.qsf"
    if qsf.exists():
        from check_quartus_ip import parse_assignments, generated_qip, qip_references
        pending = []
        for assignment in parse_assignments(qsf):
            pending.append(assignment.path)
            if assignment.kind in {"IP_FILE", "QSYS_FILE"}:
                pending.append(generated_qip(assignment.path))
        visited = set()
        while pending:
            path = pending.pop().resolve()
            if path in visited:
                continue
            visited.add(path)
            if not path.is_relative_to(repo) or not path.exists():
                raise RuntimeError(f"Missing or external active synthesis input: {path}; prepare IP before validation")
            if path.is_dir():
                # SEARCH_PATH references: the broad source walk already hashes
                # every relevant file under the declared repository roots.
                if not any(path.is_relative_to(repo / root) for root in SOURCE_ROOTS):
                    raise RuntimeError(f"Active source search directory outside manifest roots: {path}")
                continue
            # Quartus may rewrite informational metadata; it isn't HDL/input.
            if path.suffix.lower() not in {".rpt", ".xml", ".html", ".qgsynthc", ".sopcinfo"}:
                paths.append(path)
            if path.suffix.lower() == ".qip":
                pending.extend(qip_references(path))
    return sorted(set(paths))


def source_manifest(repo: Path) -> dict:
    repo = repo.resolve()
    files = {}
    for path in source_paths(repo):
        if path.is_symlink() and not path.resolve().is_relative_to(repo):
            raise RuntimeError(f"External source symlink is unsupported: {path}")
        content = path.read_bytes()
        files[path.relative_to(repo).as_posix()] = {
            "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content),
            "mode": path.stat().st_mode & 0o777,
            **({"symlink": os.readlink(path)} if path.is_symlink() else {}),
        }
    digest = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"schema_version": 1, "policy": "wppp-source-v1", "sha256": digest, "files": files}


def require_same(expected: dict, actual: dict, label: str) -> None:
    if expected != actual:
        a, b = expected.get("files", {}), actual.get("files", {})
        changes = sorted(path for path in a.keys() | b.keys() if a.get(path) != b.get(path))
        raise RuntimeError(f"{label}: source identity changed ({', '.join(changes[:8]) or 'manifest metadata'}); rerun make sim-validate")


def archive_sources(repo: Path, manifest: dict, destination: Path) -> None:
    """Archive exactly the hashed bytes, rejecting mutation during capture."""
    with tarfile.open(destination, "w:gz") as archive:
        for relative, metadata in manifest["files"].items():
            content = (repo / relative).read_bytes()
            if hashlib.sha256(content).hexdigest() != metadata["sha256"]:
                raise RuntimeError(f"Source changed while archiving: {relative}")
            info = tarfile.TarInfo(relative)
            info.size = len(content)
            info.mode = metadata["mode"]
            archive.addfile(info, io.BytesIO(content))
    require_same(manifest, source_manifest(repo), "Source archive")


@contextmanager
def state_lock(repo: Path):
    directory = repo / ".workflow"
    directory.mkdir(exist_ok=True)
    with (directory / "state.lock").open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another workflow is updating this worktree's reservation; retry") from exc
        yield


def reservation_path(repo: Path) -> Path:
    return repo / ".workflow" / "compile-reservation.json"


def assert_reservation_access(repo: Path, token: str | None = None) -> None:
    path = reservation_path(repo)
    if path.exists():
        reservation = read_json(path)
        token = token or os.environ.get("WPPP_COMPILE_TOKEN")
        if not token or reservation.get("token") != token:
            raise RuntimeError(f"Worktree reserved for compile job {reservation.get('job_id', 'submitting')} ({reservation.get('run_dir')}); use compile-status / compile-release")


@contextmanager
def quartus_lock(repo: Path, reservation_token: str | None = None):
    """Lock compilation/IP generation; nested make runners share verified FD."""
    repo = repo.resolve()
    directory = repo / ".workflow"
    directory.mkdir(exist_ok=True)
    path = directory / "compile.lock"
    inherited = os.environ.get("WPPP_QUARTUS_LOCK_FD")
    if inherited:
        try:
            fd = int(inherited)
            actual, expected = os.fstat(fd), path.stat()
            if (actual.st_dev, actual.st_ino) != (expected.st_dev, expected.st_ino):
                raise ValueError("lock descriptor has wrong inode")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"Invalid inherited Quartus lock: {exc}") from exc
        assert_reservation_access(repo, reservation_token)
        yield fd
        return
    with path.open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another process owns this worktree's Quartus/IP lock") from exc
        assert_reservation_access(repo, reservation_token)
        yield handle.fileno()


def validate_receipt(receipt: dict, manifest: dict) -> None:
    from run_validation import GATES
    if receipt.get("schema_version") != 1 or receipt.get("status") != "pass":
        raise RuntimeError("Simulation evidence is not a completed PASS receipt; run make sim-validate")
    gates = receipt.get("gates", [])
    if [gate.get("target") for gate in gates] != [gate[0] for gate in GATES] or any(gate.get("status") != "pass" for gate in gates):
        raise RuntimeError("Simulation receipt lacks all maintained validation gates")
    if not receipt.get("completed_at"):
        raise RuntimeError("Simulation receipt has no completion time")
    require_same(receipt.get("sources_before", {}), manifest, "Simulation receipt")
    require_same(receipt.get("sources_after", {}), manifest, "Simulation completion")


def finish_reservation(repo: Path, token: str) -> None:
    with state_lock(repo):
        path = reservation_path(repo)
        if path.exists() and read_json(path).get("token") == token:
            # A cancelled shell may exit before its tool children. Keep the
            # reservation until the inherited OS lock is actually released.
            with quartus_lock(repo, token):
                path.unlink()


def scheduler_state(job_id: str) -> dict:
    """One bounded scheduler query, plus controller fallback; never sacct."""
    if not job_id.isdigit():
        return {"state": "unknown", "detail": "No confirmed Slurm job ID"}
    try:
        result = subprocess.run(["squeue", "--noheader", "--jobs", job_id, "--format=%T"], capture_output=True, text=True, timeout=10)
        rows = result.stdout.strip().splitlines()
        if result.returncode == 0 and rows:
            return {"state": "active", "slurm_state": rows[0].strip()}
        controller = subprocess.run(["scontrol", "show", "job", job_id, "--oneliner"], capture_output=True, text=True, timeout=10)
        import re
        match = re.search(r"\bJobState=(\S+)", controller.stdout)
        if controller.returncode == 0 and match:
            state = match.group(1)
            terminal = {"COMPLETED", "CANCELLED", "FAILED", "TIMEOUT", "NODE_FAIL", "OUT_OF_MEMORY", "PREEMPTED", "BOOT_FAIL", "DEADLINE", "REVOKED"}
            return {"state": "terminal" if state in terminal else "active", "slurm_state": state}
        text = controller.stdout + controller.stderr
        if result.returncode == 0 and not rows and controller.returncode != 0 and "Invalid job id specified" in text:
            return {"state": "absent", "detail": "squeue empty and Slurm controller confirms job ID absent"}
        return {"state": "unknown", "detail": "Scheduler did not establish a terminal or absent job"}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"state": "unknown", "detail": str(exc)}
