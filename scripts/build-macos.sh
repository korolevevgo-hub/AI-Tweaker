#!/bin/sh
# Build the desktop app from the current checkout without installing global tools.
set -eu

case "${1-}" in
    -h|--help)
        echo "Usage: $0"
        echo "Build and test AI Tweaker.app and a DMG in dist/desktop on this Mac."
        exit 0 ;;
esac
if [ "$#" -ne 0 ]; then
    echo "Usage: $0" >&2
    exit 2
fi
if [ "$(uname -s)" != Darwin ]; then
    echo "Run this script on macOS in a graphical login session." >&2
    exit 1
fi

unset CDPATH
cd -P -- "$(dirname -- "$0")/.."
# Keep the versions and archive hashes in sync with .github/workflows/release.yml.
uv_version=0.14.0
python_version=3.14.11
arch=$(uname -m)
case "$arch" in
    arm64)
        target=aarch64-apple-darwin
        sha=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
    x86_64)
        target=x86_64-apple-darwin
        sha=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45 ;;
    *)
        echo "Unsupported macOS architecture: $arch" >&2
        exit 1 ;;
esac

tools="$PWD/build/macos-$arch"
mkdir -p "$tools"
work=$(mktemp -d "$tools/build.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

verify_uv() {
    printf '%s  %s\n' "$sha" "$1" | shasum -a 256 -c -
}

echo "Preparing uv $uv_version for macOS $arch..."
archive="$tools/uv-$uv_version.tar.gz"
if [ ! -f "$archive" ] || ! verify_uv "$archive" >/dev/null 2>&1; then
    curl -q --fail --location --show-error --silent --retry 3 --connect-timeout 20 --proto '=https' \
        -o "$work/uv.tar.gz" "https://github.com/astral-sh/uv/releases/download/$uv_version/uv-$target.tar.gz"
    verify_uv "$work/uv.tar.gz"
    mv "$work/uv.tar.gz" "$archive"
fi
tar -xzf "$archive" -C "$work" "uv-$target/uv"
uv="$work/uv-$target/uv"

unset PYTHONHOME PYTHONPATH VIRTUAL_ENV AI_TWEAKER_METRICS_HOST
export UV_NO_CONFIG=1 UV_CACHE_DIR="$tools/cache" UV_PYTHON_INSTALL_DIR="$tools/python"
echo "Preparing isolated Python $python_version and checking dependencies..."
"$uv" venv --managed-python --python "$python_version" "$work/venv"
python="$work/venv/bin/python"
"$python" -I scripts/check-runtime.py
if [ "$("$python" -I -c 'import platform; print(platform.machine())')" != "$arch" ]; then
    echo "Python architecture does not match $arch." >&2
    exit 1
fi
"$uv" pip install --python "$python" --require-hashes --only-binary=:all: \
    -r requirements/bootstrap/requirements.txt
"$uv" pip install --python "$python" --require-hashes --no-build-isolation \
    --only-binary=:all: --no-binary=proxy-tools -r "requirements/macos-$arch/requirements.txt"
"$uv" pip check --python "$python"

echo "Packaging AI Tweaker. A temporary window will open for the launch test."
"$python" -I scripts/build-desktop.py
cd dist/desktop
dmg="ai-tweaker-macos-$arch.dmg"
shasum -a 256 "$dmg" > "$work/$dmg.sha256"
mv "$work/$dmg.sha256" "$dmg.sha256"
printf 'App: %s/AI Tweaker.app\nDMG: %s/%s\nSHA-256: %s/%s.sha256\n' "$PWD" "$PWD" "$dmg" "$PWD" "$dmg"
