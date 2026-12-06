"""Verify a CI-built release archive without extracting it.

This executes each actual standalone .pyscript against a small host-contract
stub. It verifies packaging and insertion behavior, not FL Studio audio output.
Run: python tools/fl_studio/tests/check_bundle.py path/to/bundle.zip
"""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import types
from unittest.mock import patch
import zipfile


_ROOT = "Open-Mine-FL-Studio/"
_SCRIPT_PREFIX = "Piano roll scripts/Open Mine/"
_SCRIPT_NAMES = tuple("Open Mine " + part + ".pyscript" for part in ("Chords", "Bass", "Melody", "Drums"))
_REQUIRED_FILES = {
    "README.md", "AGENT_GUIDE.md", "composer/openmine_composer.py",
    "composer/quality.py", "composer/midi_export.py", "composer/cli.py",
    "composer/beat_session.py", "composer/session_cli.py", "composer/reference_import.py",
    "composer/examples/dark_trap.json", "composer/examples/warm_lofi.json",
} | {_SCRIPT_PREFIX + name for name in _SCRIPT_NAMES}
_OPTIONAL_FILES = set()
_MAX_ENTRY_BYTES = 8 * 1024 * 1024
_MAX_TOTAL_BYTES = 64 * 1024 * 1024


def _require(condition, message):
    if not condition:
        raise ValueError(message)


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

    def __init__(self, original):
        self.notes = [original]

    @property
    def noteCount(self):
        return len(self.notes)

    def getNote(self, index):
        return self.notes[index]

    def addNote(self, note):
        self.notes.append(note)


class _Form:
    def __init__(self, title, description):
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


def _check_no_external_composer_imports(source, name):
    tree = ast.parse(source, filename=name)
    forbidden = {"openmine_composer", "openmine_fl"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imports = [(node.module or "").split(".")[0]]
        else:
            continue
        _require(not forbidden.intersection(imports), name + " still imports an unbundled composer/helper")


def check_script_sources(sources):
    """Execute standalone source strings; useful for in-memory source checks."""
    _require(set(sources) == set(_SCRIPT_NAMES), "Expected exactly four standalone Piano Roll scripts")
    observed_configs = {}
    observed_plans = {}
    executions = 0
    for name in _SCRIPT_NAMES:
        source = sources[name]
        _check_no_external_composer_imports(source, name)
        fl = types.ModuleType("flpianoroll")
        fl.Note = _Note
        fl.ScriptDialog = _Form
        fl.score = _Score(_Note())
        namespace = {"__name__": "_openmine_packaged_script", "__file__": name}
        with patch.dict(sys.modules, {"flpianoroll": fl}):
            exec(compile(source, name, "exec"), namespace)
        _require(callable(namespace.get("createDialog")) and callable(namespace.get("apply")), name + " has no FL preview hooks")
        real_compose = namespace.get("compose")
        _require(callable(real_compose), name + " has no embedded composition engine")
        calls = []

        def record_compose(config, function=real_compose, captured=calls):
            plan = function(config)
            captured.append((dict(config), hashlib.sha256(json.dumps(plan, sort_keys=True).encode("utf-8")).hexdigest()))
            return plan

        namespace["compose"] = record_compose
        for style in range(3):
            form = namespace["createDialog"]()
            _require(form.values.get("Placement") == 0, name + " does not default to append")
            form.values.update({"Style": style, "Seed": "314159", "Root": 9, "Scale": 0,
                                "Bars": 1, "BPM": 120, "Density": 0.55, "Swing": 0.12})
            previous_notes = None
            for repetition in range(2):
                original = _Note(time=100, length=300, number=67)
                original_fields = vars(original).copy()
                fl.score = _Score(original)
                namespace["apply"](form)
                _require(fl.score.noteCount > 1, name + " created no notes")
                _require(fl.score.notes[0] is original and vars(original) == original_fields,
                         name + " changed existing music")
                output = []
                for note in fl.score.notes[1:]:
                    _require(type(note.time) is int and note.time >= 768, name + " did not append at a free bar")
                    _require(type(note.length) is int and note.length > 0, name + " emitted invalid note length")
                    _require(type(note.number) is int and 0 <= note.number <= 127, name + " emitted invalid pitch")
                    _require(0 < note.velocity <= 1, name + " emitted invalid FL velocity")
                    _require(note.time + note.length <= 768 + 8 * 4 * 96, name + " exceeded its phrase")
                    if name == "Open Mine Drums.pyscript":
                        _require(note.number == 60, "Drum script did not use its sampler default")
                    output.append((note.time, note.length, note.number, note.velocity))
                if previous_notes is not None:
                    _require(output == previous_notes, name + " is not reproducible with the same settings")
                previous_notes = output
                _require(len(calls) == style * 2 + repetition + 1, name + " called its engine an unexpected number of times")
                config, plan_digest = calls[-1]
                if style in observed_configs:
                    _require(config == observed_configs[style], "Scripts use different configuration for matching controls")
                    _require(plan_digest == observed_plans[style], "Standalone scripts embed inconsistent composition engines")
                else:
                    observed_configs[style] = config
                    observed_plans[style] = plan_digest
                executions += 1
    return {"standalone_scripts": len(sources), "script_executions": executions,
            "styles_checked": len(observed_configs)}


def _read_archive(path):
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        _require(1 <= len(infos) <= 100, "Unexpected archive member count")
        _require(sum(info.file_size for info in infos) <= _MAX_TOTAL_BYTES, "Archive exceeds the size limit")
        files = {}
        folded = set()
        for info in infos:
            name = info.filename
            _require(not info.is_dir(), "Release archive should contain file entries only")
            _require(name.startswith(_ROOT), "Archive member is outside its release root: " + name)
            _require("\\" not in name and ":" not in name and "\x00" not in name,
                     "Unsafe archive filename: " + name)
            _require(all(part not in ("", ".", "..") for part in name.split("/")), "Archive traversal path: " + name)
            _require(name.casefold() not in folded, "Duplicate or case-colliding archive member: " + name)
            folded.add(name.casefold())
            _require(not stat.S_ISLNK(info.external_attr >> 16), "Symlinks are not allowed in the release archive")
            _require(0 <= info.file_size <= _MAX_ENTRY_BYTES, "Archive member exceeds the size limit: " + name)
            _require(not info.flag_bits & 1, "Encrypted archive entries are unsupported")
            relative = name[len(_ROOT):]
            files[relative] = archive.read(info)
        return files


def check_archive(path, expected_commit):
    _require(bool(re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", expected_commit)), "Expected a full lowercase source commit SHA")
    files = _read_archive(path)
    _require("manifest.json" in files, "Release manifest is missing")
    manifest = json.loads(files.pop("manifest.json").decode("utf-8"))
    _require(isinstance(manifest, dict) and manifest.get("schema_version") == 1, "Unsupported manifest schema")
    _require(manifest.get("source_commit") == expected_commit, "Release source commit does not match checked-out source")
    entries = manifest.get("files")
    _require(isinstance(entries, dict) and set(entries) == set(files), "Manifest file list differs from archive contents")
    _require(_REQUIRED_FILES <= set(files), "Required release paths are missing: " + str(sorted(_REQUIRED_FILES - set(files))))
    _require(set(files) <= _REQUIRED_FILES | _OPTIONAL_FILES, "Unexpected release paths: " + str(sorted(set(files) - _REQUIRED_FILES - _OPTIONAL_FILES)))
    for name, content in files.items():
        claimed = entries[name]
        _require(isinstance(claimed, str) and bool(re.fullmatch(r"[0-9a-f]{64}", claimed)), "Invalid manifest hash: " + name)
        _require(hashlib.sha256(content).hexdigest() == claimed, "Hash mismatch: " + name)
    sources = {name: files[_SCRIPT_PREFIX + name].decode("utf-8") for name in _SCRIPT_NAMES}
    result = check_script_sources(sources)
    result.update(_check_portable_session(files))
    result.update({"source_commit": expected_commit, "verified_files": len(files)})
    return result


def _check_portable_session(files):
    """Exercise the delivered CLI modules with synthetic, non-personal data."""
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        for name, content in files.items():
            if name.startswith("composer/"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
        fixture = root / "reference.csv"
        fixture.write_text(
            "Track URI,Track Name,Artist URI(s),Artist Name(s)\n"
            "spotify:track:1234567890123456789012,Test reference,spotify:artist:1234567890123456789012,Test artist\n",
            encoding="utf-8")

        def run(module, *arguments, expected=0):
            outcome = subprocess.run([sys.executable, "-B", str(root / "composer" / module), *map(str, arguments)],
                                     cwd=root, capture_output=True, text=True, timeout=30)
            _require(outcome.returncode == expected, "Packaged CLI failed: " + outcome.stdout + outcome.stderr)
            return outcome

        profile = root / "profile.json"
        run("reference_import.py", "--input", fixture, "--output", profile)
        base, approved, layered = (root / name for name in ("base", "approved", "layered"))
        run("session_cli.py", "new", "--brief", root / "composer/examples/dark_trap.json",
            "--reference-profile", profile, "--output", base)
        run("session_cli.py", "approve", "--session", base / "session.json", "--parts",
            "kick,snare,closed_hat,bass", "--output", approved)
        run("session_cli.py", "add", "--session", approved / "session.json", "--parts", "melody",
            "--reason", "Synthetic package verification", "--output", layered)
        first = json.loads((base / "session.json").read_text(encoding="utf-8"))
        last = json.loads((layered / "session.json").read_text(encoding="utf-8"))
        _require(len(first["active_parts"]) == 4 and len(last["active_parts"]) == 5,
                 "Packaged session did not activate only the selected layer")
        _require(first["composition"] == last["composition"], "Adding a packaged layer changed existing notes")
        _require(first["reference_context"] == last["reference_context"], "Packaged session lost reference provenance")
        _require((layered / "active.mid").read_bytes().startswith(b"MThd"), "Packaged session MIDI is missing")
        kick = next(track for track in last["composition"]["tracks"] if track["name"] == "kick")
        notes = root / "notes.json"
        notes.write_text(json.dumps(kick["notes"]), encoding="utf-8")
        rejected = root / "rejected"
        run("session_cli.py", "revise", "--session", layered / "session.json", "--part", "kick",
            "--notes", notes, "--reason", "Test locked-part rejection", "--output", rejected, expected=2)
        _require(not rejected.exists(), "Rejected lock edit created an output revision")
    return {"portable_session_smoke": "passed", "private_reference_data_in_test": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--expected-commit", help="Defaults to the current repository HEAD")
    args = parser.parse_args()
    try:
        expected = args.expected_commit
        if expected is None:
            expected = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[3],
                                      check=True, text=True, capture_output=True).stdout.strip()
        print(json.dumps(check_archive(args.archive, expected), indent=2))
    except (ValueError, KeyError, TypeError, UnicodeError, OSError, RuntimeError, zipfile.BadZipFile,
            subprocess.CalledProcessError) as error:
        print("Bundle verification failed: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
