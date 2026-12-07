from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from workflow_guard import source_manifest, write_json
from run_validation import GATES


class Spr5HandoffTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.repo = self.root / "repo"
        (self.repo / "tools").mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        for name in ("run_spr5.sh", "spr5_compile_job.sh", "spr5_compile_result.py", "workflow_guard.py", "run_validation.py", "submit_spr5_compile.py"):
            shutil.copy2(TOOLS / name, self.repo / "tools" / name)
        self.calls = self.root / "calls.jsonl"
        self.pings = self.root / "pings.jsonl"
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}",
                    "HOME": str(self.home), "MOCK_CALLS": str(self.calls),
                    "MOCK_PINGS": str(self.pings), "WORKFLOW_NOTIFY": "1"}
        for name in ("SLURM_JOB_ID", "WPPP_SPR5_COMPILE_JOB", "WPPP_COMPILE_RUN_DIR",
                     "WORKFLOW_NOTIFY_CMD", "WPPP_VALIDATION_RECEIPT", "WPPP_QUARTUS_LOCK_FD", "WPPP_COMPILE_TOKEN", "PUSHOVER_APP_TOKEN", "PUSHOVER_TOKEN",
                     "PUSHOVER_USER_KEY", "PUSHOVER_USER", "WPPP_WORKFLOW_ENV"):
            self.env.pop(name, None)
        self.script("sbatch", """import json,os,sys
with open(os.environ['MOCK_CALLS'],'a') as f: f.write(json.dumps(['sbatch',*sys.argv[1:]])+'\\n')
if os.environ.get('MOCK_SUBMIT_FAIL'): raise SystemExit(1)
print('12345;test-cluster')
""")
        self.script("srun", "raise SystemExit('unexpected foreground srun')\n")
        self.script("hostname", "print('janux-spr5')\n")
        self.script("module", "import os; raise SystemExit(int(os.environ.get('MOCK_MODULE_RC','0')))\n")
        self.script("make", """import json,os,sys,time
from pathlib import Path
with open(os.environ['MOCK_CALLS'],'a') as f: f.write(json.dumps(['make',*sys.argv[1:]])+'\\n')
values=dict(arg.split('=',1) for arg in sys.argv[1:] if '=' in arg)
if os.environ.get('MOCK_RESULT','yes')=='yes':
    for target,key,mode in [('quartus-full','FULL_COMPILE_LOG_DIR','full'),('quartus-quick','QUICK_LOG_DIR','quick-elab')]:
        if target in sys.argv:
            path=Path(values[key])/'result.json'; path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps({'mode':mode,'status':'pass','returncode':0,'setup_wns_ns':float(os.environ.get('MOCK_WNS','0.1'))}))
            if os.environ.get('MOCK_STALE')=='1': os.utime(path,(1,1))
if os.environ.get('MOCK_MUTATE'): (Path.cwd()/'hardware_test_design/test.sv').write_text('changed during build')
raise SystemExit(int(os.environ.get('MOCK_MAKE_RC','0')))
""")
        (self.repo / "tools/send_workflow_ping.py").write_text("""import json,os,sys
with open(os.environ['MOCK_PINGS'],'a') as f: f.write(json.dumps(sys.argv[1:])+'\\n')
raise SystemExit(int(os.environ.get('MOCK_PING_RC','0')))
""")

        (self.repo / "hardware_test_design").mkdir()
        (self.repo / "hardware_test_design/test.sv").write_text("original RTL")
        self.record_validation()

    def record_validation(self) -> None:
        sources = source_manifest(self.repo)
        write_json(self.repo / "logs/validation/latest.json", {
            "schema_version": 1, "status": "pass", "completed_at": "test complete",
            "gates": [{"target": row[0], "status": "pass"} for row in GATES],
            "sources_before": sources, "sources_after": sources,
        })

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def script(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text("#!/usr/bin/env python3\n" + body)
        path.chmod(0o755)

    def submit(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(self.repo / "tools/run_spr5.sh"), "compile", *args],
                              env={**self.env, **env}, cwd=self.repo, text=True,
                              capture_output=True, check=False, timeout=10)

    def manifest(self) -> Path:
        return next((self.repo / "logs").glob("spr5_compile_*/manifest.json"))

    def run_job(self, **env: str) -> subprocess.CompletedProcess[str]:
        # Emulate Slurm's script spool: job code must use manifest.repo rather
        # than derive the repository from its own staged script location.
        spool = self.root / "slurm_script"
        shutil.copy2(self.repo / "tools/spr5_compile_job.sh", spool)
        return subprocess.run(["bash", str(spool), str(self.manifest())],
                              env={**self.env, "SLURM_JOB_ID": "12345", "SLURM_CPUS_PER_TASK": "20", **env},
                              cwd=self.root, text=True, capture_output=True, check=False, timeout=10)

    def events(self) -> list[tuple[str, str]]:
        result = []
        for line in self.pings.read_text().splitlines():
            argv = json.loads(line)
            result.append((argv[argv.index("--event") + 1], argv[argv.index("--priority") + 1]))
        return result

    def job_result(self) -> dict:
        return json.loads((self.manifest().parent / "job_result.json").read_text())

    def test_submission_returns_paths_without_running_compile(self) -> None:
        proc = self.submit("quartus-full", "CLOCK_NAME=space and punctuation $()")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "sbatch")
        self.assertIn("--cpus-per-task=20", calls[0])
        self.assertIn("--mem=60G", calls[0])
        self.assertNotIn("--wait", calls[0])
        self.assertFalse(self.pings.exists())
        self.assertIn("job_result.json", proc.stdout)
        self.assertIn("slurm-12345.out", proc.stdout)
        manifest = json.loads(self.manifest().read_text())
        self.assertEqual(manifest["min_wns_ns"], -0.799)
        self.assertIn("CLOCK_NAME=space and punctuation $()", manifest["make_args"])
        self.assertEqual(manifest["make_args"][-1], "WORKFLOW_NOTIFY=0")

    def test_quick_and_explicit_threshold_are_preserved(self) -> None:
        proc = self.submit("quartus-quick", "MIN_WNS=-0.8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        manifest = json.loads(self.manifest().read_text())
        self.assertEqual(manifest["min_wns_ns"], -0.8)
        self.assertEqual(set(manifest["expected_results"]), {"quick-elab"})
        job = self.run_job()
        self.assertEqual(job.returncode, 0, job.stderr)
        self.assertEqual(self.job_result()["status"], "pass")

    def test_read_only_preflight_is_rejected_before_submission(self) -> None:
        proc = self.submit("quartus-preflight")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("run read-only preflight targets with make", proc.stderr)
        self.assertFalse(self.calls.exists())

    def test_recursive_submission_is_rejected(self) -> None:
        proc = self.submit(WPPP_SPR5_COMPILE_JOB="1")
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(self.calls.exists())

    def test_job_pass_and_failed_ping_preserve_compile_success(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        job = self.run_job(MOCK_PING_RC="9", MOCK_WNS="-0.799")
        self.assertEqual(job.returncode, 0, job.stderr)
        self.assertEqual(self.job_result()["status"], "pass")
        self.assertEqual(self.events(), [("compile-start", "mid"), ("compile-finish", "mid")])

    def test_zero_tool_exit_fails_at_excluded_wns_boundary(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        job = self.run_job(MOCK_WNS="-0.800")
        self.assertNotEqual(job.returncode, 0)
        self.assertEqual(self.job_result()["status"], "timing_fail")
        self.assertEqual(self.events(), [("compile-start", "mid"), ("timing-error", "high")])
        self.assertIn("-0.800", self.pings.read_text())

    def test_preflight_failure_gets_high_priority_terminal_result(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        job = self.run_job(MOCK_RESULT="no", MOCK_MAKE_RC="2")
        self.assertEqual(job.returncode, 2)
        self.assertEqual(self.job_result()["status"], "compile_fail")
        self.assertEqual(self.events(), [("compile-start", "mid"), ("compile-error", "high")])

    def test_stale_result_cannot_turn_zero_exit_into_pass(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        job = self.run_job(MOCK_STALE="1")
        self.assertNotEqual(job.returncode, 0)
        self.assertEqual(self.job_result()["status"], "compile_fail")
        self.assertIn("predates", " ".join(self.job_result()["reasons"]))

    def test_no_or_mismatched_validation_is_rejected(self) -> None:
        (self.repo / "logs/validation/latest.json").unlink()
        self.assertNotEqual(self.submit().returncode, 0)
        self.assertFalse(self.calls.exists())
        self.record_validation()
        (self.repo / "hardware_test_design/test.sv").write_text("different dirty RTL")
        proc = self.submit()
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("source identity changed", proc.stderr)
        self.assertFalse(self.calls.exists())

    def test_incomplete_gate_receipt_is_rejected(self) -> None:
        path = self.repo / "logs/validation/latest.json"
        receipt = json.loads(path.read_text()); receipt["gates"].pop()
        path.write_text(json.dumps(receipt))
        self.assertNotEqual(self.submit().returncode, 0)
        self.assertFalse(self.calls.exists())

    def test_duplicate_queued_job_is_rejected(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        duplicate = self.submit()
        self.assertNotEqual(duplicate.returncode, 0)
        self.assertIn("reserved", duplicate.stderr)
        self.assertEqual(len(self.calls.read_text().splitlines()), 1)

    def test_submission_failure_releases_reservation(self) -> None:
        proc = self.submit(MOCK_SUBMIT_FAIL="1")
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse((self.repo / ".workflow/compile-reservation.json").exists())
        self.assertEqual(self.submit().returncode, 0)

    def test_batch_rejects_start_mutation_without_make(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        (self.repo / "hardware_test_design/test.sv").write_text("changed while queued")
        job = self.run_job()
        self.assertNotEqual(job.returncode, 0)
        self.assertNotIn('"make"', self.calls.read_text())
        self.assertIn("Batch start", " ".join(self.job_result()["reasons"]))
        self.assertFalse((self.repo / ".workflow/compile-reservation.json").exists())

    def test_batch_end_mutation_cannot_report_pass(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        job = self.run_job(MOCK_MUTATE="1")
        self.assertNotEqual(job.returncode, 0)
        self.assertEqual(self.job_result()["status"], "compile_fail")
        self.assertIn("Batch completion", " ".join(self.job_result()["reasons"]))

    def test_stale_source_audit_cannot_turn_setup_failure_into_pass(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        manifest = json.loads(self.manifest().read_text())
        audit = self.manifest().parent / "source_audit.json"
        audit.write_text(json.dumps({"status": "pass", "token": manifest["token"]}))
        os.utime(audit, (1, 1))
        job = self.run_job(SLURM_CPUS_PER_TASK="1")
        self.assertNotEqual(job.returncode, 0)
        self.assertIn("Source audit predates", " ".join(self.job_result()["reasons"]))

    def test_unsafe_build_override_is_rejected(self) -> None:
        self.assertNotEqual(self.submit("QUARTUS_RUNNER=true").returncode, 0)
        self.assertFalse(self.calls.exists())

    def test_cancelled_before_start_release_and_unknown_fail_closed(self) -> None:
        self.assertEqual(self.submit().returncode, 0)
        self.script("squeue", "raise SystemExit(0)\n")
        self.script("scontrol", "print('scheduler unavailable'); raise SystemExit(1)\n")
        command = ["bash", str(self.repo / "tools/run_spr5.sh"), "compile-release"]
        proc = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue((self.repo / ".workflow/compile-reservation.json").exists())
        self.script("scontrol", "print('JobId=12345 JobState=CANCELLED')\n")
        proc = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse((self.repo / ".workflow/compile-reservation.json").exists())


if __name__ == "__main__":
    unittest.main()
