#!/usr/bin/env bash
#
# install.sh — Install the OpenCode Memory Compiler into a project.
#
# Usage:
#   ./install.sh [project-root]
#
# If no argument is given, uses the current directory.
# The script is idempotent — it never overwrites existing files.
#
# What it does:
#   1. Copies plugin/memory.ts to ~/.opencode/plugins/ (global)
#   2. Registers the plugin in ~/.config/opencode/opencode.jsonc (global)
#   3. Copies scripts/*.py to <project>/scripts/ (per-project)
#   4. Copies AGENTS.md to <project>/ (if missing)
#   5. Creates .env.example in <project>/ (if missing)

set -euo pipefail

# Resolve script directory (where this script lives in the repo)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_SRC="$SCRIPT_DIR/plugin/memory.ts"
SCRIPTS_DIR_SRC="$SCRIPT_DIR/scripts"
AGENTS_SRC="$SCRIPT_DIR/AGENTS.md"

# Determine target project directory
PROJECT_DIR="${1:-.}"
PROJECT_DIR="$(cd "$PROJECT_DIR" && pwd)"

# ── Globals ────────────────────────────────────────────────────────────

GLOBAL_PLUGIN_DIR="$HOME/.opencode/plugins"
GLOBAL_CONFIG="$HOME/.config/opencode/opencode.jsonc"

# ── Helpers ────────────────────────────────────────────────────────────

ensure_dir() {
  mkdir -p "$1"
}

copy_if_missing() {
  local src="$1" dest="$2"
  if [ -f "$dest" ]; then
    echo "  SKIP (exists): $dest"
  else
    cp "$src" "$dest"
    echo "  COPIED:      $dest"
  fi
}

# ── Step 1: Install global plugin ──────────────────────────────────────

echo "=== OpenCode Memory Compiler — Install ==="
echo ""
echo "Project: $PROJECT_DIR"
echo ""

# Ensure global plugin directory exists
ensure_dir "$GLOBAL_PLUGIN_DIR"

# Copy plugin file
if [ -f "$GLOBAL_PLUGIN_DIR/memory.ts" ]; then
  echo "  SKIP (exists): $GLOBAL_PLUGIN_DIR/memory.ts"
else
  cp "$PLUGIN_SRC" "$GLOBAL_PLUGIN_DIR/memory.ts"
  echo "  COPIED:      $GLOBAL_PLUGIN_DIR/memory.ts"
fi

# Register plugin in global config
if [ -f "$GLOBAL_CONFIG" ]; then
  # Check if plugin is already registered
  if grep -q '"plugin"' "$GLOBAL_CONFIG" 2>/dev/null; then
    if grep -q 'memory.ts' "$GLOBAL_CONFIG" 2>/dev/null; then
      echo "  SKIP (already registered): memory.ts in $GLOBAL_CONFIG"
    else
      # Add plugin registration (insert before closing brace)
      sed -i.bak 's/}$/  "plugin": [\n    ".\/plugins\/memory.ts"\n  ]\n}/' "$GLOBAL_CONFIG"
      rm -f "${GLOBAL_CONFIG}.bak"
      echo "  UPDATED:     $GLOBAL_CONFIG (added plugin registration)"
    fi
  else
    # Add plugin registration
    sed -i.bak 's/}$/  "plugin": [\n    ".\/plugins\/memory.ts"\n  ]\n}/' "$GLOBAL_CONFIG"
    rm -f "${GLOBAL_CONFIG}.bak"
    echo "  UPDATED:     $GLOBAL_CONFIG (added plugin registration)"
  fi
else
  # Create global config with plugin registration
  cat > "$GLOBAL_CONFIG" << 'EOF'
{
  "$schema": "https://opencode.ai/config.json",
  "plugin": [
    "./plugins/memory.ts"
  ]
}
EOF
  echo "  CREATED:     $GLOBAL_CONFIG"
fi

# ── Step 2: Install per-project scripts ────────────────────────────────

echo ""
echo "Per-project scripts:"

# Ensure project scripts directory exists
ensure_dir "$PROJECT_DIR/scripts"

# Copy each script
for script in "$SCRIPTS_DIR_SRC"/*.py; do
  [ -f "$script" ] || continue
  basename=$(basename "$script")
  copy_if_missing "$script" "$PROJECT_DIR/scripts/$basename"
done

# Copy AGENTS.md if missing
if [ -f "$AGENTS_SRC" ]; then
  copy_if_missing "$AGENTS_SRC" "$PROJECT_DIR/AGENTS.md"
fi

# ── Step 3: Create .env.example ────────────────────────────────────────

if [ ! -f "$PROJECT_DIR/.env" ] && [ ! -f "$PROJECT_DIR/.env.example" ]; then
  cat > "$PROJECT_DIR/.env.example" << 'EOF'
# OpenCode Memory Compiler — Environment Variables
# Copy this file to .env and customize as needed.

# ── Plugin Configuration ──────────────────────────────────────────────
# Where the plugin writes conversation context files (relative to project root)
MEMORY_DAILY_DIR=./daily

# Path to the flush script (relative to project root)
MEMORY_FLUSH_SCRIPT=./scripts/flush-opencode.py

# Minimum conversation turns before a flush is triggered
# Set to 0 to flush every session, even short ones
MEMORY_MIN_TURNS=2

# Maximum conversation turns to extract (for context window management)
MEMORY_MAX_TURNS=30

# Maximum characters to extract from conversation
MEMORY_MAX_CONTEXT_CHARS=15000

# ── LLM Configuration ─────────────────────────────────────────────────
# Your local MLX server endpoint (must be running)
LOCAL_LLM_URL=http://localhost:1234/v1

# Model name (must match a model served by your MLX server)
LOCAL_LLM_MODEL=qwen/qwen3.6-35b-a3b

# Timeout for flush operations (seconds)
FLUSH_TIMEOUT=120

# Temperature for flush (lower = more deterministic extraction)
FLUSH_TEMPERATURE=0.3

# Timeout for compile operations (seconds)
COMPILE_TIMEOUT=300

# Maximum output tokens for compile
COMPILE_MAX_TOKENS=8192

# ── Compile Configuration ─────────────────────────────────────────────
# How many existing articles to include in compile context
# (higher = more accurate but slower)
COMPILE_MAX_ARTICLES=5
EOF
  echo ""
  echo "  CREATED:     $PROJECT_DIR/.env.example"
  echo "  (copy to .env and customize if needed)"
fi

# ── Done ───────────────────────────────────────────────────────────────

echo ""
echo "=== Install Complete ==="
echo ""
echo "Next steps:"
echo "  1. Start a local LLM server exposing /v1/chat/completions (llama.cpp, MLX, Ollama, etc.)"
echo "  2. Copy .env.example to .env and customize (optional)"
echo "  3. Start having conversations in OpenCode (2+ turns)"
echo "  4. Periodically run: uv run scripts/compile-opencode.py"
echo ""
echo "The plugin will capture knowledge into daily/ automatically."
echo "Run the compile script to convert daily logs into knowledge articles."
