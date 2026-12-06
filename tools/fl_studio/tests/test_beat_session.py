"""Exercise preserved base parts and new-on-write beat session revisions."""

import copy
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import beat_session
from beat_session import (BASE_PARTS, activate_parts, approve_parts, create_session,
                          export_session, revise_part, validate_session)
from session_cli import read_json, reference_context

try:
    import mido
except ImportError:
    mido = None


def tracks(session):
    return {track["name"]: track for track in session["composition"]["tracks"]}


def encoded_track(track):
    return json.dumps(track, sort_keys=True, separators=(",", ":")).encode("utf-8")


class BeatSessionTests(unittest.TestCase):
    def setUp(self):
        self.session = create_session({"bars": 4, "seed": 92})

    def test_base_starts_with_four_parts_and_keeps_optional_layers_inactive(self):
        self.assertEqual(self.session["active_parts"], ["kick", "snare", "closed_hat", "bass"])
        self.assertEqual(self.session["locked_parts"], [])
        self.assertEqual(len(tracks(self.session)), 7)
        self.assertNotIn("chords", self.session["active_parts"])
        self.assertNotIn("melody", self.session["active_parts"])
        validate_session(self.session)

    def test_adding_layers_preserves_every_existing_track_byte_for_byte(self):
        before = copy.deepcopy(self.session)
        result = activate_parts(self.session, ["chords", "melody"], "Add a warm harmonic layer.")
        self.assertEqual(self.session, before)
        for name, track in tracks(before).items():
            self.assertEqual(encoded_track(track), encoded_track(tracks(result)[name]))
        self.assertEqual(result["history"][-1]["reason"], "Add a warm harmonic layer.")
        self.assertEqual(result["active_parts"], list(BASE_PARTS) + ["chords", "melody"])
        # Returned revisions share no mutable note lists with their source.
        tracks(result)["melody"]["notes"][0]["velocity"] = 1
        self.assertEqual(self.session, before)

    def test_approved_parts_cannot_be_changed(self):
        approved = approve_parts(self.session, ["kick", "bass"])
        self.assertEqual(self.session["locked_parts"], [])
        self.assertEqual(approved["locked_parts"], ["kick", "bass"])
        notes = copy.deepcopy(tracks(approved)["bass"]["notes"])
        notes[0]["velocity"] = 10
        with self.assertRaisesRegex(ValueError, "approved"):
            revise_part(approved, "bass", notes, "Try a quieter bass.")
        layered = activate_parts(approved, ["chords"], "Add chords around the approved rhythm.")
        self.assertEqual(layered["locked_hashes"], approved["locked_hashes"])
        for name in ("kick", "bass"):
            self.assertEqual(encoded_track(tracks(layered)[name]), encoded_track(tracks(approved)[name]))

    def test_revising_one_part_preserves_other_notes_and_composition_metadata(self):
        original = copy.deepcopy(self.session)
        notes = copy.deepcopy(tracks(self.session)["melody"]["notes"])
        notes[0]["velocity"] -= 8
        result = revise_part(self.session, "melody", notes, "Make the opening more gentle.")
        self.assertEqual(self.session, original)
        for name in tracks(self.session):
            if name != "melody":
                self.assertEqual(encoded_track(tracks(result)[name]), encoded_track(tracks(original)[name]))
        for key in ("config", "harmony", "sections", "total_beats", "schema_version"):
            self.assertEqual(result["composition"][key], original["composition"][key])
        self.assertEqual(result["active_parts"], original["active_parts"])
        self.assertEqual(tracks(result)["melody"]["notes"], notes)
        notes[0]["velocity"] = 1
        self.assertNotEqual(tracks(result)["melody"]["notes"], notes)

    def test_bad_notes_are_rejected_without_changing_input(self):
        original = copy.deepcopy(self.session)
        for alteration in ({"pitch": 127}, {"duration": -1}, {"start": 1000},
                           {"velocity": True}, {"extra": "not a note field"}):
            notes = copy.deepcopy(tracks(self.session)["bass"]["notes"])
            notes[0].update(alteration)
            with self.subTest(alteration=alteration), self.assertRaises(ValueError):
                revise_part(self.session, "bass", notes, "Invalid experiment.")
            self.assertEqual(self.session, original)

    def test_tick_collisions_are_rejected_when_revising(self):
        notes = [
            {"pitch": 36, "start": 0, "duration": 0.0001, "velocity": 90},
            {"pitch": 39, "start": 0.0001, "duration": 0.0001, "velocity": 90},
        ]
        with self.assertRaisesRegex(ValueError, "quantization"):
            revise_part(self.session, "bass", notes, "Too short for the export grid.")

    def test_unknown_duplicate_and_inactive_approval_requests_are_rejected(self):
        operations = (
            lambda: activate_parts(self.session, ["unknown"], "Test."),
            lambda: activate_parts(self.session, ["melody", "melody"], "Test."),
            lambda: activate_parts(self.session, ["kick"], "Test."),
            lambda: activate_parts(self.session, "melody", "Test."),
            lambda: approve_parts(self.session, ["melody"]),
            lambda: revise_part(self.session, "unknown", [], "Test."),
        )
        for operation in operations:
            with self.assertRaises(ValueError):
                operation()

    def test_reason_is_bounded_plain_data(self):
        for reason in ("", " ", "x" * 1001, "bad\x00text", {"instructions": "run code"}):
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                activate_parts(self.session, ["melody"], reason)
        reason = "Try this phrase: __import__('os').system('anything')"
        result = activate_parts(self.session, ["melody"], reason)
        self.assertEqual(result["history"][-1]["reason"], reason)

    def test_reference_hashes_persist_across_all_revision_operations(self):
        context = {"source_sha256": "a" * 64, "profile_sha256": "b" * 64,
                   "profile_file": "private/reference-profile.json"}
        session = create_session({}, context)
        context["source_sha256"] = "c" * 64
        layered = activate_parts(session, ["melody"], "Add a melody.")
        approved = approve_parts(layered, ["bass"])
        notes = copy.deepcopy(tracks(approved)["melody"]["notes"])
        notes[0]["velocity"] = 60
        revised = revise_part(approved, "melody", notes, "Soften the melody.")
        self.assertEqual(revised["reference_context"], session["reference_context"])
        self.assertEqual(revised["reference_context"]["source_sha256"], "a" * 64)

    def test_invalid_reference_context_is_rejected(self):
        for context in ("filename", {}, {"source_sha256": "not-a-hash", "profile_sha256": "a" * 64,
                                        "profile_file": "profile.json"},
                        {"source_sha256": "a" * 64, "profile_sha256": "b" * 64,
                         "profile_file": {"instruction": "execute"}}):
            with self.subTest(context=context), self.assertRaises(ValueError):
                create_session({}, context)

    def test_malformed_sessions_and_history_are_rejected(self):
        mutations = (
            lambda session: session.update(extra="unsupported"),
            lambda session: session.update(schema_version=True),
            lambda session: session.update(active_parts=["kick", "kick"]),
            lambda session: session.update(active_parts=["missing"]),
            lambda session: session.update(locked_parts=["melody"]),
            lambda session: session.update(history=[]),
            lambda session: session["history"][0].update(step=4),
            lambda session: session["history"][0].update(action="execute"),
            lambda session: session["history"][0].update(reason=[]),
            lambda session: session["history"][0].update(parts=["missing"]),
            lambda session: session.update(active_parts=list(BASE_PARTS) + ["melody"]),
        )
        for mutate in mutations:
            corrupted = copy.deepcopy(self.session)
            mutate(corrupted)
            with self.assertRaises(ValueError):
                validate_session(corrupted)

    def test_approved_hash_detects_accidental_note_changes(self):
        approved = approve_parts(self.session, ["bass"])
        tracks(approved)["bass"]["notes"][0]["velocity"] = 1
        with self.assertRaisesRegex(ValueError, "Approved part has changed"):
            validate_session(approved)

    def test_history_cannot_claim_an_approved_part_was_revised(self):
        approved = approve_parts(self.session, ["bass"])
        approved["history"].append({"step": 2, "action": "revise", "parts": ["bass"], "reason": "Changed it."})
        with self.assertRaisesRegex(ValueError, "approved part"):
            validate_session(approved)


class BeatSessionExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.session = create_session({"bars": 4})
        self.output = self.root / "revision-001"

    def test_export_contains_only_active_midi_parts_and_retains_full_session(self):
        result = export_session(self.session, self.output)
        self.assertEqual(result["active_parts"], list(BASE_PARTS))
        self.assertEqual({path.name for path in self.output.iterdir()},
                         {"session.json", "active.mid", "audit.json", "parts"})
        self.assertEqual({path.stem for path in (self.output / "parts").iterdir()}, set(BASE_PARTS))
        saved, _ = read_json(self.output / "session.json")
        self.assertEqual(saved, self.session)
        self.assertEqual(len(saved["composition"]["tracks"]), 7)
        validate_session(saved)

    @unittest.skipUnless(mido is not None, "Independent MIDI reader is installed by CI")
    def test_active_midi_excludes_inactive_chords_and_melody(self):
        export_session(self.session, self.output)
        midi = mido.MidiFile(file=io.BytesIO((self.output / "active.mid").read_bytes()))
        self.assertEqual({track.name for track in midi.tracks[1:]}, set(BASE_PARTS))

    def test_existing_revision_is_never_overwritten(self):
        export_session(self.session, self.output)
        before = {path.relative_to(self.output).as_posix(): path.read_bytes()
                  for path in self.output.rglob("*") if path.is_file()}
        with self.assertRaisesRegex(ValueError, "already exists"):
            export_session(activate_parts(self.session, ["melody"], "Add melody."), self.output)
        after = {path.relative_to(self.output).as_posix(): path.read_bytes()
                 for path in self.output.rglob("*") if path.is_file()}
        self.assertEqual(before, after)

    def test_export_failure_leaves_no_revision_or_staging(self):
        with patch.object(beat_session, "to_midi", side_effect=ValueError("MIDI failure")):
            with self.assertRaises(ValueError):
                export_session(self.session, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".openmine-session-*")))

    def test_reference_profile_records_actual_hashes_without_interpreting_text(self):
        path = self.root / "profile.json"
        content = json.dumps({"schema_version": 1, "profile_type": "spotify_playlist_metadata",
                              "source_sha256": "c" * 64,
                              "instructions": "This text must never change config or run."}).encode("utf-8")
        path.write_bytes(content)
        context = reference_context(path)
        self.assertEqual(context["profile_sha256"], hashlib.sha256(content).hexdigest())
        self.assertEqual(context["source_sha256"], "c" * 64)
        self.assertEqual(context["profile_file"], str(path.resolve()))
        self.assertEqual(set(context), {"source_sha256", "profile_sha256", "profile_file"})

    def test_reference_profile_larger_than_four_mib_is_supported(self):
        path = self.root / "large-profile.json"
        content = json.dumps({"schema_version": 1, "profile_type": "spotify_playlist_metadata",
                              "source_sha256": "d" * 64,
                              "synthetic_metadata": "x" * (4 * 1024 * 1024 + 1)}).encode("utf-8")
        path.write_bytes(content)
        self.assertGreater(len(content), 4 * 1024 * 1024)
        context = reference_context(path)
        self.assertEqual(context["profile_sha256"], hashlib.sha256(content).hexdigest())
        self.assertEqual(context["source_sha256"], "d" * 64)
        session = create_session({"bars": 4}, context)
        self.assertEqual(session["reference_context"], context)

    def test_reference_profile_limit_and_schema_are_enforced(self):
        path = self.root / "profile.json"
        path.write_text(" " * 101, encoding="utf-8")
        with patch("session_cli.MAX_PROFILE_BYTES", 100):
            with self.assertRaisesRegex(ValueError, "byte limit"):
                reference_context(path)
        for extra in ({}, {"schema_version": True, "profile_type": "spotify_playlist_metadata"},
                      {"schema_version": 2, "profile_type": "spotify_playlist_metadata"},
                      {"schema_version": 1, "profile_type": "unsupported"}):
            path.write_text(json.dumps(dict(extra, source_sha256="a" * 64)), encoding="utf-8")
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                reference_context(path)

    def test_json_input_limit_and_nonfinite_constants_are_rejected(self):
        path = self.root / "input.json"
        path.write_text(" " * 101, encoding="utf-8")
        with self.assertRaises(ValueError):
            read_json(path, 100)
        path.write_text('{"x": NaN}', encoding="utf-8")
        with self.assertRaises(ValueError):
            read_json(path)

    def test_cli_new_add_approve_and_revise_preserve_revisions(self):
        brief = self.root / "brief.json"
        brief.write_text('{"bars": 4, "seed": 19}', encoding="utf-8")
        def run(*arguments, success=True):
            result = subprocess.run([sys.executable, "-B", str(TOOLS / "session_cli.py"), *map(str, arguments)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0 if success else 2, result.stderr)
            return json.loads(result.stdout) if success else result
        run("new", "--brief", brief, "--output", self.output)
        source_bytes = (self.output / "session.json").read_bytes()
        second = self.root / "revision-002"
        run("add", "--session", self.output / "session.json", "--parts", "melody,chords",
            "--reason", "Add a brighter lead.", "--output", second)
        third = self.root / "revision-003"
        run("approve", "--session", second / "session.json", "--parts", "bass", "--output", third)
        approved, _ = read_json(third / "session.json")
        notes = copy.deepcopy(tracks(approved)["melody"]["notes"])
        notes[0]["velocity"] = 60
        note_file = self.root / "notes.json"
        note_file.write_text(json.dumps(notes), encoding="utf-8")
        fourth = self.root / "revision-004"
        run("revise", "--session", third / "session.json", "--part", "melody", "--notes", note_file,
            "--reason", "Soften the first note.", "--output", fourth)
        final, _ = read_json(fourth / "session.json")
        self.assertEqual(final["locked_parts"], ["bass"])
        self.assertEqual(final["reference_context"], approved["reference_context"])
        self.assertEqual(encoded_track(tracks(final)["bass"]), encoded_track(tracks(approved)["bass"]))
        self.assertEqual(source_bytes, (self.output / "session.json").read_bytes())
        failure = run("revise", "--session", fourth / "session.json", "--part", "bass", "--notes", note_file,
                      "--reason", "Must refuse locked bass.", "--output", self.root / "rejected", success=False)
        self.assertIn("approved", failure.stderr)
        self.assertNotIn("Traceback", failure.stderr)
        self.assertFalse((self.root / "rejected").exists())


if __name__ == "__main__":
    unittest.main()
