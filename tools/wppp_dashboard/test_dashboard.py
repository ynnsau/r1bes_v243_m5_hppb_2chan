import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runs
from server import board, detail


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tree = Path(self.tmp.name)
        self.run = self.tree / "logs" / "build"
        self.full = self.run / "full"
        self.full.mkdir(parents=True)
        self.write(
            self.run / "manifest.json",
            {
                "expected_results": {"full": str(self.full / "result.json")},
                "min_wns_ns": 0,
            },
        )
        self.write(self.run / "submission.json", {"job_id": "10"})
        self.write(
            self.full / "plan.json",
            {
                "mode": "full",
                "project": "test",
                "git_commit": "abc",
                "started_at": "2026-12-07T02:20:00+00:00",
            },
        )
        self.write(
            self.run / "validation.json",
            {
                "status": "pass",
                "gates": [
                    {"expected_status": "XFAIL", "case_count": 1, "status": "pass"}
                ],
            },
        )

    @staticmethod
    def write(p, data):
        p.write_text(json.dumps(data))

    def row(self, queue):
        return runs.compile_row(self.tree, "new", {"abc": ["old"]}, self.run, queue)

    def test_live_phase_and_terminal_result(self):
        (self.full / "quartus.log").write_bytes(
            b"Info: Command: quartus_fit project\n" + b"x" * 170000
        )
        row = self.row({"10": ("RUNNING", "spr5")})
        self.assertEqual(
            (row["status"], row["phase"], row["branch"]), ("Running", "Fitting", "old")
        )
        self.assertEqual(self.row({})["status"], "Unconfirmed")
        self.write(
            self.full / "result.json",
            {"status": "timing_fail", "setup_wns_ns": -2.4, "setup_tns_ns": -500},
        )
        self.assertEqual(self.row({"10": ("RUNNING", "spr5")})["status"], "Finalizing")
        self.write(
            self.run / "job_result.json",
            {"status": "timing_fail", "reasons": ["<unsafe>"]},
        )
        row = self.row({})
        self.assertEqual(
            (row["status"], row["wns"], row["tests"]["XFAIL"]),
            ("Timing failed", -2.4, 1),
        )
        state = {"runs": [row], "checked": None}
        self.assertIn("&lt;unsafe&gt;", detail(state, row))
        self.assertNotIn("Job 10", board(state, "active"))
        self.assertIn("Job 10", board(state, "finished"))

    def test_legacy_and_archive_copy(self):
        legacy = self.tree / "logs" / "old"
        legacy.mkdir()
        self.write(legacy / "plan.json", {"mode": "full", "project": "p"})
        self.write(legacy / "result.json", {"status": "pass", "setup_wns_ns": 0.1})
        (legacy.parent / "old.launch.log").write_text("Slurm job 41: compile\n")
        archive = legacy.parent / "old_sources"
        archive.mkdir()
        self.write(archive / "result.json", {"status": "pass"})
        self.assertEqual(runs.candidates(self.tree), {self.run, legacy})
        row = runs.compile_row(self.tree, "current", {}, legacy, {})
        self.assertEqual(
            (row["job"], row["status"], row["simulation"]), ("41", "Passed", None)
        )

    def test_source_outage_preserves_last_update(self):
        old = {"runs": [self.row({})], "refreshed": "2026-12-01T00:00:00+00:00"}
        with patch.object(
            runs, "worktrees", side_effect=subprocess.TimeoutExpired("git", 8)
        ):
            data = runs.snapshot(self.tree, old)
        self.assertEqual(data["refreshed"], old["refreshed"])
        self.assertTrue(data["runs"][0]["retained"])
        self.assertTrue(data["issues"])


if __name__ == "__main__":
    unittest.main()
