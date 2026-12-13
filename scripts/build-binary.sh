#!/bin/sh

set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

cd "$REPO_ROOT"

if [ "$(uname -s)" != "Darwin" ]; then
    echo "AI Agent Cleaner binaries must be built on macOS." >&2
    exit 1
fi

mkdir -p build

python3 -m PyInstaller \
    --clean \
    --noconfirm \
    --onefile \
    --name ai-agent-cleaner \
    --specpath build \
    --paths src \
    --collect-data ai_agent_cleaner \
    packaging/launcher.py

echo "Built: $REPO_ROOT/dist/ai-agent-cleaner"
