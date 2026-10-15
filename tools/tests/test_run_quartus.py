from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "run_quartus.py"
SPEC = importlib.util.spec_from_file_location("run_quartus", SCRIPT)
assert SPEC and SPEC.loader
run_quartus = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = run_quartus
SPEC.loader.exec_module(run_quartus)


class QuartusParserTests(unittest.TestCase):
    def test_flow_and_worst_matching_setup_timing(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            flow = root / "flow.rpt"
            sta = root / "sta.summary"
            flow.write_text(
                "; Flow Status ; Successful - Tue Aug 18 2026 ;\n", encoding="utf-8"
            )
            sta.write_text(
                """Type  : Setup 'unrelated_clock'
Slack : -9.999
TNS   : -1.000

Type  : Setup 'path.coreclkout_hip'
Slack : -0.775
TNS   : -100.000

Type  : Setup 'another.coreclkout_hip'
Slack : -0.810
TNS   : -120.000
""",
                encoding="utf-8",
            )
            self.assertEqual(run_quartus.parse_flow_status(flow), "Successful - Tue Aug 18 2026")
            self.assertEqual(
                run_quartus.parse_setup_timing(sta, "coreclkout_hip"),
                (-0.810, -120.000),
            )

    def test_error_scan_does_not_reject_zero_error_summary(self) -> None:
        self.assertFalse(run_quartus.contains_quartus_error("Errors: 0, Warnings: 4"))
        self.assertTrue(run_quartus.contains_quartus_error("Error (12345): bad RTL"))
        self.assertTrue(run_quartus.contains_quartus_error("Errors: 2"))


class QuartusRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.project_dir = self.root / "hardware_test_design"
        self.project_dir.mkdir()
        (self.project_dir / "cxltyp2_ed.qpf").write_text("PROJECT_REVISION = cxltyp2_ed\n")
        (self.project_dir / "cxltyp2_ed.qsf").write_text("# test\n")

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def fake_tool(self, wns: float = 0.100) -> Path:
        tool = self.root / "fake_quartus.py"
        tool.write_text(
            f"""#!/usr/bin/env python3
import sys
from pathlib import Path
if '--version' in sys.argv:
    print('Fake Quartus')
    print('Version 25.3.0 Test')
    raise SystemExit(0)
out = Path('output_files')
out.mkdir(exist_ok=True)
if '--quick_elab' in sys.argv:
    (out / 'cxltyp2_ed.syn.quick_elab.rpt').write_text('Analysis successful. Errors: 0\\n')
else:
    (out / 'cxltyp2_ed.flow.rpt').write_text('; Flow Status ; Successful - now ;\\n')
    (out / 'cxltyp2_ed.sta.summary').write_text("Type  : Setup 'path.coreclkout_hip'\\nSlack : {wns:.3f}\\nTNS   : -10.000\\n")
    for stage in ('syn', 'fit', 'fit.plan', 'sta'):
        (out / ('cxltyp2_ed.' + stage + '.rpt')).write_text('Fresh ' + stage + ' report\\n')
        (out / ('cxltyp2_ed.' + stage + '.summary')).write_text('Fresh ' + stage + ' summary\\n') if stage != 'sta' else None
    (out / 'cxltyp2_ed.sof').write_text('Programming data, excluded from evidence archive')
print('Errors: 0')
""",
            encoding="utf-8",
        )
        tool.chmod(0o755)
        return tool

    def test_dry_run_is_read_only(self) -> None:
        log_dir = self.root / "never-created"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            rc = run_quartus.main(
                [
                    "--mode",
                    "quick-elab",
                    "--project-dir",
                    str(self.project_dir),
                    "--log-dir",
                    str(log_dir),
                    "--quartus-syn",
                    "/bin/true",
                    "--dry-run",
                ]
            )
        self.assertEqual(rc, 0)
        self.assertFalse(log_dir.exists())
        self.assertFalse((self.root / ".workflow").exists())
        self.assertEqual(json.loads(output.getvalue())["mode"], "quick-elab")

    def test_fake_full_compile_passes_with_fresh_reports(self) -> None:
        log_dir = self.root / "passing"
        rc = run_quartus.main(
            [
                "--mode",
                "full",
                "--project-dir",
                str(self.project_dir),
                "--log-dir",
                str(log_dir),
                "--quartus-sh",
                str(self.fake_tool(-0.800)),
                "--min-wns", "-0.900",
            ]
        )
        self.assertEqual(rc, 0)
        result = json.loads((log_dir / "result.json").read_text())
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["setup_wns_ns"], -0.8)
        self.assertEqual(result["min_wns_ns"], -0.9)

    def test_fake_full_compile_enforces_timing_gate(self) -> None:
        log_dir = self.root / "timing-fail"
        rc = run_quartus.main(
            [
                "--mode",
                "full",
                "--project-dir",
                str(self.project_dir),
                "--log-dir",
                str(log_dir),
                "--quartus-sh",
                str(self.fake_tool(-0.901)),
            ]
        )
        self.assertEqual(rc, 1)
        result = json.loads((log_dir / "result.json").read_text())
        self.assertEqual(result["status"], "timing_fail")
        self.assertEqual(result["min_wns_ns"], 0.0)

    def run_fake(self, name: str, *, mode: str = "full", tool: Path | None = None) -> tuple[int, dict]:
        log_dir = self.root / name
        rc = run_quartus.main(
            [
                "--mode", mode,
                "--project-dir", str(self.project_dir),
                "--log-dir", str(log_dir),
                "--quartus-sh" if mode == "full" else "--quartus-syn",
                str(tool if tool is not None else self.fake_tool()),
            ]
        )
        return rc, json.loads((log_dir / "result.json").read_text())

    def test_archives_survive_shared_output_overwrite(self) -> None:
        rc, first = self.run_fake("first", tool=self.fake_tool(0.800))
        self.assertEqual(rc, 0)
        archive = json.loads(Path(first["report_archive"]).read_text())
        saved_bytes = {
            name: Path(entry["archived"]).read_bytes()
            for name, entry in archive["reports"].items()
        }
        self.assertIn("cxltyp2_ed.fit.plan.rpt", saved_bytes)
        self.assertIn("cxltyp2_ed.syn.summary", saved_bytes)
        self.assertNotIn("cxltyp2_ed.sof", saved_bytes)
        self.assertTrue(all(entry["fresh"] for entry in archive["reports"].values()))
        rc, second = self.run_fake("second", tool=self.fake_tool(0.100))
        self.assertEqual(rc, 0)
        self.assertEqual(second["setup_wns_ns"], 0.1)
        for name, entry in archive["reports"].items():
            self.assertEqual(Path(entry["archived"]).read_bytes(), saved_bytes[name])
            self.assertEqual(entry["sha256"], hashlib.sha256(saved_bytes[name]).hexdigest())
            self.assertTrue(Path(entry["archived"]).is_relative_to(self.root / "first"))
        self.assertEqual(run_quartus.parse_setup_timing(Path(first["reports"]["sta"]), "coreclkout_hip")[0], 0.8)

    def test_stale_success_reports_are_archived_but_not_used(self) -> None:
        rc, _ = self.run_fake("initial")
        self.assertEqual(rc, 0)
        rc, result = self.run_fake("stale", tool=Path("/bin/true"))
        self.assertEqual(rc, 1)
        self.assertEqual(result["status"], "compile_fail")
        self.assertIsNone(result["setup_wns_ns"])
        self.assertIsNone(result["flow_status"])
        self.assertEqual(result["reports"], {})
        archive = json.loads(Path(result["report_archive"]).read_text())
        self.assertTrue(archive["reports"])
        for entry in archive["reports"].values():
            self.assertFalse(entry["fresh"])
            self.assertFalse(entry["classification_evidence"])
            self.assertIn("stale", Path(entry["archived"]).parts)
            self.assertTrue(Path(entry["archived"]).is_file())

    def test_quick_elaboration_archives_only_fresh_report_as_evidence(self) -> None:
        out = self.project_dir / "output_files"
        out.mkdir()
        (out / "cxltyp2_ed.sta.summary").write_text("Old timing evidence\n")
        rc, result = self.run_fake("quick", mode="quick-elab")
        self.assertEqual(rc, 0)
        self.assertEqual(set(result["reports"]), {"quick_elab"})
        archive = json.loads(Path(result["report_archive"]).read_text())["reports"]
        self.assertTrue(archive["cxltyp2_ed.syn.quick_elab.rpt"]["fresh"])
        self.assertFalse(archive["cxltyp2_ed.sta.summary"]["fresh"])
        self.assertFalse(archive["cxltyp2_ed.sta.summary"]["classification_evidence"])

    def test_copy_failure_cannot_produce_pass(self) -> None:
        with mock.patch.object(run_quartus.shutil, "copy2", side_effect=OSError("archive disk full")):
            rc, result = self.run_fake("copy-failure")
        self.assertEqual(rc, 1)
        self.assertEqual(result["status"], "compile_fail")
        self.assertEqual(result["reports"], {})
        self.assertTrue(any("archive disk full" in reason for reason in result["reasons"]))
        archive = json.loads(Path(result["report_archive"]).read_text())
        self.assertTrue(archive["archive_errors"])
        self.assertTrue(all("archive_error" in entry for entry in archive["reports"].values()))

    def test_archive_manifest_failure_still_records_failed_result(self) -> None:
        with mock.patch.object(run_quartus, "archive_reports", side_effect=OSError("manifest write failed")):
            rc, result = self.run_fake("manifest-failure")
        self.assertEqual(rc, 1)
        self.assertEqual(result["status"], "compile_fail")
        self.assertTrue(any("manifest write failed" in reason for reason in result["reasons"]))

    def test_failed_flow_keeps_fresh_partial_reports(self) -> None:
        def fail_compile(command: list[str], cwd: Path, log: Path) -> int:
            out = cwd / "output_files"
            out.mkdir()
            (out / "cxltyp2_ed.syn.rpt").write_text("Error (123): synthesis failed\n")
            log.write_text("Error (123): synthesis failed\n")
            return 3

        with mock.patch.object(run_quartus, "stream_command", side_effect=fail_compile):
            rc, result = self.run_fake("failed-flow", tool=Path("/bin/true"))
        self.assertEqual(rc, 1)
        self.assertEqual(result["returncode"], 3)
        self.assertEqual(result["status"], "compile_fail")
        archive = json.loads(Path(result["report_archive"]).read_text())
        synthesis = archive["reports"]["cxltyp2_ed.syn.rpt"]
        self.assertTrue(synthesis["fresh"])
        self.assertIn("synthesis failed", Path(synthesis["archived"]).read_text())
        self.assertEqual(set(archive["missing_required"]), {"flow", "sta"})

    def test_report_changed_during_copy_cannot_produce_pass(self) -> None:
        copy2 = run_quartus.shutil.copy2

        def changing_copy(source: Path, destination: Path) -> None:
            copy2(source, destination)
            source.write_text(source.read_text() + "concurrent modification\n")

        with mock.patch.object(run_quartus.shutil, "copy2", side_effect=changing_copy):
            rc, result = self.run_fake("changed-during-copy")
        self.assertEqual(rc, 1)
        self.assertEqual(result["status"], "compile_fail")
        self.assertTrue(any("source changed while archiving" in reason for reason in result["reasons"]))

    def test_direct_runner_rejects_an_existing_worktree_lock(self) -> None:
        sys.path.insert(0, str(SCRIPT.parent))
        from workflow_guard import quartus_lock

        with quartus_lock(self.root), mock.patch.object(run_quartus, "stream_command") as command:
            rc = run_quartus.main([
                "--mode", "full",
                "--project-dir", str(self.project_dir),
                "--log-dir", str(self.root / "locked"),
                "--quartus-sh", "/bin/true",
            ])
        self.assertEqual(rc, 2)
        command.assert_not_called()
        self.assertFalse((self.root / "locked").exists())


if __name__ == "__main__":
    unittest.main()
