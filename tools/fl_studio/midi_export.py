"""Standard MIDI File export for editable Open Mine compositions (stdlib only)."""

import struct

from quality import audit


def _vlq(value):
    if not isinstance(value, int) or not 0 <= value <= 0x0FFFFFFF:
        raise ValueError("MIDI delta time is outside the supported range")
    result = [value & 0x7F]
    while value >> 7:
        value >>= 7
        result.insert(0, (value & 0x7F) | 0x80)
    return bytes(result)


def _chunk(events, end_tick):
    data = bytearray()
    previous = 0
    for tick, priority, event in sorted(events, key=lambda item: (item[0], item[1], item[2])):
        data.extend(_vlq(tick - previous))
        data.extend(event)
        previous = tick
    data.extend(_vlq(max(0, end_tick - previous)))
    data.extend(b"\xff\x2f\x00")
    return b"MTrk" + struct.pack(">I", len(data)) + data


def to_midi(composition, ppq=480, track_names=None):
    """Return format-1 MIDI, preserving track names, tempo, and note velocities.

    Instrument programs are deliberately absent: the receiving DAW controls its
    instruments. Percussion uses channel 10 with standard GM note numbers.
    """
    report = audit(composition)
    if not report["passed"]:
        raise ValueError("Composition failed validation: " + "; ".join(report["errors"]))
    if isinstance(ppq, bool) or not isinstance(ppq, int) or not 24 <= ppq <= 32767:
        raise ValueError("PPQ must be an integer between 24 and 32767")
    tracks = composition["tracks"]
    if track_names is not None:
        selected = set(track_names)
        known = {track["name"] for track in tracks}
        if not selected or selected - known:
            raise ValueError("Select at least one known track")
        tracks = [track for track in tracks if track["name"] in selected]
    end_tick = round(composition["total_beats"] * ppq)
    tempo = round(60000000 / composition["config"]["bpm"])
    chunks = [_chunk([
        (0, 0, b"\xff\x51\x03" + tempo.to_bytes(3, "big")),
        (0, 1, b"\xff\x58\x04\x04\x02\x18\x08"),
    ], end_tick)]
    for track in tracks:
        name = track["name"].encode("utf-8")
        events = [(0, -1, b"\xff\x03" + _vlq(len(name)) + name)]
        channel = track["channel"]
        for note in track["notes"]:
            start = round(note["start"] * ppq)
            end = max(start + 1, round((note["start"] + note["duration"]) * ppq))
            if end > end_tick:
                raise ValueError("Note cannot fit inside the MIDI timeline at this PPQ")
            events.append((start, 1, bytes([0x90 | channel, note["pitch"], note["velocity"]])))
            # Release a previous note before starting the same pitch at this tick.
            events.append((end, 0, bytes([0x80 | channel, note["pitch"], 0])))
        chunks.append(_chunk(events, end_tick))
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(chunks), ppq) + b"".join(chunks)
