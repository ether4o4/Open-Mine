"""Original, deterministic composition sketches for Open Mine.

This module uses explicit harmony, repeated motifs and bounded variations. It
does not contain downloaded music, training data, sampled audio or third-party
compositions. Its output is editable note material, not a claim of finished
production quality. Sound choice, arrangement, rendering and listening remain
necessary. All times are quarter-note beats in 4/4, independent of MIDI PPQ.

Public API: ``compose(config: dict) -> dict``. No file, network or DAW access.
"""

import math
import random
from itertools import product


DEFAULTS = {
    "style": "dark_trap",
    "root": 0,
    "scale": "minor",
    "bars": 8,
    "bpm": 140,
    "seed": 0,
    "density": 0.55,
    "swing": 0.08,
}

SCALES = {
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "major": (0, 2, 4, 5, 7, 9, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
}

STYLES = ("dark_trap", "warm_lofi", "melodic")

PROGRESSIONS = {
    "minor": {
        "dark_trap": ((0, 5, 2, 6), (0, 3, 5, 4)),
        "warm_lofi": ((0, 3, 5, 4), (0, 5, 3, 4)),
        "melodic": ((0, 5, 3, 6), (0, 2, 5, 6)),
    },
    "major": {
        "dark_trap": ((5, 3, 0, 4), (5, 1, 3, 4)),
        "warm_lofi": ((0, 5, 1, 4), (0, 3, 1, 4)),
        "melodic": ((0, 4, 5, 3), (0, 5, 3, 4)),
    },
    "dorian": {
        "dark_trap": ((0, 3, 6, 2), (0, 6, 3, 0)),
        "warm_lofi": ((0, 3, 1, 4), (0, 6, 3, 4)),
        "melodic": ((0, 6, 3, 0), (0, 2, 3, 6)),
    },
}


def normalize_config(config):
    """Validate parameters before generation; never mutate the caller's data."""
    if not isinstance(config, dict):
        raise ValueError("config must be a dictionary")
    unknown = set(config) - set(DEFAULTS)
    if unknown:
        raise ValueError("Unknown config keys: " + ", ".join(sorted(map(str, unknown))))
    result = dict(DEFAULTS)
    result.update(config)
    if not isinstance(result["style"], str) or result["style"] not in STYLES:
        raise ValueError("style must be dark_trap, warm_lofi or melodic")
    if not isinstance(result["scale"], str) or result["scale"] not in SCALES:
        raise ValueError("scale must be minor, major or dorian")
    for name, low, high in (("root", 0, 11), ("seed", 0, 2147483647)):
        value = result[name]
        if type(value) is not int or not low <= value <= high:
            raise ValueError("%s must be an integer from %s to %s" % (name, low, high))
    if type(result["bars"]) is not int or result["bars"] not in (4, 8, 16, 32):
        raise ValueError("bars must be 4, 8, 16 or 32")
    for name, low, high in (("bpm", 60, 180), ("density", 0, 1), ("swing", 0, 0.3)):
        value = result[name]
        if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
            raise ValueError("%s must be a finite number from %s to %s" % (name, low, high))
    result["density"] = float(result["density"])
    result["swing"] = float(result["swing"])
    return result


def _degree_pitch(root, scale, degree, base=48):
    octave, step = divmod(degree, len(scale))
    return base + root + 12 * octave + scale[step]


def _nearest_pitch(pitch_class, target, low, high):
    pitches = [pitch for pitch in range(low, high + 1) if pitch % 12 == pitch_class % 12]
    return min(pitches, key=lambda pitch: (abs(pitch - target), pitch))


def _voicing(root, scale, degree, previous, seventh):
    degrees = (degree, degree + 2, degree + 4, degree + 6) if seventh else (degree, degree + 2, degree + 4)
    classes = [_degree_pitch(root, scale, item) % 12 for item in degrees]
    choices = [[pitch for pitch in range(48, 85) if pitch % 12 == pc] for pc in classes]
    candidates = set()
    for chord in product(*choices):
        ordered = tuple(sorted(chord))
        gaps = [right - left for left, right in zip(ordered, ordered[1:])]
        if len(set(ordered)) == len(classes) and ordered[-1] - ordered[0] <= 19 and min(gaps) >= 3:
            candidates.add(ordered)
    def cost(chord):
        target = previous if previous is not None else tuple(55 + 4 * index for index in range(len(chord)))
        motion = sum(abs(pitch - old) for pitch, old in zip(chord, target))
        # Keep enough space beneath the melody while rewarding close motion.
        center = sum(chord) / len(chord)
        return motion + abs(center - 61) * 0.2, chord
    return list(min(candidates, key=cost))


def _note(pitch, start, duration, velocity):
    return {
        "pitch": int(pitch),
        "start": round(float(start), 6),
        "duration": round(float(duration), 6),
        "velocity": max(1, min(127, int(round(velocity)))),
    }


def _swing(position, amount):
    # Stretch the first eighth and compress the second. Interpolation preserves
    # the ordering of rolls and subdivisions even at the maximum swing setting.
    beat = math.floor(position)
    fraction = position - beat
    if fraction <= 0.5:
        return beat + fraction * (1 + amount)
    return beat + 0.5 * (1 + amount) + (fraction - 0.5) * (1 - amount)


def _finalize(notes, total_beats, monophonic=False):
    """Clip phrase tails and resolve duplicated/overlapping note lifetimes."""
    unique = {}
    for item in notes:
        start = item["start"]
        end = min(total_beats, start + item["duration"])
        if start < 0 or end - start < 0.001:
            continue
        note = dict(item, duration=round(end - start, 6))
        key = (start, note["pitch"])
        if key not in unique or note["velocity"] > unique[key]["velocity"]:
            unique[key] = note
    result = sorted(unique.values(), key=lambda note: (note["start"], note["pitch"]))
    previous_by_voice = {}
    for note in result:
        voice = 0 if monophonic else note["pitch"]
        previous = previous_by_voice.get(voice)
        if previous is not None and previous["start"] + previous["duration"] > note["start"]:
            previous["duration"] = round(max(0, note["start"] - previous["start"]), 6)
        previous_by_voice[voice] = note
    return [note for note in result if note["duration"] >= 0.001]


def _harmony(config, rng):
    scale = SCALES[config["scale"]]
    progression = rng.choice(PROGRESSIONS[config["scale"]][config["style"]])
    chord_bars = 1 if config["bars"] == 4 else 2
    previous = None
    result = []
    for bar in range(0, config["bars"], chord_bars):
        degree = progression[(bar // chord_bars) % len(progression)]
        pitches = _voicing(config["root"], scale, degree, previous, config["style"] == "warm_lofi")
        result.append({
            "start": float(bar * 4),
            "duration": float(chord_bars * 4),
            "degree": degree,
            "root": _degree_pitch(config["root"], scale, degree) % 12,
            "pitches": pitches,
        })
        previous = pitches
    return result


def _chord_at(harmony, beat):
    return next(chord for chord in reversed(harmony) if chord["start"] <= beat)


def _chords(config, harmony, rng):
    notes = []
    style = config["style"]
    for chord in harmony:
        if style == "dark_trap":
            strikes = [(chord["start"], chord["duration"] - 0.15)]
        else:
            strikes = []
            for offset in range(0, int(chord["duration"]), 4):
                start = chord["start"] + offset
                if style == "warm_lofi":
                    strikes.append((start, 1.6))
                    strikes.append((start + _swing(2.5, config["swing"]), 1.25))
                else:
                    strikes.append((start, 3.7))
        for start, length in strikes:
            for index, pitch in enumerate(chord["pitches"]):
                strum = index * (0.012 if style == "warm_lofi" else 0.006)
                notes.append(_note(pitch, start + strum, length - strum, 65 + rng.randint(-5, 5)))
    return notes


def _drums(config, rng):
    style, density = config["style"], config["density"]
    parts = {name: [] for name in ("kick", "snare", "closed_hat", "open_hat")}
    patterns = {
        "dark_trap": ((0, 1.75, 3.25), (0, 1.5, 2.75)),
        "warm_lofi": ((0, 1.5, 2.75), (0, 2, 2.75)),
        "melodic": ((0, 2, 2.75), (0, 1.75, 2.5)),
    }
    primary = rng.randrange(2)
    for bar in range(config["bars"]):
        base = bar * 4
        fill_bar = (bar + 1) % 4 == 0
        kicks = list(patterns[style][(primary + bar % 2) % 2])
        if density < 0.25:
            kicks = [kicks[0], kicks[-1]]
        if density > 0.7 and fill_bar:
            kicks.append(3.5)
        for position in sorted(set(kicks)):
            start = base + _swing(position, config["swing"])
            velocity = (104 if position == 0 else 91) + rng.randint(-4, 4)
            parts["kick"].append(_note(36, start, 0.14, velocity))

        snares = (2,) if style == "dark_trap" else (1, 3)
        for position in snares:
            parts["snare"].append(_note(38, base + position, 0.13, 95 + rng.randint(-4, 4)))
        if density > 0.7 and fill_bar:
            ghost = 3.75 if style == "dark_trap" else 2.75
            parts["snare"].append(_note(38, base + _swing(ghost, config["swing"]), 0.09, 48 + rng.randint(-4, 4)))

        hat_step = 1.0 if density < 0.25 else 0.5
        hats = [index * hat_step for index in range(int(4 / hat_step))]
        if density > 0.7:
            hats += [1.75, 3.25]
        if density > 0.8 and fill_bar and style == "dark_trap":
            hats += [3.5 + index / 8 for index in range(4)]
        open_position = 3.5 if style != "warm_lofi" else 2.5
        use_open = density >= 0.35 and bar % 2 == 1
        for position in sorted(set(hats)):
            if use_open and position == open_position:
                continue
            start = base + _swing(position, config["swing"])
            accent = 69 if position % 1 == 0 else 52
            if position % 0.5:
                accent -= 8
            parts["closed_hat"].append(_note(42, start, 0.075, accent + rng.randint(-4, 4)))
        if use_open:
            start = base + _swing(open_position, config["swing"])
            # End the open hat at the next closed hit, including added fill hits.
            following = [note["start"] for note in parts["closed_hat"] if note["start"] > start]
            length = min(0.32, min(following) - start) if following else 0.32
            parts["open_hat"].append(_note(46, start, length, 63 + rng.randint(-4, 4)))
    return parts


def _bass(config, harmony, kicks, rng):
    notes = []
    previous = 36 + config["root"]
    total_beats = config["bars"] * 4
    for index, kick in enumerate(kicks):
        start = kick["start"]
        chord = _chord_at(harmony, start)
        pitch = _nearest_pitch(chord["root"], previous, 28, 55)
        next_start = kicks[index + 1]["start"] if index + 1 < len(kicks) else total_beats
        chord_end = chord["start"] + chord["duration"]
        sustain = 1.6 if config["style"] == "dark_trap" else 0.95
        duration = min(sustain, next_start - start - 0.035, chord_end - start - 0.015)
        notes.append(_note(pitch, start, max(0.02, duration), 84 + rng.randint(-5, 5)))
        previous = pitch
    return notes


def _melody(config, harmony, rng):
    # Positions/durations form a stable rhythmic identity. Pitch offsets are
    # diatonic relative to the active chord root, so transposition preserves it.
    motifs = {
        "dark_trap": ((0, 0.65, 0), (0.75, 0.35, 2), (1.5, 0.4, 4), (2.5, 0.6, 2), (3.5, 0.3, 1)),
        "warm_lofi": ((0.25, 0.55, 2), (1, 0.65, 4), (2.25, 0.45, 2), (3, 0.6, 0)),
        "melodic": ((0, 0.45, 0), (0.75, 0.2, 1), (1, 0.6, 2), (2, 0.7, 4), (3, 0.4, 2), (3.5, 0.35, 0)),
    }
    motif = motifs[config["style"]]
    scale = SCALES[config["scale"]]
    notes = []
    previous = 72 + config["root"]
    # The seed selects one contour for the whole sketch, not a fresh random
    # melody every bar. Response bars and phrase endings develop that contour.
    contour = rng.choice((0, 0, 2))
    for bar in range(config["bars"]):
        chord = _chord_at(harmony, bar * 4)
        active = []
        for index, event in enumerate(motif):
            if config["density"] < 0.25 and index not in (0, len(motif) - 2):
                continue
            if config["density"] < 0.65 and index == 1 and len(motif) > 4:
                continue
            active.append(event)
        for index, (position, duration, offset) in enumerate(active):
            is_last = index == len(active) - 1
            if bar % 2 == 1:
                offset = 0 if is_last else (4 - offset if offset in (0, 2, 4) else offset)
            if index == 0 and bar % 4 == 0:
                offset = contour
            if is_last and (bar + 1) % 4 == 0:
                offset = 0
            pc = _degree_pitch(config["root"], scale, chord["degree"] + offset) % 12
            pitch = _nearest_pitch(pc, previous, 60, 88)
            start = bar * 4 + _swing(position, config["swing"])
            duration = min(duration, (bar + 1) * 4 - start - 0.02)
            velocity = 78 if index == 0 else 68
            notes.append(_note(pitch, start, duration, velocity + rng.randint(-4, 4)))
            previous = pitch
    return notes


def compose(config):
    """Return a reproducible, JSON-compatible 4/4 composition sketch.

    ``root`` is a pitch class (0=C, 1=C#, ..., 11=B). Channels are zero-based;
    percussion uses channel 9 and General MIDI notes 36/38/42/46. All seven
    tracks share harmony and seed. This is note generation, not reference-audio
    analysis, sound selection, automatic FL Studio control or an audio mix.
    """
    config = normalize_config(config)
    rng = random.Random(config["seed"])
    total_beats = float(config["bars"] * 4)
    harmony = _harmony(config, rng)
    chords = _chords(config, harmony, rng)
    drums = _drums(config, rng)
    bass = _bass(config, harmony, drums["kick"], rng)
    melody = _melody(config, harmony, rng)
    tracks = []
    for channel, (name, notes) in enumerate((("chords", chords), ("bass", bass), ("melody", melody))):
        tracks.append({"name": name, "kind": "melodic", "channel": channel,
                       "notes": _finalize(notes, total_beats, monophonic=name != "chords")})
    for name in ("kick", "snare", "closed_hat", "open_hat"):
        tracks.append({"name": name, "kind": "drum", "channel": 9,
                       "notes": _finalize(drums[name], total_beats)})
    sections = []
    for bar in range(0, config["bars"], 4):
        sections.append({
            "start_bar": bar,
            "bars": 4,
            "name": "statement" if bar == 0 else ("return" if bar % 8 == 0 else "response"),
            "description": "Two-bar motif with a restrained fourth-bar fill; harmony follows the progression.",
        })
    return {"schema_version": 1, "config": config, "total_beats": total_beats,
            "sections": sections, "harmony": harmony, "tracks": tracks}
