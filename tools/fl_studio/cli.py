"""Generate an inspectable composition, validation report, and editable MIDI."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from midi_export import to_midi
from openmine_composer import compose
from quality import audit


def generate(brief_path, output_path):
    brief = Path(brief_path)
    output = Path(output_path).resolve()
    if output.exists():
        raise ValueError("Output already exists; choose a new revision directory")
    if brief.stat().st_size > 65536:
        raise ValueError("Composition brief exceeds 64 KiB")
    config = json.loads(brief.read_text(encoding="utf-8-sig"))
    composition = compose(config)
    report = audit(composition)
    if not report["passed"]:
        raise ValueError("Composition failed validation: " + "; ".join(report["errors"]))
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".openmine-composition-", dir=output.parent))
    try:
        (staging / "composition.json").write_text(json.dumps(composition, indent=2) + "\n", encoding="utf-8")
        (staging / "validation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        (staging / "composition.mid").write_bytes(to_midi(composition))
        parts = staging / "parts"
        parts.mkdir()
        for track in composition["tracks"]:
            (parts / (track["name"] + ".mid")).write_bytes(to_midi(composition, track_names=[track["name"]]))
        (staging / "READ_ME.txt").write_text(
            "Open Mine composition draft\n\n"
            "Import composition.mid into FL Studio or BandLab, or use individual parts.\n"
            "Choose instruments and drum samples in your DAW. This is editable MIDI, not rendered audio.\n"
            "Validation checks musical structure and event correctness, not taste or mix quality.\n"
            "The brief is the config in composition.json; keep it with your listening feedback.\n"
            "No reference-audio analysis, sound selection, mixing, or Android connection is included yet.\n",
            encoding="utf-8",
        )
        # Refuse an output created by another process during generation.
        if output.exists():
            raise ValueError("Output was created during generation; choose another directory")
        staging.rename(output)
        return {"output": str(output), "passed": report["passed"], "tracks": len(composition["tracks"]),
                "notes": sum(len(t["notes"]) for t in composition["tracks"]), "warnings": report["warnings"]}
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", required=True, help="JSON composition settings")
    parser.add_argument("--output", required=True, help="New directory for this revision")
    args = parser.parse_args()
    try:
        print(json.dumps(generate(args.brief, args.output), indent=2))
    except (ValueError, TypeError, OSError) as error:
        parser.exit(2, "Cannot generate composition: " + str(error) + "\n")


if __name__ == "__main__":
    main()
