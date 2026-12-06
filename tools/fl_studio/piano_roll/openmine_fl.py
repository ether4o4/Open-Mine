"""FL Studio Piano Roll adapter for Open Mine's deterministic composition plan.

The release workflow embeds this helper and the engine into each .pyscript.
Source wrappers are development inputs, not the installable release scripts.
The API is documented at Image-Line's Piano Roll scripting reference; adapters
were checked against FL Studio 2026's installed reference and factory scripts.
No project tempo, instrument, mixer, existing note, or marker is changed here.
"""

import math as _fl_math
import flpianoroll as _fl

from openmine_composer import compose


_FL_STYLES = ("dark_trap", "warm_lofi", "melodic")
_FL_SCALES = ("minor", "major", "dorian")
_FL_BARS = (4, 8, 16, 32)
_FL_DRUMS = ("kick", "snare", "closed_hat", "open_hat")
_FL_PARTS = ("chords", "bass", "melody", "drums")


def _fl_dialog_call(form, method, *args):
    """Support documented camelCase and the aliases used by factory scripts."""
    function = getattr(form, method, None)
    if function is None:
        function = getattr(form, method[0].upper() + method[1:])
    return function(*args)


def create_part_dialog(part):
    if part not in _FL_PARTS:
        raise ValueError("Unsupported Open Mine part: " + str(part))
    description = (
        "Creates an editable " + part + " part in the current Piano Roll. "
        "Use identical Style, Root, Scale, Bars, BPM, Seed, Density, and Swing "
        "for every part of one beat. Set FL Studio's project tempo to BPM "
        "yourself; this script does not change tempo or choose sounds. "
        "Append starts at the next free bar. Start bar inserts only into an "
        "empty region. Existing notes and markers are kept. Use FL's preview "
        "and Cancel controls to audition before accepting. 4/4 only."
    )
    if part == "drums":
        description += (
            " Choose one lane per sampler channel. Sampler note 60 is FL C5; "
            "enable GM pitch only when your drum instrument uses GM mapping."
        )
    form = _fl.ScriptDialog("Open Mine " + part.capitalize(), description)
    _fl_dialog_call(form, "addInputCombo", "Style", ["Dark trap", "Warm lo-fi", "Melodic"], 0)
    _fl_dialog_call(form, "addInputCombo", "Root", ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"], 0)
    _fl_dialog_call(form, "addInputCombo", "Scale", ["Natural minor", "Major", "Dorian"], 0)
    _fl_dialog_call(form, "addInputCombo", "Bars", [str(value) for value in _FL_BARS], 1)
    _fl_dialog_call(form, "addInputKnobInt", "BPM", 140, 60, 180)
    _fl_dialog_call(form, "addInputText", "Seed", "17")
    _fl_dialog_call(form, "addInputKnob", "Density", 0.55, 0.0, 1.0)
    _fl_dialog_call(form, "addInputKnob", "Swing", 0.12, 0.0, 0.3)
    _fl_dialog_call(form, "addInputCombo", "Placement", ["Append at next free bar", "Start bar (empty region only)"], 0)
    _fl_dialog_call(form, "addInputKnobInt", "Start bar", 1, 1, 1024)
    if part == "drums":
        _fl_dialog_call(form, "addInputCombo", "Drum lane", ["Kick", "Snare", "Closed hi-hat", "Open hi-hat"], 0)
        _fl_dialog_call(form, "addInputKnobInt", "Sampler note", 60, 0, 127)
        _fl_dialog_call(form, "addInputCheckbox", "Use GM pitch", False)
    return form


def _fl_integer(value, name, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + " must be an integer")
    if not _fl_math.isfinite(value) or value != int(value) or not minimum <= value <= maximum:
        raise ValueError(name + " is out of range")
    return int(value)


def _fl_number(value, name, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + " must be a number")
    if not _fl_math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(name + " is out of range")
    return float(value)


def _fl_input(form, name):
    return _fl_dialog_call(form, "getInputValue", name)


def _fl_config(form):
    seed_text = str(_fl_input(form, "Seed")).strip()
    if not seed_text or not seed_text.isascii() or not seed_text.isdecimal() or len(seed_text) > 10:
        raise ValueError("Seed must be a whole number from 0 to 2147483647")
    seed = _fl_integer(int(seed_text), "Seed", 0, 2147483647)
    return {
        "style": _FL_STYLES[_fl_integer(_fl_input(form, "Style"), "Style", 0, len(_FL_STYLES) - 1)],
        "root": _fl_integer(_fl_input(form, "Root"), "Root", 0, 11),
        "scale": _FL_SCALES[_fl_integer(_fl_input(form, "Scale"), "Scale", 0, len(_FL_SCALES) - 1)],
        "bars": _FL_BARS[_fl_integer(_fl_input(form, "Bars"), "Bars", 0, len(_FL_BARS) - 1)],
        "bpm": _fl_integer(_fl_input(form, "BPM"), "BPM", 60, 180),
        "seed": seed,
        "density": _fl_number(_fl_input(form, "Density"), "Density", 0, 1),
        "swing": _fl_number(_fl_input(form, "Swing"), "Swing", 0, 0.3),
    }


def _fl_existing_intervals(score):
    intervals = []
    for index in range(score.noteCount):
        note = score.getNote(index)
        start = _fl_integer(note.time, "Existing note start", 0, 2147483647)
        length = _fl_integer(note.length, "Existing note length", 0, 2147483647)
        intervals.append((start, start + max(1, length)))
    return intervals


def _fl_prepare_notes(plan, part, ppq, offset, sampler_note=None):
    """Validate the entire part before any score mutation, then convert ticks."""
    if plan.get("schema_version") != 1:
        raise ValueError("Unsupported composition plan schema")
    total_beats = _fl_number(plan["total_beats"], "Plan length", 1, 128)
    tracks = [track for track in plan["tracks"] if track.get("name") == part]
    if len(tracks) != 1:
        raise ValueError("Composition plan must contain exactly one " + part + " track")
    source_notes = tracks[0]["notes"]
    if not isinstance(source_notes, list) or len(source_notes) > 16384:
        raise ValueError("Composition part has an invalid note list")
    prepared = []
    phrase_end = offset + round(total_beats * ppq)
    last_end_by_pitch = {}
    validated = []
    for source in source_notes:
        pitch = _fl_integer(source["pitch"], "Pitch", 0, 127)
        velocity = _fl_integer(source["velocity"], "Velocity", 1, 127)
        start = _fl_number(source["start"], "Note start", 0, total_beats)
        duration = _fl_number(source["duration"], "Note duration", 0, total_beats)
        if duration <= 0 or start >= total_beats or start + duration > total_beats + 1e-8:
            raise ValueError("Note is outside the phrase or has zero length")
        validated.append((start, pitch if sampler_note is None else sampler_note, duration, velocity))
    for start, pitch, duration, velocity in sorted(validated):
        tick = offset + round(start * ppq)
        end = min(phrase_end, offset + round((start + duration) * ppq))
        if tick >= phrase_end:
            raise ValueError("Note starts beyond the phrase at this project PPQ")
        end = max(tick + 1, end)
        if last_end_by_pitch.get(pitch, -1) > tick:
            raise ValueError("Notes overlap at this project PPQ; increase project PPQ")
        last_end_by_pitch[pitch] = end
        note = _fl.Note()
        note.number = pitch
        note.time = tick
        note.length = end - tick
        note.velocity = velocity / 127.0
        note.color = 0
        note.selected = True
        prepared.append(note)
    return prepared


def apply_part(form, part):
    """Generate one coordinated part; never clear notes or alter existing ones.

    FL Studio calls this from its preview transaction. Use matching settings and
    a common Start bar across channels when their existing lengths differ.
    Validation errors occur before insertion. On a native insertion failure,
    use FL Studio's Cancel/Undo to revert the preview; deleting by guessed note
    indexes would risk touching existing music if the host reorders notes.
    """
    if part not in _FL_PARTS:
        raise ValueError("Unsupported Open Mine part: " + str(part))
    score = _fl.score
    if score.tsnum != 4 or score.tsden != 4:
        raise ValueError("Open Mine's first composition scripts require a 4/4 project")
    ppq = _fl_integer(score.PPQ, "Project PPQ", 24, 9600)
    config = _fl_config(form)
    plan = compose(config)
    phrase_ticks = config["bars"] * 4 * ppq
    intervals = _fl_existing_intervals(score)
    placement = _fl_integer(_fl_input(form, "Placement"), "Placement", 0, 1)
    bar_ticks = 4 * ppq
    if placement == 0:
        last_end = max((end for _, end in intervals), default=0)
        offset = ((last_end + bar_ticks - 1) // bar_ticks) * bar_ticks
    else:
        offset = (_fl_integer(_fl_input(form, "Start bar"), "Start bar", 1, 1024) - 1) * bar_ticks
        if any(start < offset + phrase_ticks and end > offset for start, end in intervals):
            raise ValueError("Start bar overlaps existing music; choose an empty region or Append")
    selected_part = part
    sampler_note = None
    if part == "drums":
        selected_part = _FL_DRUMS[_fl_integer(_fl_input(form, "Drum lane"), "Drum lane", 0, len(_FL_DRUMS) - 1)]
        use_gm = _fl_input(form, "Use GM pitch")
        if use_gm not in (True, False, 0, 1):
            raise ValueError("Use GM pitch must be a checkbox value")
        if not use_gm:
            sampler_note = _fl_integer(_fl_input(form, "Sampler note"), "Sampler note", 0, 127)
    prepared = _fl_prepare_notes(plan, selected_part, ppq, offset, sampler_note)
    try:
        for note in prepared:
            score.addNote(note)
    except Exception as error:
        raise RuntimeError("FL Studio could not insert the whole part. Cancel this preview or Undo before retrying.") from error
    return len(prepared)
