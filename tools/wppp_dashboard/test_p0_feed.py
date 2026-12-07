import json
from datetime import timedelta
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from estimate_time import instant
import p0_feed
import p0_report
from server import board, dashboard_view, detail

TIME = "2026-12-07T06:02:26+00:00"


class P0FeedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "runs"
        self.folder = self.root / "fit"
        self.folder.mkdir(parents=True)
        self.state = self.root.parent / "p0.json"
        self.write("design", {"commit": "42ce2ed"})
        self.write("dispatch", {"unit": "wppp-fit.service", "slot": "v2", "mode": "full",
                                "submitted": TIME})
        self.write("validation", {"status": "pass", "gates": [
            {"expected_status": "PASS", "status": "pass", "case_count": 4}]})
        self.local = {"runs": [], "issues": [], "checked": TIME}

    def write(self, name, data):
        path = self.folder / (name + ".json")
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data))

    def report(self, state="active"):
        with patch.object(p0_report, "unit_state", return_value=state):
            result = p0_report.report(self.root)
        result["observed"] = TIME
        return result

    def pull(self, response, when=TIME):
        with patch.object(p0_feed, "utc", return_value=when), patch.object(
            p0_feed, "branches", return_value={"42ce2ed": ["codex/fill"]}
        ), patch.object(p0_feed.subprocess, "run") as fetch:
            if isinstance(response, Exception):
                fetch.side_effect = response
            else:
                fetch.return_value.stdout = json.dumps(response)
            return p0_feed.pull(self.state, "handoff", self.root)

    def merged(self, seconds=0):
        return dashboard_view(p0_feed.combined(
            self.local, json.loads(self.state.read_text()), instant(TIME) + timedelta(seconds=seconds)))

    def test_states_and_timing_receipt(self):
        self.assertEqual(self.report()["runs"][0]["status"], "Queued")
        self.write("execution", {"started": TIME})
        self.write("full/plan", {"started_at": TIME, "min_wns_ns": 0})
        (self.folder / "full/quartus.log").write_text("Info: Command: quartus_fit project\n")
        row = self.report()["runs"][0]
        self.assertEqual((row["status"], row["phase"], row["tests"]["PASS"]), ("Running", "Fitting", 4))
        self.assertEqual(self.report("inactive")["runs"][0]["status"], "Unconfirmed")
        self.assertEqual(self.report("failed")["runs"][0]["status"], "Interrupted")
        self.write("full/result", {"setup_wns_ns": -0.2, "setup_tns_ns": -12.5})
        self.assertEqual(self.report()["runs"][0]["status"], "Finalizing")
        self.write("job_result", {"status": "timing_fail", "finished": TIME})
        with patch.object(p0_report, "unit_state", side_effect=AssertionError("finished run")):
            row = p0_report.report(self.root)["runs"][0]
        self.assertEqual((row["status"], row["wns"], row["tns"]), ("Timing failed", -0.2, -12.5))

    def test_independent_runs_same_sha_and_site_estimates(self):
        self.write("execution", {"started": TIME})
        self.pull(self.report())
        row = self.merged()["runs"][0]
        local = dict(row, site="spr5", id="legacy-bookmark", job="410603", status="Passed",
                     started="2026-12-06T02:00:00Z", ended="2026-12-06T03:00:00Z")
        self.local["runs"] = [local]
        data = self.merged()
        self.assertEqual({r["id"] for r in data["runs"]}, {"p0-fit", "legacy-bookmark"})
        self.assertEqual(data["sample_count"], 1)
        self.assertIsNone(data["runs"][0]["estimated_end"])
        for label in ("P0 · v2", "SPR5 · Job 410603", "p0-fit"):
            self.assertIn(label, board(data, "all"))
        self.assertIn("wppp-fit.service", detail(data, row))
        self.assertNotIn("Slurm job", detail(data, row))
        self.assertEqual(row["branch"], "codex/fill")

    def test_outage_stalled_timer_and_recovery(self):
        self.write("execution", {"started": TIME})
        self.pull(self.report())
        for elapsed, expected in [(60, "Running"), (121, "Last seen running")]:
            self.assertEqual(self.merged(elapsed)["runs"][0]["status"], expected)
        with self.assertLogs(level="ERROR"):
            self.assertFalse(self.pull(subprocess.TimeoutExpired("ssh", 30),
                                       "2026-12-07T06:03:26+00:00"))
        stale = self.merged(60)
        self.assertEqual(stale["p0"]["status"], "unavailable")
        self.assertEqual(stale["runs"][0]["seen"], "2026-12-07T00:02:26-06:00")
        self.assertNotIn("P0 · v2", board(stale, "active"))
        self.assertIn("Last seen running", board(stale, "all"))
        self.write("job_result", {"status": "pass", "finished": TIME})
        self.assertTrue(self.pull(self.report("inactive")))
        self.assertEqual(self.merged()["runs"][0]["status"], "Passed")

    def test_unreadable_run_retains_last_observation(self):
        self.write("execution", {"started": TIME})
        self.pull(self.report())
        (self.folder / "dispatch.json").write_text("{")
        bad = self.report()
        self.assertTrue(bad["issues"])
        self.pull(bad)
        data = self.merged()
        self.assertTrue(data["runs"][0]["retained"])
        self.assertEqual(data["p0"]["status"], "degraded")


if __name__ == "__main__":
    unittest.main()
