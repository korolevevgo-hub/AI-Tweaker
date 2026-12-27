"""Refresh release locks using the same uv version as the workflow."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "3.14.11"
UV = "0.14.0"
PLATFORMS = {
    "macos-arm64": "aarch64-apple-darwin",
    "macos-x86_64": "x86_64-apple-darwin",
    "windows-x86_64": "x86_64-pc-windows-msvc",
    "linux-x86_64": "x86_64-manylinux_2_39",
}


def main():
    if subprocess.check_output(["uv", "--version"], text=True).split()[1] != UV:
        sys.exit(f"Install uv {UV} before refreshing release locks.")
    for target, platform in {**PLATFORMS, "bootstrap": PLATFORMS["linux-x86_64"],
                             "security": PLATFORMS["linux-x86_64"]}.items():
        dest = ROOT / "requirements" / target / "requirements.txt"
        dest.parent.mkdir(parents=True, exist_ok=True)
        sources = (["pyproject.toml", "requirements/test.in", "--extra", "desktop"]
                   if target in PLATFORMS else [f"requirements/{target}.in"])
        subprocess.run([
            "uv", "pip", "compile", *sources,
            "--python-version", PYTHON, "--python-platform", platform,
            "--upgrade", "--generate-hashes",
            "--no-header", "--no-annotate",
            "--output-file", str(dest), "--quiet",
        ], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
