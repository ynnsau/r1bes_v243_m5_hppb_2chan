#!/usr/bin/env python3
"""Stage, dispatch and collect validated WPPP builds on P0 from SPR5."""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

HOST = "yans3@100.83.114.29"
SSH = ["ssh", "-i", str(Path.home()/".ssh/id_ed25519"), "-o", "BatchMode=yes",
       "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10",
       "-o", "ProxyCommand=ncat --proxy 127.0.0.1:1055 --proxy-type socks5 %h %p"]
ROOT = "/home/yans3/Documents/wppp_p0"
RSYNC = ["rsync", "-a", "-e", shlex.join(SSH)]


def remote(*args):
    command = ["/usr/bin/python3", "-IB", ROOT + "/control/worker.py", *args]
    subprocess.run([*SSH, HOST, shlex.join(command)], check=True)


def stage(run_id, repo, receipt_path):
    from check_quartus_ip import generated_qip, parse_assignments
    from workflow_guard import read_json, source_manifest, validate_receipt
    subprocess.run(["git", "-C", repo, "diff", "--quiet", "HEAD", "--"], check=True)
    commit = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
    receipt = read_json(receipt_path)
    manifest = source_manifest(repo)
    validate_receipt(receipt, manifest)
    files = set(manifest["files"])
    # Quartus also needs IP generation metadata outside the RTL evidence digest.
    for assignment in parse_assignments(repo / "hardware_test_design/cxltyp2_ed.qsf"):
        qip = assignment.path if assignment.kind == "QIP_FILE" else generated_qip(assignment.path)
        for path in qip.parent.rglob("*"):
            if path.is_file():
                if path.is_symlink():
                    raise ValueError(f"unexpected generated IP symlink: {path}")
                files.add(str(path.relative_to(repo)))
    where = f"{HOST}:{ROOT}/runs/{run_id}"
    remote("init", run_id, commit)
    listing = b"".join(os.fsencode(path) + b"\0" for path in sorted(files))
    subprocess.run([*RSYNC, "--checksum", "--from0", "--files-from=-",
                    str(repo) + "/", where + "/source/"], input=listing, check=True)
    subprocess.run([*RSYNC, str(receipt_path), where + "/validation.json"], check=True)
    remote("verify", run_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("report", help="read the P0 dashboard summary for all dispatched runs")
    for action in ("stage", "postfit", "submit", "status", "collect"):
        cmd = sub.add_parser(action)
        cmd.add_argument("run_id")
        if action == "stage":
            cmd.add_argument("--repo", type=Path, required=True)
            cmd.add_argument("--receipt", type=Path)
        elif action == "postfit":
            cmd.add_argument("--from-run", required=True, help="original run with a successful fitted database")
        elif action == "submit":
            cmd.add_argument("--slot", choices=("v2","v3"), required=True)
            cmd.add_argument("--mode", choices=("quick","full"), default="full")
            cmd.add_argument("--quiet", action="store_true", help="suppress status pings")
            cmd.add_argument("--seed", type=int, help="Quartus initial placement seed for a full fit")
        elif action == "collect":
            cmd.add_argument("--dest", type=Path, required=True, help="parent directory for the run")
    args = parser.parse_args()
    if args.action == "report":
        subprocess.run([*SSH, HOST, "/usr/bin/python3 -EsB " + ROOT + "/control/dashboard/p0_report.py"],
                       check=True)
        return
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", args.run_id):
        parser.error("use letters, digits, underscores or hyphens in a run ID")
    if args.action == "stage":
        repo = args.repo.resolve()
        sys.path.insert(0, str(repo / "tools"))
        stage(args.run_id, repo, args.receipt or repo / "logs/validation/latest.json")
    elif args.action == "postfit":
        remote("postfit", args.run_id, args.from_run)
    elif args.action == "submit":
        options = ["--quiet"] if args.quiet else []
        if args.seed is not None:
            options.extend(["--seed", str(args.seed)])
        remote("submit", args.run_id, args.slot, args.mode, *options)
    elif args.action == "collect":
        dest = args.dest / args.run_id
        dest.mkdir(parents=True, exist_ok=True)
        subprocess.run([*RSYNC, "--exclude=/source", f"{HOST}:{ROOT}/runs/{args.run_id}/",
                        str(dest) + "/"], check=True)
        print(dest.resolve())
    else:
        remote("status", args.run_id)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
