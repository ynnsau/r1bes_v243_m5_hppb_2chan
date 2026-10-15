#!/usr/bin/env python3
"""Plan or restore missing project IP with Quartus 25.3 in an SPR5 allocation."""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys

from check_quartus_ip import CollateralError, generation_command, inspect


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    temporary.replace(path)


def check_environment() -> str:
    if not os.environ.get('SLURM_JOB_ID') or socket.gethostname().split('.')[0] != 'janux-spr5':
        raise RuntimeError('IP generation requires a Slurm allocation on janux-spr5.')
    cpus = int(os.environ.get('SLURM_CPUS_PER_TASK', '0'))
    memory = int(os.environ.get('SLURM_MEM_PER_NODE', '0'))
    memory = max(memory, int(os.environ.get('SLURM_MEM_PER_CPU', '0')) * cpus)
    if cpus < 4 or memory < 16384:
        raise RuntimeError('IP generation requires at least 4 CPUs and 16 GiB (--mem=16G).')
    tool = shutil.which('quartus_sh')
    if not tool:
        raise RuntimeError('Load quartus/25.3 before generation: quartus_sh is absent.')
    version = subprocess.check_output([tool, '--version'], text=True, stderr=subprocess.STDOUT)
    if not re.search(r'\bVersion\s+25\.3(?:\D|$)', version, re.IGNORECASE):
        raise RuntimeError('IP generation requires project-matched Quartus 25.3.')
    qsys = shutil.which('qsys-generate')
    if not qsys:
        raise RuntimeError('qsys-generate is absent; load the complete quartus/25.3 module.')
    quartus_dir = next((p for p in Path(tool).resolve().parents if p.name == 'quartus'), None)
    if quartus_dir is None or not Path(qsys).resolve().is_relative_to(quartus_dir.parent):
        raise RuntimeError('qsys-generate and quartus_sh must come from the same installation; purge modules and load quartus/25.3.')
    return version.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--plan', action='store_true', help='read-only plan (default)')
    mode.add_argument('--generate', action='store_true', help='execute restoration under Slurm')
    parser.add_argument('--log-dir', type=Path)
    args = parser.parse_args(argv)
    repo = Path(__file__).resolve().parents[1]
    project = repo / 'hardware_test_design'
    try:
        before = inspect(project, 'cxltyp2_ed')
        command = generation_command(before, 'cxltyp2_ed')
        plan = {'project_dir': str(project), 'inspection': asdict(before), 'command': command}
        if not args.generate:
            print(json.dumps(plan, indent=2, sort_keys=True))
            if command:
                print('In a Quartus 25.3 SPR5 allocation, from ' + str(project) + ':')
                print(shlex.join(command))
            return 0
        # Check before creating directories or allowing qsys to change anything.
        version = check_environment()
        from workflow_guard import quartus_lock
        with quartus_lock(repo):
            before = inspect(project, 'cxltyp2_ed')
            if before.missing_descriptors:
                raise RuntimeError('Missing source IP descriptors; restore the checkout before generation.')
            command = generation_command(before, 'cxltyp2_ed')
            stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            log_dir = args.log_dir or repo / 'logs' / f'ip_prepare_{stamp}_{os.getpid()}'
            log_dir = log_dir.resolve()
            log_dir.mkdir(parents=True, exist_ok=False)
            plan.update(inspection=asdict(before), command=command, quartus_version=version,
                        slurm_job_id=os.environ['SLURM_JOB_ID'])
            write_json(log_dir / 'plan.json', plan)
            write_json(log_dir / 'before.json', asdict(before))
            result = {'status': 'fail', 'returncode': None, 'reasons': []}
            try:
                if command:
                    command[0] = shutil.which(command[0]) or command[0]
                    with (log_dir / 'generation.log').open('w') as output:
                        process = subprocess.run(command, cwd=project, stdout=output,
                                                 stderr=subprocess.STDOUT, check=False)
                    result['returncode'] = process.returncode
                else:
                    (log_dir / 'generation.log').write_text('Collateral already ready; generation skipped.\n')
                    result['returncode'] = 0
                after = inspect(project, 'cxltyp2_ed')
                write_json(log_dir / 'after.json', asdict(after))
                if result['returncode']:
                    result['reasons'].append('qsys-generate exited nonzero; inspect generation.log.')
                if after.status != 'ready':
                    result['reasons'].append('Generated IP inventory is still incomplete.')
                if not result['reasons']:
                    result['status'] = 'pass'
            except (OSError, RuntimeError, ValueError, CollateralError) as exc:
                result['reasons'].append(str(exc))
            finally:
                write_json(log_dir / 'result.json', result)
            print(f"IP preparation: {result['status'].upper()}; result: {log_dir / 'result.json'}")
            print('Review generated-file changes with git status --short and git diff before validation.')
            return 0 if result['status'] == 'pass' else 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, CollateralError) as exc:
        print(f'prepare_ip.py: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
