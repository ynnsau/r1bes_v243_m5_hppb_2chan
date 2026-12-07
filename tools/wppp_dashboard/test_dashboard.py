import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runs
from estimate_time import chicago_time, estimate, history, instant
from server import board, dashboard_view, detail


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

    def test_typical_finish_and_chicago_timestamps(self):
        base = self.row({"10": ("RUNNING", "spr5")})
        # Quartus starts in the first 1 AM hour on the November clock change.
        start = "2026-11-01T06:45:00+00:00"
        past = dict(base, job="1", status="Timing failed",
                    started="2026-07-01T18:00:00+00:00", ended="2026-07-01T19:00:00+00:00")
        active = dict(base, job="2", started=start, phase_at=start, seen=start, sort_time=start)
        later = dict(base, job="3", status="Passed", started=start, ended="2026-11-01T07:05:00+00:00")
        queued = dict(base, job="4", status="Queued", started=None)
        data = dict(runs=[past, active, later, queued], checked=later["ended"], refreshed=start)
        public = dashboard_view(data)
        previous, running, _, pending = public["runs"]
        self.assertEqual(public["typical_seconds"], 40 * 60)
        self.assertEqual((running["typical_seconds"], pending["typical_seconds"]), (3600, 2400))
        self.assertIsNone(pending["estimated_end"])
        self.assertIsNone(previous["estimated_end"])
        self.assertEqual(running["estimated_end"], "2026-11-01T01:45:00-06:00")
        for key in ("started", "phase_at", "seen", "sort_time"):
            self.assertEqual(running[key], "2026-11-01T01:45:00-05:00")
            self.assertEqual(active[key], start)
        self.assertEqual(public["checked"], "2026-11-01T01:05:00-06:00")
        self.assertEqual(public["refreshed"], running["started"])
        self.assertEqual(chicago_time(previous["started"]), "Jul 01, 2026 · 01:00 PM CDT")
        self.assertEqual(chicago_time("2026-12-07T03:15:03Z"), "Dec 06, 2026 · 09:15 PM CST")
        for html in (detail(public, running), board(public, "active")):
            self.assertIn("01:45 AM CDT", html)
            self.assertIn("01:45 AM CST", html)
            self.assertIn("Typical finish", html)
        public["checked"] = "2026-11-01T09:00:00Z"
        self.assertIn("Past typical finish", detail(public, running))

    def test_only_last_five_distinct_completed_full_builds_count(self):
        base = self.row({})
        # Full builds from one to six hours long, ending on consecutive dates.
        rows = [
            dict(base, job=str(i), status="Passed", started=f"2026-10-0{i}T00:00:00Z",
                 ended=f"2026-10-0{i}T0{i}:00:00Z") for i in range(1, 7)
        ]
        ineligible = [
            dict(rows[-1], job="7", mode="quick-elab"),
            dict(rows[-1], job="8", status="Compile failed"),
            dict(rows[-1], job="9", started="unavailable"),
        ]
        samples = history(rows + [dict(rows[-1], retained=True)] + ineligible)
        self.assertEqual([job for _, job, _ in samples], ["2", "3", "4", "5", "6"])
        self.assertEqual(estimate(samples), 4 * 3600)
        self.assertEqual(history(rows, instant("2026-09-30T23:59:00Z")), [])
        self.assertIsNone(dashboard_view({"runs": ineligible})["typical_seconds"])


if __name__ == "__main__":
    unittest.main()
