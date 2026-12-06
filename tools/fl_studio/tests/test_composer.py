"""Behavioral tests for the composer and independent output audit."""

import copy
import itertools
import json
import math
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openmine_composer import compose
from quality import audit


class ComposerContractTests(unittest.TestCase):
    def test_default_is_a_serializable_valid_composition(self):
        song = compose({})
        json.dumps(song, allow_nan=False)
        report = audit(song)
        self.assertTrue(report["passed"], report["errors"])
        self.assertGreater(report["metrics"]["note_count"], 0)

    def test_generation_is_reproducible_and_does_not_mutate_inputs(self):
        config = {"style": "warm_lofi", "root": 6, "scale": "dorian", "seed": 123456}
        original = copy.deepcopy(config)
        first = compose(config)
        self.assertEqual(first, compose(config))
        self.assertEqual(config, original)
        first["tracks"][0]["notes"].clear()
        self.assertTrue(compose(config)["tracks"][0]["notes"])

    def test_seed_changes_notes_not_just_metadata(self):
        first = compose({"seed": 12})["tracks"]
        second = compose({"seed": 93})["tracks"]
        self.assertNotEqual(first, second)

    def test_does_not_change_global_random_state(self):
        state = random.getstate()
        compose({"seed": 37})
        self.assertEqual(state, random.getstate())

    def test_style_key_length_and_extreme_controls_preserve_contract(self):
        for style, scale, root, bars in itertools.product(
            ("dark_trap", "warm_lofi", "melodic"),
            ("minor", "major", "dorian"),
            (0, 1, 11), (4, 8, 16, 32),
        ):
            for seed, density, swing in ((0, 0, 0), (42, 0.5, 0.16), (2147483647, 1, 0.3)):
                config = dict(style=style, scale=scale, root=root, bars=bars,
                              seed=seed, density=density, swing=swing)
                with self.subTest(**config):
                    song = compose(config)
                    report = audit(song)
                    self.assertTrue(report["passed"], report["errors"][:12])
                    self.assertEqual(song["total_beats"], bars * 4)

    def test_every_pitch_class_is_supported(self):
        for root, scale in itertools.product(range(12), ("minor", "major", "dorian")):
            with self.subTest(root=root, scale=scale):
                report = audit(compose({"root": root, "scale": scale, "bars": 4}))
                self.assertTrue(report["passed"], report["errors"][:12])

    def test_invalid_configuration_is_rejected(self):
        invalid = [None, [], "{}", {"unknown": 1}, {"root": True}, {"root": -1},
                   {"root": 12}, {"root": 1.0}, {"scale": "chromatic"},
                   {"style": "anything"}, {"bars": True}, {"bars": 3}, {"bars": 8.0},
                   {"bpm": False}, {"bpm": 59}, {"bpm": 181}, {"bpm": "120"},
                   {"bpm": math.inf}, {"density": math.nan}, {"density": -0.01},
                   {"density": 1.01}, {"density": True}, {"swing": math.inf},
                   {"swing": -0.01}, {"swing": 0.31}, {"swing": False},
                   {"seed": -1}, {"seed": 2147483648}, {"seed": 1.0}, {"seed": True}]
        for config in invalid:
            with self.subTest(config=config):
                with self.assertRaises((ValueError, TypeError)):
                    compose(config)


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.song = compose({"bars": 8, "seed": 19})

    def track(self, name):
        return next(track for track in self.song["tracks"] if track["name"] == name)

    def assertFailureContaining(self, text):
        report = audit(self.song)
        self.assertFalse(report["passed"])
        self.assertTrue(any(text in item for item in report["errors"]), report["errors"])

    def test_audit_is_read_only_and_explains_scope(self):
        original = copy.deepcopy(self.song)
        report = audit(self.song)
        self.assertEqual(original, self.song)
        self.assertIn("taste", report["metrics"]["scope"])
        self.assertNotIn("score", report)

    def test_rejects_note_beyond_phrase(self):
        self.track("melody")["notes"][0]["duration"] = self.song["total_beats"] + 1
        self.assertFailureContaining("extends beyond")

    def test_rejects_nonfinite_and_boolean_values(self):
        for field, value in (("start", math.nan), ("duration", math.inf),
                             ("pitch", True), ("velocity", False)):
            with self.subTest(field=field):
                song = copy.deepcopy(self.song)
                song["tracks"][0]["notes"][0][field] = value
                self.assertFalse(audit(song)["passed"])

    def test_rejects_out_of_scale_pitch(self):
        note = self.track("melody")["notes"][0]
        from quality import SCALES
        classes = {(self.song["config"]["root"] + step) % 12
                   for step in SCALES[self.song["config"]["scale"]]}
        note["pitch"] = next(p for p in range(60, 72) if p % 12 not in classes)
        self.assertFailureContaining("outside the selected scale")

    def test_overflowed_note_end_is_reported_without_crashing(self):
        # Each operand passes a finite-number check; their sum does not.
        # Huge integers raise during float conversion, while floats become inf.
        for start, duration in ((10 ** 308, 10 ** 308), (1e308, 1e308)):
            with self.subTest(number_type=type(start).__name__):
                song = copy.deepcopy(self.song)
                song["tracks"][0]["notes"][0].update(start=start, duration=duration)
                report = audit(song)
                self.assertFalse(report["passed"])
                self.assertTrue(any("invalid computed end time" in error
                                    for error in report["errors"]), report["errors"])
                json.dumps(report, allow_nan=False)

    def test_rejects_overlapping_same_pitch(self):
        track = self.track("chords")
        track["notes"].append(copy.deepcopy(track["notes"][0]))
        self.assertFailureContaining("overlapping notes")

    def test_rejects_polyphonic_bass_even_at_different_pitches(self):
        track = self.track("bass")
        extra = copy.deepcopy(track["notes"][0])
        extra["pitch"] += 12
        track["notes"].append(extra)
        self.assertFailureContaining("not monophonic")

    def test_allows_exact_note_boundaries(self):
        track = self.track("bass")
        pitch = track["notes"][0]["pitch"]
        track["notes"] = [{"pitch": pitch, "start": 0, "duration": 1, "velocity": 90},
                          {"pitch": pitch, "start": 1, "duration": 1, "velocity": 80}]
        self.assertTrue(audit(self.song)["passed"])

    def test_missing_and_duplicate_parts_are_rejected(self):
        self.song["tracks"].pop()
        self.assertFailureContaining("Missing track")
        self.song = compose({})
        self.song["tracks"].append(copy.deepcopy(self.song["tracks"][0]))
        self.assertFailureContaining("appears more than once")

    def test_wrong_channel_and_empty_key_part_are_rejected(self):
        self.track("kick")["channel"] = 0
        self.track("melody")["notes"] = []
        self.assertFailureContaining("MIDI channel 10")
        self.assertFailureContaining("melody is empty")

    def test_sparse_phrase_is_an_audition_warning(self):
        track = self.track("melody")
        note = copy.deepcopy(track["notes"][0])
        note.update(start=0, duration=0.5)
        track["notes"] = [note]
        report = audit(self.song)
        self.assertTrue(report["passed"], report["errors"])
        self.assertTrue(any("melody is silent throughout bars 5-8" in warning
                            for warning in report["warnings"]))

    def test_malformed_external_data_returns_errors_without_crashing(self):
        bad_values = [None, [], "song", {}, {"config": []},
                      {"config": {"scale": []}, "tracks": []}]
        for value in bad_values:
            with self.subTest(value=value):
                self.assertFalse(audit(value)["passed"])
        for path, value in (("tracks", [None]), ("total_beats", math.inf),
                            ("sections", None), ("schema_version", True)):
            song = copy.deepcopy(self.song)
            song[path] = value
            self.assertFalse(audit(song)["passed"])


if __name__ == "__main__":
    unittest.main()
