"""
Path constants and configuration for the personal knowledge base.

All paths are relative to the project root (directory containing scripts/).
"""

import os
from pathlib import Path
from datetime import datetime, timezone

# ── Paths ──────────────────────────────────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent.parent
DAILY_DIR = ROOT_DIR / "daily"
KNOWLEDGE_DIR = ROOT_DIR / "knowledge"
CONCEPTS_DIR = KNOWLEDGE_DIR / "concepts"
CONNECTIONS_DIR = KNOWLEDGE_DIR / "connections"
QA_DIR = KNOWLEDGE_DIR / "qa"
REPORTS_DIR = ROOT_DIR / "reports"
SCRIPTS_DIR = ROOT_DIR / "scripts"
AGENTS_FILE = ROOT_DIR / "AGENTS.md"

INDEX_FILE = KNOWLEDGE_DIR / "index.md"
LOG_FILE = KNOWLEDGE_DIR / "log.md"
STATE_FILE = SCRIPTS_DIR / "state.json"

# ── LLM Configuration (env vars with defaults) ─────────────────────────
LOCAL_LLM_URL = os.environ.get("LOCAL_LLM_URL", "http://localhost:1234/v1")
LOCAL_LLM_MODEL = os.environ.get("LOCAL_LLM_MODEL", "qwen/qwen3.6-35b-a3b")

# ── Compile Configuration (env vars with defaults) ─────────────────────
COMPILE_TIMEOUT = int(os.environ.get("COMPILE_TIMEOUT", "300"))
COMPILE_MAX_TOKENS = int(os.environ.get("COMPILE_MAX_TOKENS", "8192"))
COMPILE_MAX_ARTICLES = int(os.environ.get("COMPILE_MAX_ARTICLES", "5"))

# ── Flush Configuration (env vars with defaults) ────────────────────────
FLUSH_TIMEOUT = int(os.environ.get("FLUSH_TIMEOUT", "120"))
FLUSH_TEMPERATURE = float(os.environ.get("FLUSH_TEMPERATURE", "0.3"))

# ── Query Configuration (env vars with defaults) ────────────────────────
QUERY_TIMEOUT = int(os.environ.get("QUERY_TIMEOUT", "300"))
QUERY_MAX_TOKENS = int(os.environ.get("QUERY_MAX_TOKENS", "4096"))

# ── Lint Configuration (env vars with defaults) ─────────────────────────
LINT_TIMEOUT = int(os.environ.get("LINT_TIMEOUT", "300"))

# ── Timezone ───────────────────────────────────────────────────────────
TIMEZONE = "America/Chicago"


def now_iso() -> str:
    """Current time in ISO 8601 format."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def today_iso() -> str:
    """Current date in ISO 8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")
