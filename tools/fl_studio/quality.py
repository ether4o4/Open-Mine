"""Inspect composition data before it reaches a DAW.

Passing this audit means the notes satisfy an explicit structural/musical
contract. It does not measure taste, originality, sound design, clipping, mix
balance, or how a rendered beat sounds. Those require listening and audio tests.
No numerical "quality score" is produced.
"""

import math


SCALES = {
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "major": (0, 2, 4, 5, 7, 9, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
}
TRACKS = ("chords", "bass", "melody", "kick", "snare", "closed_hat", "open_hat")
MELODIC = frozenset(("chords", "bass", "melody"))
PITCH_RANGES = {"chords": (48, 84), "bass": (28, 55), "melody": (60, 88)}
EPSILON = 1e-8


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def audit(composition):
    """Return {passed, errors, warnings, metrics} without modifying input.

    Invalid external composition data is reported as errors, rather than being
    repaired silently. Warnings flag musical decisions worth auditioning.
    """
    errors = []
    warnings = []
    metrics = {"note_count": 0, "tracks": {}}

    def finish():
        return {
            "passed": not errors,
            "errors": errors,
            "warnings": warnings,
            "metrics": metrics,
        }

    if not isinstance(composition, dict):
        errors.append("Composition must be an object.")
        return finish()
    if type(composition.get("schema_version")) is not int or composition["schema_version"] != 1:
        errors.append("schema_version must be 1.")
    config = composition.get("config")
    if not isinstance(config, dict):
        errors.append("config must be an object.")
        config = {}

    root = config.get("root")
    scale = config.get("scale")
    bars = config.get("bars")
    if not _integer(root, 0, 11):
        errors.append("config.root must be an integer pitch class from 0 to 11.")
    if not isinstance(scale, str) or scale not in SCALES:
        errors.append("config.scale must name minor, major, or dorian.")
    if type(bars) is not int or bars not in (4, 8, 16, 32):
        errors.append("config.bars must be 4, 8, 16, or 32.")
    if config.get("style") not in ("dark_trap", "warm_lofi", "melodic"):
        errors.append("config.style is unsupported.")
    if not _number(config.get("bpm")) or not 60 <= config["bpm"] <= 180:
        errors.append("config.bpm must be finite and between 60 and 180.")
    if not _integer(config.get("seed"), 0, 2147483647):
        errors.append("config.seed must be an integer from 0 to 2147483647.")
    for field, maximum in (("density", 1), ("swing", 0.3)):
        value = config.get(field)
        if not _number(value) or not 0 <= value <= maximum:
            errors.append("config.%s must be finite and between 0 and %s." % (field, maximum))

    total = composition.get("total_beats")
    valid_total = _number(total) and total in (16, 32, 64, 128)
    if not valid_total:
        errors.append("total_beats must be 16, 32, 64, or 128 for a supported 4/4 composition.")
    elif type(bars) is int and total != bars * 4:
        errors.append("total_beats does not match the declared 4/4 bar count.")
    if not isinstance(composition.get("sections"), list):
        errors.append("sections must be a list.")
    tracks = composition.get("tracks")
    if not isinstance(tracks, list):
        errors.append("tracks must be a list.")
        return finish()

    scale_classes = None
    if _integer(root, 0, 11) and isinstance(scale, str) and scale in SCALES:
        scale_classes = {(root + step) % 12 for step in SCALES[scale]}
    seen = set()
    melodic_channels = set()
    for track_index, track in enumerate(tracks):
        label = "Track %s" % track_index
        if not isinstance(track, dict):
            errors.append(label + " must be an object.")
            continue
        name = track.get("name")
        if not isinstance(name, str) or name not in TRACKS:
            errors.append(label + " has an unsupported name.")
            continue
        label = name
        if name in seen:
            errors.append(name + " appears more than once.")
        seen.add(name)
        expected_kind = "melodic" if name in MELODIC else "drum"
        if track.get("kind") != expected_kind:
            errors.append(name + " has an incorrect kind.")
        channel = track.get("channel")
        if not _integer(channel, 0, 15):
            errors.append(name + " has an invalid MIDI channel.")
        elif expected_kind == "drum" and channel != 9:
            errors.append(name + " must use MIDI channel 10 (zero-based 9).")
        elif expected_kind == "melodic":
            if channel == 9:
                errors.append(name + " must not use the drum channel.")
            if channel in melodic_channels:
                errors.append(name + " shares a MIDI channel with another pitched part.")
            melodic_channels.add(channel)
        notes = track.get("notes")
        if not isinstance(notes, list):
            errors.append(name + ".notes must be a list.")
            continue
        if not notes and name != "open_hat":
            errors.append(name + " is empty.")
        good = []
        for note_index, note in enumerate(notes):
            location = "%s note %s" % (name, note_index)
            if not isinstance(note, dict):
                errors.append(location + " must be an object.")
                continue
            pitch = note.get("pitch")
            start = note.get("start")
            duration = note.get("duration")
            velocity = note.get("velocity")
            valid = True
            if not _integer(pitch, 0, 127):
                errors.append(location + " has an invalid MIDI pitch.")
                valid = False
            if not _number(start) or start < 0:
                errors.append(location + " has an invalid start time.")
                valid = False
            if not _number(duration) or duration <= 0:
                errors.append(location + " has an invalid duration.")
                valid = False
            if not _integer(velocity, 1, 127):
                errors.append(location + " has an invalid velocity.")
                valid = False
            if not valid:
                continue
            end = start + duration
            # Individually finite JSON numbers can overflow when added. The
            # integer sum may also exceed float range, making math.isfinite
            # itself raise OverflowError. Keep these events out of metrics.
            if not _number(end):
                errors.append(location + " has an invalid computed end time.")
                continue
            if valid_total and end > total + EPSILON:
                errors.append(location + " extends beyond the declared composition.")
            if name in MELODIC and scale_classes is not None and pitch % 12 not in scale_classes:
                errors.append(location + " is outside the selected scale.")
            if name in PITCH_RANGES:
                low, high = PITCH_RANGES[name]
                if not low <= pitch <= high:
                    errors.append(location + " is outside the configured part's register.")
            good.append((start, end, pitch, velocity))

        good.sort()
        last_end_by_pitch = {}
        previous_end = -1.0
        active_bars = set()
        for start, end, pitch, _velocity in good:
            if last_end_by_pitch.get(pitch, -1.0) > start + EPSILON:
                errors.append("%s has overlapping notes at pitch %s." % (name, pitch))
            last_end_by_pitch[pitch] = max(end, last_end_by_pitch.get(pitch, -1.0))
            if name in ("bass", "melody") and previous_end > start + EPSILON:
                errors.append(name + " is not monophonic.")
            previous_end = max(previous_end, end)
            # Clamp to the declared composition before collecting occupied bars.
            if valid_total and 0 <= start < total:
                first_bar = int(start // 4)
                last_bar = int(max(start, min(end, total) - EPSILON) // 4)
                active_bars.update(range(first_bar, last_bar + 1))

        count = len(good)
        metrics["note_count"] += count
        track_metrics = {
            "note_count": count,
            "active_bars": sorted(active_bars),
            "pitch_min": min((note[2] for note in good), default=None),
            "pitch_max": max((note[2] for note in good), default=None),
            "velocity_min": min((note[3] for note in good), default=None),
            "velocity_max": max((note[3] for note in good), default=None),
        }
        if valid_total:
            track_metrics["notes_per_beat"] = round(count / total, 4)
            if count / total > (12 if name == "chords" else 8):
                warnings.append(name + " has high note density; audition for overcrowding.")
            if name in MELODIC and type(bars) is int and bars in (4, 8, 16, 32):
                for first in range(0, bars, 4):
                    if not active_bars.intersection(range(first, first + 4)):
                        warnings.append("%s is silent throughout bars %s-%s; confirm the intended arrangement." %
                                        (name, first + 1, min(first + 4, bars)))
        metrics["tracks"][name] = track_metrics
    for missing in sorted(set(TRACKS) - seen):
        errors.append("Missing track: " + missing + ".")
    metrics["total_beats"] = total if valid_total else None
    metrics["scope"] = "MIDI structure and musical constraints; rendered audio and taste are not evaluated."
    return finish()
