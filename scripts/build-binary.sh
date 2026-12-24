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
python3 scripts/configure-metrics.py

python3 -m PyInstaller \
    --clean \
    --noconfirm \
    --onefile \
    --name ai-agent-cleaner \
    --specpath build \
    --paths "$REPO_ROOT/src" \
    --add-data "$REPO_ROOT/src/ai_agent_cleaner/agents.json:ai_agent_cleaner" \
    --add-data "$REPO_ROOT/src/ai_agent_cleaner/static:ai_agent_cleaner/static" \
    --add-data "$REPO_ROOT/build/public-metrics.json:ai_agent_cleaner" \
    packaging/launcher.py

echo "Built: $REPO_ROOT/dist/ai-agent-cleaner"
