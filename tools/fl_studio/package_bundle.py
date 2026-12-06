"""Package release scripts in GitHub Actions; do not run packaging on the PC."""

import argparse
import ast
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path


def standalone(engine, helper, wrapper):
    excluded = ("from openmine_composer import compose", "from openmine_fl import create_part_dialog, apply_part")
    parts = [engine]
    for source in (helper, wrapper):
        parts.append("\n".join(line for line in source.splitlines() if line.strip() not in excluded))
    combined = "\n\n".join(parts) + "\n"
    ast.parse(combined)
    return combined


def package(output, commit):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Build and package this bundle in GitHub Actions")
    source = Path(__file__).resolve().parent
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "Open-Mine-FL-Studio"
        root.mkdir()
        scripts = root / "Piano roll scripts" / "Open Mine"
        scripts.mkdir(parents=True)
        engine = (source / "openmine_composer.py").read_text(encoding="utf-8")
        helper = (source / "piano_roll" / "openmine_fl.py").read_text(encoding="utf-8")
        for wrapper in sorted((source / "piano_roll").glob("*.pyscript")):
            (scripts / wrapper.name).write_text(standalone(engine, helper, wrapper.read_text(encoding="utf-8")), encoding="utf-8")
        cli = root / "composer"
        cli.mkdir()
        for name in ("openmine_composer.py", "quality.py", "midi_export.py", "cli.py"):
            shutil.copy2(source / name, cli / name)
        shutil.copytree(source / "examples", cli / "examples")
        for name in ("README.md", "AGENT_GUIDE.md"):
            shutil.copy2(source / name, root / name)
        if (source / "reference_import.py").exists():
            shutil.copy2(source / "reference_import.py", cli / "reference_import.py")
        manifest = {"schema_version": 1, "source_commit": commit, "files": {}}
        for path in sorted(root.rglob("*")):
            if path.is_file():
                manifest["files"][path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        archive = output / "Open-Mine-FL-Studio.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    bundle.write(path, path.relative_to(root.parent))
        (output / "SHA256SUMS.txt").write_text(hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name + "\n", encoding="ascii")
        print(archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--commit", required=True)
    options = parser.parse_args()
    package(options.output, options.commit)
