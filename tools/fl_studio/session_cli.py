"""Create a base beat, activate layers, and preserve approved parts in revisions.

This command-line backing stores decisions as data. It does not interpret
conversation, call an LLM, execute profile text, or control a running DAW.
"""

import argparse
import hashlib
import json
from pathlib import Path

from beat_session import (MAX_SESSION_BYTES, activate_parts, approve_parts,
                          create_session, export_session, revise_part, validate_session)
from quality import TRACKS


MAX_PROFILE_BYTES = 32 * 1024 * 1024


def read_json(path, limit=MAX_SESSION_BYTES):
    file = Path(path)
    with file.open("rb") as stream:
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError("Input exceeds the supported byte limit")
    def invalid_constant(value):
        raise ValueError("Nonfinite JSON value is unsupported: " + value)
    return json.loads(content.decode("utf-8-sig"), parse_constant=invalid_constant), content


def reference_context(path):
    profile, content = read_json(path, MAX_PROFILE_BYTES)
    if not isinstance(profile, dict):
        raise ValueError("Reference profile must be an object")
    if type(profile.get("schema_version")) is not int or profile["schema_version"] != 1:
        raise ValueError("Reference profile schema_version must be 1")
    if profile.get("profile_type") != "spotify_playlist_metadata":
        raise ValueError("Reference profile must be Spotify playlist metadata from the importer")
    return {"source_sha256": profile.get("source_sha256"),
            "profile_sha256": hashlib.sha256(content).hexdigest(),
            "profile_file": str(Path(path).resolve())}


def execute(args):
    if args.command == "new":
        config, _ = read_json(args.brief, 65536)
        provenance = reference_context(args.reference_profile) if args.reference_profile else None
        session = create_session(config, provenance)
    else:
        session, _ = read_json(args.session)
        validate_session(session)
        if args.command == "add":
            names = [name.strip() for value in args.parts for name in value.split(",")]
            session = activate_parts(session, names, args.reason)
        elif args.command == "approve":
            names = [name.strip() for value in args.parts for name in value.split(",")]
            session = approve_parts(session, names)
        elif args.command == "revise":
            notes, _ = read_json(args.notes, 4 * 1024 * 1024)
            session = revise_part(session, args.part, notes, args.reason)
        else:
            raise ValueError("Unsupported command")
    return export_session(session, args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    new = subcommands.add_parser("new", help="Create kick, snare, closed hi-hat and bass")
    new.add_argument("--brief", required=True, help="JSON composition settings")
    new.add_argument("--reference-profile", help="Private importer profile; records hashes only")
    new.add_argument("--output", required=True, help="New revision directory")
    for command in ("add", "approve", "revise"):
        sub = subcommands.add_parser(command)
        sub.add_argument("--session", required=True, help="Prior revision's session.json")
        sub.add_argument("--output", required=True, help="New revision directory")
        if command == "revise":
            sub.add_argument("--part", required=True, choices=TRACKS)
            sub.add_argument("--notes", required=True, help="JSON array of replacement note objects")
        else:
            sub.add_argument("--parts", required=True, nargs="+",
                             help="Names separated by commas or spaces: " + ", ".join(TRACKS))
        if command != "approve":
            sub.add_argument("--reason", required=True, help="Project decision to retain as plain text")
    args = parser.parse_args()
    try:
        print(json.dumps(execute(args), indent=2))
    except (ValueError, TypeError, OSError, OverflowError, RecursionError) as error:
        parser.exit(2, "Cannot revise beat session: " + str(error) + "\n")


if __name__ == "__main__":
    main()
