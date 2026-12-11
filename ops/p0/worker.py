#!/usr/bin/env python3
"""P0 host-side WPPP staging, dispatch and Quartus execution."""
import argparse
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

ROOT = Path("/home/yans3/Documents/wppp_p0")
REMAP = Path("/home/yans3/Documents/remap_dev")
HELPER = "/usr/local/sbin/wppp-p0-enter"
SLOTS = ("v2", "v3")


def run(*args, **kw):
    return subprocess.run(args, check=True, **kw)


def read(path):
    return json.loads(path.read_text())


def save(path, **values):
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(values, indent=2) + "\n")
    tmp.replace(path)


def now():
    return datetime.now(ZoneInfo("America/Chicago")).isoformat(timespec="seconds")


def init(directory, commit):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("expected a full Git SHA")
    directory.mkdir(mode=0o700)
    git = ["git", "--git-dir", str(ROOT / "source.git")]
    with (ROOT / "stage.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run(*git, "fetch", "--depth=1", "--no-tags", "origin", commit)
        run(*git, "worktree", "add", "--detach", directory / "source", commit)
    save(directory / "design.json", commit=commit, staged_at=now())


def verify(directory, *, staging=False):
    repo = directory / "source"
    sha = run("git", "-C", repo, "rev-parse", "HEAD", capture_output=True, text=True).stdout.strip()
    if sha != read(directory / "design.json")["commit"]:
        raise ValueError("checkout commit changed")
    run("git", "-C", repo, "diff", "--quiet", "HEAD", "--")
    sys.path.insert(0, str(repo / "tools"))
    from workflow_guard import require_same, source_manifest, validate_receipt, write_json
    manifest = source_manifest(repo)
    validate_receipt(read(directory / "validation.json"), manifest)
    run("make", "--no-print-directory", "quartus-ip-check", cwd=repo)
    submitted = directory / "sources.submitted.json"
    if staging and not submitted.exists():
        write_json(submitted, manifest)
    else:
        require_same(read(submitted), manifest, "Staged P0 sources")
    return sha


def flow_module():
    sys.path.insert(0, str(REMAP / "tools"))
    import remap_workflow
    return remap_workflow


def ready(slot):
    flow = flow_module()
    with flow.ResourceLock(slot):
        flow.check_cgroups(slot)


def submit(directory, slot, mode, notify, seed=None):
    if seed is not None and (mode != "full" or seed < 1):
        raise ValueError("a placement seed must be positive and requires a full fit")
    if not (directory / "sources.submitted.json").is_file():
        raise ValueError("stage and verify the simulation receipt before submitting")
    if (directory / "resume.json").is_file():
        origin = read(directory / "resume.json")
        if (mode, slot, seed) != ("full", origin["slot"], origin["seed"]):
            raise ValueError("a post-fit continuation must use the original slot and placement seed")
    ready(slot)
    unit = "wppp-" + directory.name + ".service"
    with (directory / "dispatch.json").open("x") as receipt:
        json.dump(dict(unit=unit, slot=slot, mode=mode, notify=notify, seed=seed, submitted=now()), receipt)
    # If the transport dies, the durable dispatch record and unit identify this attempt.
    try:
        run("systemd-run", "--user", "--unit", unit,
            "-p", "StandardOutput=append:" + str(directory / "worker.log"),
            "-p", "StandardError=append:" + str(directory / "worker.log"),
            "/usr/bin/python3", "-IB", str(Path(__file__).resolve()), "launch", directory.name)
    except (OSError, subprocess.SubprocessError) as exc:
        save(directory / "dispatch_error.json", unit=unit, error=str(exc), recorded=now())
        raise
    print(f"{unit} submitted to {slot}; results in {directory}", flush=True)


def ping(directory, event, status, message):
    if not read(directory / "dispatch.json")["notify"]:
        return
    command = directory / "source/tools/send_workflow_ping.py"
    try:
        response = subprocess.run([REMAP / "tools/local/remap_env.sh", "/usr/bin/env",
                        "TZ=America/Chicago", "WORKFLOW_PROJECT=wppp", sys.executable, command,
                        "--event", event, "--name", "P0 WPPP " + directory.name,
                        "--priority", "high" if status.endswith("fail") else "mid",
                        "--status", status, "--body", message, "--log", str(directory / "worker.log"),
                        "--strict"], cwd=directory / "source", timeout=45, check=False)
        save(directory / (event + ".ping.json"), returncode=response.returncode, attempted=now())
    except (OSError, subprocess.TimeoutExpired) as exc:
        save(directory / (event + ".ping.json"), error=str(exc), attempted=now())
        print(f"Notification unavailable: {exc}", flush=True)


def check_license(directory):
    # FlexNet follows the short lmgrd hostname advertised by the server.
    # Preserve the existing search list for other tools inside this job.
    search = os.environ.get("LOCALDOMAIN")
    if search is None:
        search = ""
        for line in Path("/etc/resolv.conf").read_text().splitlines():
            fields = line.partition("#")[0].split()
            if fields and fields[0] in ("domain", "search"):
                search = " ".join(fields[1:])
    os.environ["LOCALDOMAIN"] = " ".join(dict.fromkeys(["csl.illinois.edu", *search.split()]))
    endpoint = os.environ["LM_LICENSE_FILE"]
    result = subprocess.run(["lmutil", "lmdiag", "-n", "-c", endpoint, "quartus_pro"],
                            text=True, capture_output=True, timeout=30)
    # lmdiag can return zero even when checkout fails.
    output = (result.stdout + result.stderr).splitlines()
    ok = result.returncode == 0 and any(line.strip() == "This license can be checked out"
                                        for line in output)
    save(directory / "license-check.json", feature="quartus_pro", endpoint=endpoint,
         checked=now(), status="pass" if ok else "fail")
    if not ok:
        detail = next((line.strip() for line in output if "Licensing error:" in line),
                      "lmdiag did not confirm checkout")
        raise RuntimeError(f"Quartus Pro license unavailable at {endpoint}: {detail}")


def check_fitter_seed(directory, seed):
    os.environ["WPPP_FITTER_SEED"] = str(seed)
    script = Path(__file__).with_name("read_fitter_seed.tcl")
    log = directory / "fitter-seed.log"
    with log.open("w") as output:
        result = subprocess.run(["quartus_sh", "-t", script], cwd=directory / "source/hardware_test_design",
                                stdout=output, stderr=subprocess.STDOUT, timeout=90)
    match = re.search(r"^WPPP_FITTER_SEED=(\d+)$", log.read_text(), re.MULTILINE)
    effective = int(match[1]) if match else None
    ok = result.returncode == 0 and effective == seed
    save(directory / "fitter-seed.json", requested=seed, effective=effective,
         status="pass" if ok else "fail", checked=now())
    if not ok:
        raise RuntimeError(f"Quartus read placement seed {effective}, expected {seed}. See {log}")


def prepare_postfit(directory, parent_id):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", parent_id):
        raise ValueError("invalid parent run ID")
    parent = ROOT / "runs" / parent_id
    dispatch = read(parent / "dispatch.json")
    fit = parent / "source/hardware_test_design/output_files/cxltyp2_ed.fit.summary"
    if (dispatch["mode"] != "full" or read(parent / "job_result.json")["status"] != "compile_fail"
            or read(parent / "source_audit.json")["status"] != "pass"
            or not re.search(r"^Fitter Status\s*:\s*Successful\b", fit.read_text(), re.M)):
        raise ValueError("expected a failed full run with successful fitting and a passing source audit")
    directory.mkdir(mode=0o700)
    (directory / "source").symlink_to((parent / "source").resolve(), target_is_directory=True)
    for name in ("validation.json", "sources.submitted.json"):
        shutil.copy2(parent / name, directory / name)
    save(directory / "design.json", commit=read(parent / "design.json")["commit"], staged_at=now())
    save(directory / "resume.json", parent_run=parent_id, slot=dispatch["slot"], seed=dispatch.get("seed"))
    print(f"Post-fit continuation staged from {parent_id} in {directory}", flush=True)


def resume_postfit(directory, manifest):
    import run_quartus as compiler
    from workflow_guard import quartus_lock, require_same, source_manifest, utc_now, validate_receipt

    origin = read(directory / "resume.json")
    parent = ROOT / "runs" / origin["parent_run"]
    repo = (directory / "source").resolve()
    if repo != (parent / "source").resolve() or (origin["slot"], origin["seed"]) != (manifest["slot"], manifest["seed"]):
        raise ValueError("post-fit checkout, slot or placement seed differs from the parent run")
    project = repo / "hardware_test_design"
    args = compiler.parse_args(["--mode", "full", "--project-dir", str(project),
                                "--log-dir", str(directory / "full"), "--notify", "0",
                                "--min-wns", str(manifest["min_wns_ns"])])
    quartus_sh = shutil.which("quartus_sh")
    if quartus_sh is None:
        raise RuntimeError("quartus_sh is missing from the P0 tool environment")
    command = [quartus_sh, *compiler.command_for(args)[1:], "-resume"]
    reports = compiler.report_paths(project, args.revision, args.mode)
    audit = dict(status="fail", started_at=utc_now(), token=manifest["token"])
    rc = 1
    try:
        with quartus_lock(repo, manifest["token"]):
            submitted = read(directory / "sources.submitted.json")
            before = source_manifest(repo)
            save(directory / "sources.started.json", **before)
            require_same(submitted, before, "Post-fit start")
            validate_receipt(read(directory / "validation.json"), before)
            audit["start"] = "pass"
            preview = subprocess.run([*command, "-print_only"], cwd=project, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, timeout=90)
            (directory / "resume-plan.log").write_text(preview.stdout)
            tasks = re.findall(r"^Info: Run task: (.+)$", preview.stdout, re.M)
            if preview.returncode or tasks != ["Timing Analysis (Signoff)", "Assembler (Generate programming files)"]:
                raise RuntimeError(f"Expected timing signoff and assembly in the saved Quartus plan, got {tasks}")
            version = compiler.tool_version(command[0])
            plan = dict(schema_version=1, mode=args.mode, command=command, quartus_version=version,
                        parent_run=origin["parent_run"], project_dir=str(project), project=args.project,
                        revision=args.revision, clock_name=args.clock_name, min_wns_ns=args.min_wns,
                        required_reports={k: str(v) for k, v in reports.items()}, resume_tasks=tasks)
            print(f"Resuming {origin['parent_run']}: {', '.join(tasks)}", flush=True)
            try:
                rc = compiler.execute_run(args, project, command, reports, repo, version, plan)
            finally:
                after = source_manifest(repo)
                save(directory / "sources.finished.json", **after)
                require_same(submitted, after, "Post-fit completion")
            audit.update(status="pass", finish="pass")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        audit["reason"] = str(exc)
        print(f"Post-fit continuation failed: {exc}", flush=True)
        rc = rc or 1
    finally:
        save(directory / "source_audit.json", **audit, completed_at=utc_now())
    return rc


def work(directory, slot):
    flow = flow_module()
    dispatch = read(directory / "dispatch.json")
    if dispatch["slot"] != slot:
        raise ValueError("slot differs from submitted intent")
    with flow.ResourceLock(slot):
        name, cpus = flow.GROUPS[slot]
        group = flow.CGROUP_ROOT / name
        if (f"0::/user.slice/{name}" not in Path("/proc/self/cgroup").read_text().splitlines()
                or (group / "cpuset.cpus.effective").read_text().strip() != cpus
                or (group / "cgroup.procs").read_text().split() != [str(os.getpid())]
                or (flow.CGROUP_ROOT / flow.GROUPS["sim"][0] / "cgroup.procs").read_text().strip()):
            raise RuntimeError("P0 slot is occupied or placement failed")
        if os.geteuid() == 0 or os.geteuid() != os.getuid():
            raise RuntimeError("Quartus worker must be unprivileged")
        with (directory / "execution.json").open("x") as out:
            json.dump(dict(started=now(), uid=os.getuid(), slot=slot, cpus=cpus,
                           affinity=sorted(os.sched_getaffinity(0)), pid=os.getpid()), out, indent=2)
        verify(directory)
        check_license(directory)
        seed = dispatch.get("seed")
        if seed is not None:
            check_fitter_seed(directory, seed)
        repo = directory / "source"
        from spr5_compile_result import execute, finish
        from submit_spr5_compile import make_manifest
        target = "quartus-full" if dispatch["mode"] == "full" else "quartus-quick"
        manifest = make_manifest(repo, directory, [target, "MIN_WNS=-0.799", "WORKFLOW_NOTIFY=0"])
        manifest.update(validation_receipt=str(directory / "validation.json"),
                        source_manifest=str(directory / "sources.submitted.json"), site="p0", slot=slot, seed=seed)
        save(directory / "manifest.json", **manifest)
        # The design's existing runner owns source audits, report freshness and the timing gate.
        started = time.time_ns()
        recovery = (directory / "resume.json").is_file()
        message = (f"Resuming fitted seed {seed} in {slot} for timing signoff and assembly."
                   if recovery else f"{target} started in {slot}.")
        ping(directory, "compile-start", "running", message)
        rc = resume_postfit(directory, manifest) if recovery else execute(manifest)
        return finish(manifest, started, rc)


def launch(directory):
    dispatch = read(directory / "dispatch.json")
    try:
        ready(dispatch["slot"])
        rc = subprocess.run(["sudo", "-n", HELPER, dispatch["slot"], directory.name]).returncode
        if not (directory / "job_result.json").is_file():
            raise RuntimeError(f"worker exited with status {rc} before final classification")
        result = read(directory / "job_result.json")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        rc = 1
        result = dict(status="compile_fail", reasons=[str(exc)])
    result.update(site="p0", slot=dispatch["slot"], unit=dispatch["unit"], finished=now())
    save(directory / "job_result.json", **result)
    status = result["status"]
    event = {"pass":"compile-finish", "timing_fail":"timing-error"}.get(status, "compile-error")
    details = "; ".join(result.get("reasons", []))
    if dispatch["mode"] == "full" and "full" in result.get("results", {}):
        full = result["results"]["full"]
        details += f" Core WNS {full.get('setup_wns_ns')} ns (minimum {full['min_wns_ns']} ns)."
    ping(directory, event, status, f"P0 {dispatch['mode']} {status}. {details}")
    return rc


def main():
    if os.uname().nodename.split(".")[0] != "yans3-p0" or os.geteuid() == 0:
        raise RuntimeError("run the unprivileged worker on P0")
    os.umask(0o022)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("init", "postfit", "verify", "submit", "launch", "work", "status"):
        cmd = sub.add_parser(action)
        cmd.add_argument("run_id")
        if action == "init":
            cmd.add_argument("commit")
        if action == "postfit":
            cmd.add_argument("parent_run")
        if action in ("submit", "work"):
            cmd.add_argument("slot", choices=SLOTS)
        if action == "submit":
            cmd.add_argument("mode", choices=("full", "quick"))
            cmd.add_argument("--quiet", action="store_true")
            cmd.add_argument("--seed", type=int)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", args.run_id):
        raise ValueError("invalid run ID")
    directory = ROOT / "runs" / args.run_id
    if args.action == "init":
        init(directory, args.commit)
    elif args.action == "postfit":
        prepare_postfit(directory, args.parent_run)
    elif args.action == "verify":
        print("Verified", verify(directory, staging=True), directory)
    elif args.action == "submit":
        submit(directory, args.slot, args.mode, not args.quiet, args.seed)
    elif args.action == "work":
        return work(directory, args.slot)
    elif args.action == "launch":
        return launch(directory)
    else:
        result = {key:read(directory / (key + ".json")) for key in
                  ("design", "dispatch", "dispatch_error", "execution", "job_result")
                  if (directory / (key + ".json")).is_file()}
        if not result:
            raise ValueError("unknown run")
        if "dispatch" in result:
            result["unit_state"] = subprocess.run(
                ["systemctl","--user","is-active",result["dispatch"]["unit"]],
                capture_output=True,text=True).stdout.strip()
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
