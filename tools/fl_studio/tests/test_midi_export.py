"""Validate exported events with an independent MIDI parser when available."""

import copy
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from midi_export import to_midi
from openmine_composer import compose
from quality import audit

try:
    import mido
except ImportError:
    mido = None


def read_notes(track):
    """Pair independently parsed note messages, rejecting dangling notes."""
    tick = 0
    active = {}
    notes = []
    for message in track:
        tick += message.time
        if message.type not in ("note_on", "note_off"):
            continue
        key = message.channel, message.note
        if message.type == "note_on" and message.velocity > 0:
            if key in active:
                raise AssertionError("A pitch restarted before its previous note ended")
            active[key] = (tick, message.velocity)
        else:
            if key not in active:
                raise AssertionError("A note ended without a corresponding note-on")
            start, velocity = active.pop(key)
            notes.append((start, tick, message.note, velocity, message.channel))
    if active:
        raise AssertionError("MIDI contains hanging notes")
    return sorted(notes), tick


class MidiInputValidationTests(unittest.TestCase):
    def setUp(self):
        self.composition = compose({"bars": 4, "seed": 17})

    def test_invalid_ppq_is_rejected(self):
        for value in (True, False, 0, 23, 32768, -480, 480.0, "480", None):
            with self.subTest(ppq=value), self.assertRaises(ValueError):
                to_midi(self.composition, ppq=value)

    def test_unknown_or_empty_track_selection_is_rejected(self):
        for selection in ([], ["missing"], ["bass", "missing"]):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                to_midi(self.composition, track_names=selection)

    def test_corrupt_composition_cannot_be_exported(self):
        malformed = copy.deepcopy(self.composition)
        malformed["tracks"][0]["notes"][0]["duration"] = -1
        with self.assertRaisesRegex(ValueError, "validation"):
            to_midi(malformed)
        # Filtering must not hide corrupt source data on an unselected track.
        with self.assertRaisesRegex(ValueError, "validation"):
            to_midi(malformed, track_names=["bass"])

    def test_export_does_not_mutate_the_composition(self):
        before = copy.deepcopy(self.composition)
        to_midi(self.composition, track_names=["bass"])
        self.assertEqual(before, self.composition)

    def test_sub_tick_same_pitch_notes_are_rejected_after_quantization(self):
        chords = next(track for track in self.composition["tracks"] if track["name"] == "chords")
        chords["notes"] = [
            {"pitch": 60, "start": 0, "duration": 0.0001, "velocity": 90},
            {"pitch": 60, "start": 0.0001, "duration": 0.0001, "velocity": 80},
        ]
        self.assertTrue(audit(self.composition)["passed"])
        with self.assertRaisesRegex(ValueError, "overlap.*quantization"):
            to_midi(self.composition)

    def test_quantization_cannot_make_a_monophonic_part_polyphonic(self):
        bass = next(track for track in self.composition["tracks"] if track["name"] == "bass")
        bass["notes"] = [
            {"pitch": 36, "start": 0, "duration": 0.0001, "velocity": 90},
            {"pitch": 39, "start": 0.0001, "duration": 0.0001, "velocity": 80},
        ]
        self.assertTrue(audit(self.composition)["passed"])
        with self.assertRaisesRegex(ValueError, "quantization.*polyphonic"):
            to_midi(self.composition)

    def test_overlapping_same_channel_pitch_across_selected_tracks_is_rejected(self):
        snare = next(track for track in self.composition["tracks"] if track["name"] == "snare")
        snare["notes"] = [{"pitch": 36, "start": 0, "duration": 0.1, "velocity": 90}]
        self.assertTrue(audit(self.composition)["passed"])
        with self.assertRaisesRegex(ValueError, "MIDI channel 10 pitch 36"):
            to_midi(self.composition)
        # A separately exported lane has no collision with an absent lane.
        self.assertTrue(to_midi(self.composition, track_names=["snare"]).startswith(b"MThd"))


@unittest.skipUnless(mido is not None, "Independent MIDI reader mido is installed in GitHub Actions")
class IndependentMidiReaderTests(unittest.TestCase):
    def parse(self, composition, **kwargs):
        return mido.MidiFile(file=io.BytesIO(to_midi(composition, **kwargs)))

    def test_conductor_and_track_metadata_are_readable(self):
        composition = compose({"bpm": 92.5, "bars": 8})
        midi = self.parse(composition, ppq=960)
        self.assertEqual(midi.type, 1)
        self.assertEqual(midi.ticks_per_beat, 960)
        self.assertEqual(len(midi.tracks), 8)
        tempos = [item for item in midi.tracks[0] if item.type == "set_tempo"]
        self.assertEqual(len(tempos), 1)
        self.assertAlmostEqual(mido.tempo2bpm(tempos[0].tempo), 92.5, places=3)
        signatures = [item for item in midi.tracks[0] if item.type == "time_signature"]
        self.assertEqual([(item.numerator, item.denominator) for item in signatures], [(4, 4)])
        self.assertEqual([track.name for track in midi.tracks[1:]],
                         [track["name"] for track in composition["tracks"]])
        self.assertFalse(any(item.type == "program_change" for track in midi.tracks for item in track))

    def test_notes_round_trip_across_styles_and_supported_time_resolutions(self):
        for style in ("dark_trap", "warm_lofi", "melodic"):
            composition = compose({"style": style, "root": 11, "bars": 8,
                                   "density": 1, "swing": 0.3, "seed": 819})
            for ppq in (24, 480, 960, 32767):
                with self.subTest(style=style, ppq=ppq):
                    midi = self.parse(composition, ppq=ppq)
                    for source, parsed in zip(composition["tracks"], midi.tracks[1:]):
                        actual, end_tick = read_notes(parsed)
                        expected = sorted((round(note["start"] * ppq),
                                           max(round(note["start"] * ppq) + 1,
                                               round((note["start"] + note["duration"]) * ppq)),
                                           note["pitch"], note["velocity"], source["channel"])
                                          for note in source["notes"])
                        self.assertEqual(actual, expected, source["name"])
                        self.assertEqual(end_tick, round(composition["total_beats"] * ppq))
                        self.assertTrue(all(end > start for start, end, *_ in actual))

    def test_all_separate_parts_preserve_alignment_and_timeline_length(self):
        composition = compose({"bars": 16, "density": 0, "seed": 19})
        whole = self.parse(composition)
        whole_tracks = {track.name: read_notes(track) for track in whole.tracks[1:]}
        for source in composition["tracks"]:
            with self.subTest(part=source["name"]):
                part = self.parse(composition, track_names=[source["name"]])
                self.assertEqual(len(part.tracks), 2)
                self.assertEqual(part.tracks[1].name, source["name"])
                self.assertEqual(read_notes(part.tracks[1]), whole_tracks[source["name"]])
                self.assertEqual(sum(item.time for item in part.tracks[0]),
                                 round(composition["total_beats"] * part.ticks_per_beat))

    def test_requested_tracks_are_exported_once_in_source_order(self):
        composition = compose({})
        midi = self.parse(composition, track_names=["melody", "bass", "bass"])
        self.assertEqual([track.name for track in midi.tracks[1:]], ["bass", "melody"])

    def test_note_off_precedes_retrigger_at_an_exact_boundary(self):
        composition = compose({"root": 0})
        bass = next(track for track in composition["tracks"] if track["name"] == "bass")
        bass["notes"] = [
            {"pitch": 36, "start": 0.0, "duration": 1.0, "velocity": 90},
            {"pitch": 36, "start": 1.0, "duration": 1.0, "velocity": 70},
        ]
        midi = self.parse(composition, track_names=["bass"])
        tick = 0
        boundary = []
        for message in midi.tracks[1]:
            tick += message.time
            if tick == 480 and message.type in ("note_on", "note_off"):
                boundary.append(message.type)
        self.assertEqual(boundary, ["note_off", "note_on"])
        notes, _ = read_notes(midi.tracks[1])
        self.assertEqual(notes, [(0, 480, 36, 90, 1), (480, 960, 36, 70, 1)])


if __name__ == "__main__":
    unittest.main()
