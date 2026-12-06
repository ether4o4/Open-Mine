"""Host-contract tests; these do not claim a live FL Studio execution test."""

import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import patch


class _Note:
    def __init__(self, time=0, length=96, number=60):
        self.time = time
        self.length = length
        self.number = number
        self.velocity = 0.8
        self.selected = False


class _Score:
    PPQ = 96
    tsnum = 4
    tsden = 4

    def __init__(self, notes=()):
        self.notes = list(notes)

    @property
    def noteCount(self):
        return len(self.notes)

    def getNote(self, index):
        return self.notes[index]

    def addNote(self, note):
        self.notes.append(note)


class _Form:
    def __init__(self, title="", description=""):
        self.title = title
        self.description = description
        self.values = {}

    def addInputCombo(self, name, choices, value):
        self.values[name] = value

    def addInputKnobInt(self, name, value, minimum, maximum):
        self.values[name] = value

    def addInputKnob(self, name, value, minimum, maximum):
        self.values[name] = value

    def addInputText(self, name, value):
        self.values[name] = value

    def addInputCheckbox(self, name, value):
        self.values[name] = value

    def getInputValue(self, name):
        return self.values[name]


def _plan(config):
    return {
        "schema_version": 1,
        "total_beats": config["bars"] * 4,
        "tracks": [
            {"name": part, "notes": [
                {"pitch": pitch, "start": 0.0, "duration": 0.5, "velocity": 96},
                {"pitch": pitch, "start": 1.125, "duration": 0.25, "velocity": 64},
            ]}
            for part, pitch in (("chords", 60), ("bass", 36), ("melody", 72),
                                ("kick", 36), ("snare", 38), ("closed_hat", 42), ("open_hat", 46))
        ],
    }


class AdapterContractTests(unittest.TestCase):
    def setUp(self):
        self.fl = types.ModuleType("flpianoroll")
        self.fl.Note = _Note
        self.fl.ScriptDialog = _Form
        self.fl.score = _Score()
        composer = types.ModuleType("openmine_composer")
        composer.compose = _plan
        location = pathlib.Path(__file__).with_name("openmine_fl.py")
        specification = importlib.util.spec_from_file_location("_adapter_under_test", location)
        self.adapter = importlib.util.module_from_spec(specification)
        with patch.dict(sys.modules, {"flpianoroll": self.fl, "openmine_composer": composer}):
            specification.loader.exec_module(self.adapter)

    def test_append_preserves_existing_notes_and_aligns_to_next_bar(self):
        original = _Note(time=100, length=300, number=67)
        original_fields = vars(original).copy()
        self.fl.score = _Score([original])
        form = self.adapter.create_part_dialog("chords")
        self.assertEqual(self.adapter.apply_part(form, "chords"), 2)
        self.assertIs(self.fl.score.notes[0], original)
        self.assertEqual(vars(original), original_fields)
        self.assertEqual(self.fl.score.notes[1].time, 768)
        self.assertEqual(self.fl.score.notes[2].time, 876)
        self.assertEqual(self.fl.score.notes[1].length, 48)
        self.assertAlmostEqual(self.fl.score.notes[1].velocity, 96 / 127)

    def test_start_bar_refuses_any_existing_music_before_mutation(self):
        original = _Note(time=400, length=96)
        self.fl.score = _Score([original])
        form = self.adapter.create_part_dialog("melody")
        form.values.update({"Placement": 1, "Start bar": 2})
        with self.assertRaisesRegex(ValueError, "overlaps existing"):
            self.adapter.apply_part(form, "melody")
        self.assertEqual(self.fl.score.notes, [original])

    def test_explicit_start_bar_aligns_parts_with_different_existing_lengths(self):
        form = self.adapter.create_part_dialog("bass")
        form.values.update({"Placement": 1, "Start bar": 9})
        self.fl.score = _Score([_Note(time=0, length=96)])
        self.adapter.apply_part(form, "bass")
        self.assertEqual(self.fl.score.notes[1].time, 8 * 4 * 96)

    def test_sampler_default_and_opt_in_gm_pitches(self):
        form = self.adapter.create_part_dialog("drums")
        form.values["Drum lane"] = 1
        self.adapter.apply_part(form, "drums")
        self.assertEqual([note.number for note in self.fl.score.notes], [60, 60])
        self.fl.score = _Score()
        form.values["Use GM pitch"] = True
        self.adapter.apply_part(form, "drums")
        self.assertEqual([note.number for note in self.fl.score.notes], [38, 38])

    def test_same_dialog_parameters_reach_engine_for_all_parts(self):
        observed = []

        def record(config):
            observed.append(config.copy())
            return _plan(config)

        self.adapter.compose = record
        for part in ("chords", "bass", "melody", "drums"):
            self.fl.score = _Score()
            form = self.adapter.create_part_dialog(part)
            form.values["Seed"] = "2147483647"
            self.adapter.apply_part(form, part)
        self.assertEqual(len(observed), 4)
        self.assertTrue(all(config == observed[0] for config in observed))
        self.assertEqual(observed[0]["seed"], 2147483647)

    def test_invalid_generated_note_leaves_score_untouched(self):
        def invalid(config):
            result = _plan(config)
            result["tracks"][0]["notes"][1]["velocity"] = 128
            return result

        self.adapter.compose = invalid
        original = _Note()
        self.fl.score = _Score([original])
        with self.assertRaises(ValueError):
            self.adapter.apply_part(self.adapter.create_part_dialog("chords"), "chords")
        self.assertEqual(self.fl.score.notes, [original])

    def test_non_four_four_and_invalid_seed_are_rejected(self):
        form = self.adapter.create_part_dialog("chords")
        self.fl.score.tsnum = 3
        with self.assertRaisesRegex(ValueError, "4/4"):
            self.adapter.apply_part(form, "chords")
        self.fl.score.tsnum = 4
        for seed in ("-1", "1.5", "2147483648", "NaN", "", "١٧"):
            form.values["Seed"] = seed
            with self.assertRaises(ValueError):
                self.adapter.apply_part(form, "chords")
        self.assertEqual(self.fl.score.noteCount, 0)

    def test_quantization_collision_is_rejected_before_insertion(self):
        def collision(config):
            result = _plan(config)
            result["tracks"][0]["notes"] = [
                {"pitch": 60, "start": 0.0, "duration": 0.001, "velocity": 80},
                {"pitch": 60, "start": 0.002, "duration": 0.001, "velocity": 80},
            ]
            return result

        self.adapter.compose = collision
        with self.assertRaisesRegex(ValueError, "PPQ"):
            self.adapter.apply_part(self.adapter.create_part_dialog("chords"), "chords")
        self.assertEqual(self.fl.score.noteCount, 0)

    def test_native_insertion_failure_does_not_delete_existing_notes(self):
        original = _Note()
        self.fl.score = _Score([original])

        def fail(note):
            raise RuntimeError("Simulated host failure")

        self.fl.score.addNote = fail
        with self.assertRaisesRegex(RuntimeError, "Cancel this preview or Undo"):
            self.adapter.apply_part(self.adapter.create_part_dialog("chords"), "chords")
        self.assertEqual(self.fl.score.notes, [original])


if __name__ == "__main__":
    unittest.main()
