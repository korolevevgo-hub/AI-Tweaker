"""Assemble an npx launcher pinned to the exact native plugin bundles from CI."""

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
import tarfile


HERE = Path(__file__).resolve().parent
VERSION = json.loads((HERE / "extension.json").read_text(encoding="utf-8"))["version"]
TARGETS = ("darwin-arm64", "darwin-x86_64", "linux-x86_64", "win32-amd64")
LAUNCHER = "ai-tweaker-setup.tgz"


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_launcher(path, hashes):
    package = {
        "name": "ai-tweaker-setup", "version": VERSION, "private": True,
        "license": "MIT", "engines": {"node": ">=22"},
        "bin": {"ai-tweaker-setup": "install.cjs"},
    }
    # Explicit file allowlist. No npm lifecycle scripts or runtime dependencies.
    files = {
        "package.json": json.dumps(package, indent=2).encode(),
        "bundles.json": json.dumps(hashes, indent=2, sort_keys=True).encode(),
        # A Windows checkout may use CRLF. Keep the Unix shebang executable
        # and the release payload identical across checkout configurations.
        "install.cjs": (HERE / "setup" / "install.cjs").read_text(encoding="utf-8").encode(),
        "LICENSE": (HERE.parent / "LICENSE").read_text(encoding="utf-8").encode(),
    }
    with path.open("wb") as stream, gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w") as archive:
            for name, data in files.items():
                entry = tarfile.TarInfo(f"package/{name}")
                entry.size = len(data)
                entry.mode = 0o755 if name == "install.cjs" else 0o644
                archive.addfile(entry, io.BytesIO(data))


def package(source, output, *, local=False):
    bundles = {}
    for target in TARGETS:
        name = f"ai-tweaker-plugins-{VERSION}-{target}.tar.gz"
        files = list(source.rglob(name))
        if not files and local:
            continue
        if len(files) != 1 or files[0].is_symlink() or not files[0].is_file() or not files[0].stat().st_size:
            raise ValueError(f"Expected one non-empty bundle for {target}, found {len(files)}")
        bundles[target] = files[0]
    if not bundles:
        raise ValueError("No current plugin bundles found")
    output.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for target, path in bundles.items():
        dest = output / path.name
        if path.resolve() != dest.resolve():
            shutil.copyfile(path, dest)
        hashes[target] = checksum(dest)
    write_launcher(output / LAUNCHER, hashes)
    lines = [f"{checksum(output / LAUNCHER)}  {LAUNCHER}\n"]
    lines += [f"{hashes[key]}  {path.name}\n" for key, path in bundles.items()]
    (output / "SHA256SUMS").write_text("".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--local", action="store_true", help="Allow a subset of platforms for local testing")
    args = parser.parse_args()
    package(args.source, args.output, local=args.local)
