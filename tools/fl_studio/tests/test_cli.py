"""Exercise complete revision creation and preservation on failure."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import cli
from quality import audit


class CompositionCliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.brief = self.root / "brief.json"
        self.brief.write_text(json.dumps({"style": "warm_lofi", "bars": 4, "seed": 42}), encoding="utf-8")
        self.output = self.root / "draft-01"

    def test_generation_creates_a_complete_editable_revision(self):
        original_brief = self.brief.read_bytes()
        result = cli.generate(self.brief, self.output)
        self.assertTrue(result["passed"])
        self.assertEqual(result["output"], str(self.output.resolve()))
        self.assertEqual(result["tracks"], 7)
        self.assertGreater(result["notes"], 0)
        self.assertEqual({path.name for path in self.output.iterdir()},
                         {"composition.json", "validation.json", "composition.mid", "READ_ME.txt", "parts"})
        composition = json.loads((self.output / "composition.json").read_text(encoding="utf-8"))
        report = json.loads((self.output / "validation.json").read_text(encoding="utf-8"))
        self.assertTrue(audit(composition)["passed"])
        self.assertEqual(report, audit(composition))
        self.assertEqual({path.stem for path in (self.output / "parts").iterdir()},
                         {track["name"] for track in composition["tracks"]})
        self.assertTrue((self.output / "composition.mid").read_bytes().startswith(b"MThd"))
        self.assertEqual(self.brief.read_bytes(), original_brief)
        self.assertFalse(list(self.root.glob(".openmine-composition-*")))

    def test_existing_output_is_preserved_byte_for_byte(self):
        cli.generate(self.brief, self.output)
        before = {str(path.relative_to(self.output)): path.read_bytes()
                  for path in self.output.rglob("*") if path.is_file()}
        with self.assertRaisesRegex(ValueError, "already exists"):
            cli.generate(self.brief, self.output)
        after = {str(path.relative_to(self.output)): path.read_bytes()
                 for path in self.output.rglob("*") if path.is_file()}
        self.assertEqual(before, after)

    def test_same_brief_can_create_a_reproducible_new_revision(self):
        cli.generate(self.brief, self.output)
        second = self.root / "draft-02"
        cli.generate(self.brief, second)
        for relative in ("composition.json", "composition.mid", "parts/bass.mid"):
            self.assertEqual((self.output / relative).read_bytes(), (second / relative).read_bytes())

    def test_invalid_briefs_leave_no_output(self):
        for content in ("{not json}", "[]", '"text"', '{"unknown": 1}',
                        '{"density": NaN}', '{"bpm": true}', '{"seed": -1}'):
            with self.subTest(content=content):
                self.brief.write_text(content, encoding="utf-8")
                with self.assertRaises((ValueError, TypeError)):
                    cli.generate(self.brief, self.output)
                self.assertFalse(self.output.exists())
                self.assertFalse(list(self.root.glob(".openmine-composition-*")))

    def test_oversized_brief_is_rejected_before_generation(self):
        self.brief.write_text(" " * 65537, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "64 KiB"):
            cli.generate(self.brief, self.output)
        self.assertFalse(self.output.exists())

    def test_input_file_cannot_be_overwritten_as_the_output(self):
        original = self.brief.read_bytes()
        with self.assertRaises(ValueError):
            cli.generate(self.brief, self.brief)
        self.assertEqual(original, self.brief.read_bytes())

    def test_failed_export_removes_staging_and_preserves_neighbor_files(self):
        neighbor = self.root / "keep.wav"
        neighbor.write_bytes(b"existing audio")
        with patch.object(cli, "to_midi", side_effect=ValueError("simulated export failure")):
            with self.assertRaisesRegex(ValueError, "simulated export failure"):
                cli.generate(self.brief, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".openmine-composition-*")))
        self.assertEqual(neighbor.read_bytes(), b"existing audio")

    def test_concurrently_created_output_is_not_replaced(self):
        original_export = cli.to_midi
        created = False
        def competing_export(*args, **kwargs):
            nonlocal created
            if not created:
                created = True
                self.output.mkdir()
                (self.output / "other-work.txt").write_text("keep", encoding="utf-8")
            return original_export(*args, **kwargs)
        with patch.object(cli, "to_midi", side_effect=competing_export):
            with self.assertRaisesRegex(ValueError, "created during generation"):
                cli.generate(self.brief, self.output)
        self.assertEqual((self.output / "other-work.txt").read_text(encoding="utf-8"), "keep")
        self.assertEqual(len(list(self.output.iterdir())), 1)
        self.assertFalse(list(self.root.glob(".openmine-composition-*")))

    def test_command_line_success_reports_json(self):
        result = subprocess.run([sys.executable, "-B", str(TOOLS / "cli.py"),
                                 "--brief", str(self.brief), "--output", str(self.output)],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["passed"])
        self.assertEqual(report["tracks"], 7)

    def test_command_line_invalid_input_exits_cleanly(self):
        self.brief.write_text('{"bars": 0}', encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", str(TOOLS / "cli.py"),
                                 "--brief", str(self.brief), "--output", str(self.output)],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Cannot generate composition:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
