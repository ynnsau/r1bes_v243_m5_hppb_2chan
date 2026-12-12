from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from workflow_guard import (archive_sources, finish_reservation, quartus_lock, require_same, scheduler_state,
                            source_manifest, validate_receipt, write_json)
from run_validation import GATES, run_validation


class GuardFixture(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.repo = Path(self.temporary.name)
        (self.repo / "hardware_test_design").mkdir()
        self.rtl = self.repo / "hardware_test_design/test.sv"
        self.rtl.write_text("dirty version one")

    def tearDown(self):
        self.temporary.cleanup()


class GuardTests(GuardFixture):
    def test_dirty_content_additions_deletions_and_modes_change_hash(self):
        before = source_manifest(self.repo)
        self.rtl.write_text("dirty version two")
        with self.assertRaisesRegex(RuntimeError, "source identity changed"):
            require_same(before, source_manifest(self.repo), "dirty-to-dirty")
        self.rtl.write_text("dirty version one")
        added = self.repo / "hardware_test_design/new.sv"
        added.write_text("new source")
        self.assertNotEqual(before, source_manifest(self.repo))
        added.unlink()
        self.assertEqual(before, source_manifest(self.repo))
        self.rtl.chmod(0o755)
        self.assertNotEqual(before, source_manifest(self.repo))
        self.rtl.unlink()
        self.assertNotEqual(before, source_manifest(self.repo))

    def test_generated_input_and_root_descriptor_are_hashed_but_outputs_arent(self):
        descriptor = self.repo / "intel_rtile_cxl_top_cxltyp2_ed.ip"
        descriptor.write_text("configuration")
        before = source_manifest(self.repo)
        descriptor.write_text("new configuration")
        self.assertNotEqual(before, source_manifest(self.repo))
        out = self.repo / "hardware_test_design/output_files"
        out.mkdir(); (out / "generated.sv").write_text("output")
        before = source_manifest(self.repo)
        (out / "generated.sv").write_text("different output")
        self.assertEqual(before, source_manifest(self.repo))

    def test_fitted_replay_inputs_and_driver_are_hashed(self):
        suite = self.repo / "verification/shared480"
        suite.mkdir(parents=True)
        for name in ("cold_burst.ready", "sources.json", "run.tcl", "shared_tb.sv"):
            path = suite / name
            path.write_text("baseline")
            before = source_manifest(self.repo)
            path.write_text("altered")
            self.assertNotEqual(before, source_manifest(self.repo))

    def test_active_qip_nonstandard_input_is_hashed_and_missing_rejected(self):
        project = self.repo / "hardware_test_design"
        (project / "cxltyp2_ed.qsf").write_text("set_global_assignment -name QIP_FILE example.qip\n")
        (project / "example.qip").write_text('set_global_assignment -name MIF_FILE [file join $::quartus(qip_path) "table.unusual"]\n')
        table = project / "table.unusual"
        table.write_text("a")
        before = source_manifest(self.repo)
        self.assertIn("hardware_test_design/table.unusual", before["files"])
        table.write_text("b")
        self.assertNotEqual(before, source_manifest(self.repo))
        table.unlink()
        with self.assertRaisesRegex(RuntimeError, "Missing or external"):
            source_manifest(self.repo)

    def test_snapshot_contains_exact_bytes_and_executable_mode(self):
        self.rtl.chmod(0o755)
        sources = source_manifest(self.repo)
        archive = self.repo / "sources.tar.gz"
        archive_sources(self.repo, sources, archive)
        with tarfile.open(archive) as tf:
            entry = tf.getmember("hardware_test_design/test.sv")
            self.assertEqual(entry.mode, 0o755)
            self.assertEqual(tf.extractfile(entry).read(), self.rtl.read_bytes())
        self.rtl.write_text("modified during capture")
        with self.assertRaisesRegex(RuntimeError, "Source changed"):
            archive_sources(self.repo, sources, archive)

    def test_lock_excludes_second_process_and_preserves_inherited_lock(self):
        code = "import sys; sys.path.insert(0,sys.argv[1]); from workflow_guard import quartus_lock; from pathlib import Path\nwith quartus_lock(Path(sys.argv[2])): print('acquired')"
        command = [sys.executable, "-c", code, str(TOOLS), str(self.repo)]
        with quartus_lock(self.repo) as fd:
            blocked = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(blocked.returncode, 0)
            env = {**os.environ, "WPPP_QUARTUS_LOCK_FD": str(fd)}
            inherited = subprocess.run(command, env=env, pass_fds=(fd,), capture_output=True, text=True)
            self.assertEqual(inherited.returncode, 0, inherited.stderr)
            # Child must not unlock the parent's lock when leaving its context.
            blocked = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(blocked.returncode, 0)

    def test_inherited_lock_survives_make_recipe(self):
        script = self.repo / "nested.py"
        script.write_text("import sys; sys.path.insert(0,sys.argv[1]); from workflow_guard import quartus_lock; from pathlib import Path\nwith quartus_lock(Path(sys.argv[2])): print('nested locked')\n")
        makefile = self.repo / "Makefile"
        makefile.write_text(f"all:\n\t{sys.executable} {script} {TOOLS} {self.repo}\n")
        with quartus_lock(self.repo) as fd:
            env = {**os.environ, "WPPP_QUARTUS_LOCK_FD": str(fd)}
            proc = subprocess.run(["make", "-f", str(makefile)], cwd=self.repo, env=env,
                                  pass_fds=(fd,), capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("nested locked", proc.stdout)

    def test_fake_inherited_fd_fails_closed(self):
        with self.rtl.open() as handle, mock.patch.dict(os.environ, WPPP_QUARTUS_LOCK_FD=str(handle.fileno())):
            with self.assertRaisesRegex(RuntimeError, "Invalid inherited"):
                with quartus_lock(self.repo):
                    self.fail("must not acquire")

    def test_reservation_blocks_direct_compile_or_ip_generation(self):
        write_json(self.repo / ".workflow/compile-reservation.json", {"token": "owner", "job_id": "1"})
        with self.assertRaisesRegex(RuntimeError, "reserved"):
            with quartus_lock(self.repo):
                self.fail("must not acquire")
        with quartus_lock(self.repo, "owner"):
            pass

    def test_cleanup_keeps_reservation_while_tool_child_still_holds_lock(self):
        path = self.repo / ".workflow/compile-reservation.json"
        write_json(path, {"token": "owner", "job_id": "1"})
        with quartus_lock(self.repo, "owner"):
            with self.assertRaisesRegex(RuntimeError, "owns"):
                finish_reservation(self.repo, "owner")
            self.assertTrue(path.exists())
        finish_reservation(self.repo, "owner")
        self.assertFalse(path.exists())

    def test_scheduler_absence_requires_controller_confirmation(self):
        responses = [subprocess.CompletedProcess([], 0, "", ""), subprocess.CompletedProcess([], 1, "", "Invalid job id specified")]
        with mock.patch("workflow_guard.subprocess.run", side_effect=responses) as run:
            self.assertEqual(scheduler_state("123")["state"], "absent")
            self.assertTrue(all(call.kwargs["timeout"] <= 10 for call in run.call_args_list))
        with mock.patch("workflow_guard.subprocess.run", side_effect=OSError("unavailable")):
            self.assertEqual(scheduler_state("123")["state"], "unknown")


class ValidationTests(GuardFixture):
    def fake_make(self, mutate=False, bad_repro=False, fail_target=None):
        def run(command, **kwargs):
            target = command[1]
            for gate_target, variable, count, status, case_status in GATES:
                if target != gate_target or not variable:
                    continue
                path = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith(variable + "=")))
                path.mkdir(parents=True)
                if bad_repro and target == "sim-repro":
                    status, case_status = "pass", "XPASS"
                write_json(path / "summary.json", {"status": status, "results": [{"name": f"case{i}", "status": case_status} for i in range(count)]})
            if mutate and target == "sim-atc-directed":
                self.rtl.write_text("changed during validation")
            return subprocess.CompletedProcess(command, 2 if target == fail_target else 0)
        return run

    def test_complete_validation_emits_reusable_receipt(self):
        with mock.patch("run_validation.subprocess.run", side_effect=self.fake_make()):
            self.assertEqual(run_validation(self.repo, self.repo / "run", 4, 0), 0)
        receipt = json.loads((self.repo / "logs/validation/latest.json").read_text())
        validate_receipt(receipt, source_manifest(self.repo))

    def test_source_mutation_prevents_pass_receipt(self):
        with mock.patch("run_validation.subprocess.run", side_effect=self.fake_make(mutate=True)):
            self.assertEqual(run_validation(self.repo, self.repo / "run", 4, 0), 1)
        self.assertFalse((self.repo / "logs/validation/latest.json").exists())
        self.assertEqual(json.loads((self.repo / "run/validation.json").read_text())["status"], "fail")

    def test_unexpected_reproducer_pass_is_failure(self):
        with mock.patch("run_validation.subprocess.run", side_effect=self.fake_make(bad_repro=True)):
            self.assertEqual(run_validation(self.repo, self.repo / "run", 4, 0), 1)
        self.assertFalse((self.repo / "logs/validation/latest.json").exists())

    def test_failing_gate_stops_sequence_without_receipt(self):
        with mock.patch("run_validation.subprocess.run", side_effect=self.fake_make(fail_target="sim-integration-full")) as run:
            self.assertEqual(run_validation(self.repo, self.repo / "run", 4, 0), 1)
        self.assertEqual(run.call_count, 4)
        self.assertFalse((self.repo / "logs/validation/latest.json").exists())


if __name__ == "__main__":
    unittest.main()
