"""Build manifest/check release evidence without importing the application."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

FILES = {"images.tar.gz", "deploy.sh", "release.py", "release.compose.json", "release-gates.json"}
GATES = {"mongodb_replica_set_acceptance", "trusted_target_and_restore", "database_compatible_rollback"}


def sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("A full lowercase 40-character commit SHA is required")
    return value


def checksum(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def gates(path):
    root = Path(path).resolve().parent
    data = json.loads(Path(path).read_text())
    if data.get("schema_version") != 1 or set(data.get("gates", {})) != GATES:
        raise ValueError("Invalid release gate schema")
    for name, gate in data["gates"].items():
        if gate.get("status") != "PASS" or not isinstance(gate.get("evidence"), str):
            raise ValueError(f"Release blocked: {name} is not verified")
        evidence = (root / gate["evidence"]).resolve()
        if not evidence.is_relative_to(root) or not evidence.is_file() or evidence.stat().st_size == 0:
            raise ValueError(f"Release blocked: {name} requires reviewed evidence")
    return data


def manifest(directory, commit):
    directory = Path(directory)
    sha(commit)
    images = {}
    for service in ("backend", "frontend"):
        tag = f"moneda-release-{service}:{commit}"
        image_id = subprocess.check_output(["docker", "image", "inspect", tag, "--format", "{{.Id}}"], text=True).strip()
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
            raise ValueError("Invalid built image identity")
        images[service] = {"tag": tag, "id": image_id}
    result = {"schema_version": 1, "source_sha": commit, "images": images,
        "files": {name: checksum(directory / name) for name in sorted(FILES)}}
    (directory / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def verify(directory, commit):
    directory = Path(directory)
    data = json.loads((directory / "manifest.json").read_text())
    if data.get("schema_version") != 1 or data.get("source_sha") != sha(commit) or set(data.get("files", {})) != FILES:
        raise ValueError("Release manifest does not match requested commit/files")
    for name, expected in data["files"].items():
        if (directory / name).is_symlink() or checksum(directory / name) != expected:
            raise ValueError("Release file integrity failed")
    if set(data.get("images", {})) != {"backend", "frontend"}:
        raise ValueError("Release requires both images")
    for service, image in data["images"].items():
        if image.get("tag") != f"moneda-release-{service}:{commit}" or not re.fullmatch(r"sha256:[0-9a-f]{64}", image.get("id", "")):
            raise ValueError("Release image identity failed")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("manifest", "verify", "gates"))
    parser.add_argument("path")
    parser.add_argument("commit", nargs="?")
    args = parser.parse_args()
    if args.command == "gates":
        gates(args.path)
    elif args.command == "manifest":
        manifest(args.path, args.commit)
    else:
        verify(args.path, args.commit)
