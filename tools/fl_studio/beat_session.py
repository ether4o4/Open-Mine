"""Base-first beat revisions with preserved parts; no chat model is connected.

Sessions are plain project data. Approval hashes detect accidental edits to
locked parts; they are consistency checks, not signatures or tamper protection.
"""

import copy
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path

from midi_export import to_midi
from openmine_composer import compose, normalize_config
from quality import TRACKS, audit


BASE_PARTS = ("kick", "snare", "closed_hat", "bass")
MAX_HISTORY = 256
MAX_NOTES_PER_PART = 16384
MAX_SESSION_BYTES = 8 * 1024 * 1024
_SESSION_KEYS = {"schema_version", "composition", "active_parts", "locked_parts",
                 "locked_hashes", "reference_context", "history"}
_NOTE_KEYS = {"pitch", "start", "duration", "velocity"}


def _text(value, label, maximum=1000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(label + " must be a nonempty bounded string")
    if any(ord(character) < 32 and character not in "\n\t" for character in value):
        raise ValueError(label + " contains unsupported control characters")
    return value


def _parts(names, label, allow_empty=False):
    if not isinstance(names, (list, tuple)) or (not names and not allow_empty) or len(names) > len(TRACKS):
        raise ValueError(label + " must be a bounded list of part names")
    if any(not isinstance(name, str) or name not in TRACKS for name in names):
        raise ValueError(label + " contains an unsupported part")
    if len(set(names)) != len(names):
        raise ValueError(label + " contains duplicate parts")
    return list(names)


def _sha(value, label):
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(label + " must be a lowercase SHA-256 hex string")


def _reference(context):
    if context is None:
        return
    if not isinstance(context, dict) or set(context) != {"source_sha256", "profile_sha256", "profile_file"}:
        raise ValueError("reference_context must contain source_sha256, profile_sha256 and profile_file")
    _sha(context["source_sha256"], "Reference source hash")
    _sha(context["profile_sha256"], "Reference profile hash")
    _text(context["profile_file"], "Reference profile file", 2048)


def _track_hash(track):
    encoded = json.dumps(track, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _tracks(composition):
    return {track["name"]: track for track in composition["tracks"]}


def validate_session(session):
    """Raise ValueError for malformed/inconsistent session data, without edits."""
    if not isinstance(session, dict) or set(session) != _SESSION_KEYS:
        raise ValueError("Session has missing or unsupported fields")
    if type(session["schema_version"]) is not int or session["schema_version"] != 1:
        raise ValueError("Session schema_version must be 1")
    _reference(session["reference_context"])
    active = _parts(session["active_parts"], "active_parts")
    locked = _parts(session["locked_parts"], "locked_parts", allow_empty=True)
    if not set(locked) <= set(active):
        raise ValueError("Locked parts must be active")
    composition = session["composition"]
    if not isinstance(composition, dict):
        raise ValueError("Session composition must be an object")
    normalize_config(composition.get("config"))
    tracks = composition.get("tracks")
    if not isinstance(tracks, list) or len(tracks) != len(TRACKS):
        raise ValueError("Session composition must contain seven tracks")
    for track in tracks:
        if not isinstance(track, dict) or set(track) != {"name", "kind", "channel", "notes"}:
            raise ValueError("Composition track has missing or unsupported fields")
        notes = track["notes"]
        if not isinstance(notes, list) or len(notes) > MAX_NOTES_PER_PART:
            raise ValueError("Part notes exceed the supported list size")
        if any(not isinstance(note, dict) or set(note) != _NOTE_KEYS for note in notes):
            raise ValueError("Notes must contain only pitch, start, duration and velocity")
    try:
        encoded = (json.dumps(session, allow_nan=False, indent=2) + "\n").encode("utf-8")
    except (TypeError, ValueError, OverflowError, RecursionError) as error:
        raise ValueError("Session must contain finite JSON data") from error
    if len(encoded) > MAX_SESSION_BYTES:
        raise ValueError("Session exceeds 8 MiB")
    report = audit(composition)
    if not report["passed"]:
        raise ValueError("Composition failed validation: " + "; ".join(report["errors"]))
    hashes = session["locked_hashes"]
    if not isinstance(hashes, dict) or set(hashes) != set(locked):
        raise ValueError("Locked hashes must match locked_parts")
    named_tracks = _tracks(composition)
    for name in locked:
        _sha(hashes[name], "Locked part hash")
        if hashes[name] != _track_hash(named_tracks[name]):
            raise ValueError("Approved part has changed: " + name)
    history = session["history"]
    if not isinstance(history, list) or not 1 <= len(history) <= MAX_HISTORY:
        raise ValueError("Session history must contain 1 to 256 entries")
    replay_active, replay_locked = [], []
    for step, entry in enumerate(history):
        if not isinstance(entry, dict) or set(entry) != {"step", "action", "parts", "reason"}:
            raise ValueError("History entry has missing or unsupported fields")
        if type(entry["step"]) is not int or entry["step"] != step:
            raise ValueError("History step numbers must be consecutive")
        names = _parts(entry["parts"], "History parts")
        _text(entry["reason"], "History reason")
        action = entry["action"]
        if step == 0:
            if action != "create" or names != list(BASE_PARTS):
                raise ValueError("History must begin with creation of the base parts")
            replay_active = list(names)
        elif action == "activate":
            if set(names).intersection(replay_active):
                raise ValueError("History activates an already active part")
            replay_active.extend(names)
        elif action == "approve":
            if not set(names) <= set(replay_active) or set(names).intersection(replay_locked):
                raise ValueError("History approval is inconsistent with active/locked parts")
            replay_locked.extend(names)
        elif action == "revise":
            if len(names) != 1 or names[0] in replay_locked:
                raise ValueError("History revision changes an approved part or multiple parts")
        else:
            raise ValueError("Unsupported history action")
    if active != replay_active or locked != replay_locked:
        raise ValueError("Session part state differs from its history")


def _append_history(session, action, parts, reason):
    _text(reason, "Revision reason")
    if len(session["history"]) >= MAX_HISTORY:
        raise ValueError("Session has reached its 256-entry history limit")
    session["history"].append({"step": len(session["history"]), "action": action,
                               "parts": list(parts), "reason": reason})


def create_session(config, reference_context=None):
    """Compose all coordinated material, activating only the four base parts."""
    _reference(reference_context)
    session = {"schema_version": 1, "composition": compose(config),
               "active_parts": list(BASE_PARTS), "locked_parts": [], "locked_hashes": {},
               "reference_context": copy.deepcopy(reference_context), "history": []}
    _append_history(session, "create", BASE_PARTS, "Created a base beat; optional layers remain inactive.")
    validate_session(session)
    return session


def activate_parts(session, names, reason):
    """Expose already coordinated layers without regenerating any notes."""
    validate_session(session)
    names = _parts(names, "Parts to activate")
    if set(names).intersection(session["active_parts"]):
        raise ValueError("Requested part is already active")
    result = copy.deepcopy(session)
    result["active_parts"].extend(names)
    _append_history(result, "activate", names, reason)
    validate_session(result)
    return result


def approve_parts(session, names):
    """Lock active parts against later changes through this API."""
    validate_session(session)
    names = _parts(names, "Parts to approve")
    if not set(names) <= set(session["active_parts"]):
        raise ValueError("Only active parts can be approved")
    if set(names).intersection(session["locked_parts"]):
        raise ValueError("Requested part is already approved")
    result = copy.deepcopy(session)
    result["locked_parts"].extend(names)
    tracks = _tracks(result["composition"])
    result["locked_hashes"].update({name: _track_hash(tracks[name]) for name in names})
    _append_history(result, "approve", names, "Approved these parts; preserve them in later revisions.")
    validate_session(result)
    return result


def revise_part(session, name, notes, reason):
    """Replace one unlocked note list; preserve all other tracks and metadata."""
    validate_session(session)
    _parts([name], "Part to revise")
    if name in session["locked_parts"]:
        raise ValueError("Cannot revise an approved part: " + name)
    if not isinstance(notes, list) or len(notes) > MAX_NOTES_PER_PART:
        raise ValueError("Replacement notes must be a bounded list")
    result = copy.deepcopy(session)
    _tracks(result["composition"])[name]["notes"] = copy.deepcopy(notes)
    _append_history(result, "revise", [name], reason)
    validate_session(result)
    # Reject tick collisions now, before this revision can be exported.
    to_midi(result["composition"])
    return result


def export_session(session, output_path):
    """Write a new revision and active-part MIDI; never replace old revisions."""
    validate_session(session)
    output = Path(output_path).resolve()
    if output.exists():
        raise ValueError("Output already exists; choose a new revision directory")
    composition = session["composition"]
    active = session["active_parts"]
    midi = to_midi(composition, track_names=active)
    part_midis = {name: to_midi(composition, track_names=[name]) for name in active}
    report = audit(composition)
    report["active_parts"] = list(active)
    report["locked_parts"] = list(session["locked_parts"])
    report["scope"] = "Composition structure and active MIDI export; no rendered audio or live chat is evaluated."
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".openmine-session-", dir=output.parent))
    try:
        (staging / "session.json").write_text(json.dumps(session, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        (staging / "audit.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        (staging / "active.mid").write_bytes(midi)
        (staging / "parts").mkdir()
        for name, data in part_midis.items():
            (staging / "parts" / (name + ".mid")).write_bytes(data)
        if output.exists():
            raise ValueError("Output was created during export; choose another directory")
        staging.rename(output)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return {"output": str(output), "active_parts": list(active),
            "locked_parts": list(session["locked_parts"]), "revision": len(session["history"]) - 1}
