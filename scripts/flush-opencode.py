"""
Memory flush script — extracts knowledge from conversation context.

Adapted from the Claude Code memory compiler. Calls the local LLM (MLX/Qwen)
via the OpenAI-compatible API to extract structured knowledge from conversations.

Usage:
    uv run python scripts/flush-opencode.py <context_file.md> <session_id> <daily_dir>

Configuration (environment variables):
    LOCAL_LLM_URL        - LLM server endpoint (default: http://localhost:1234/v1)
    LOCAL_LLM_MODEL      - Model name (default: qwen/qwen3.6-35b-a3b)
    FLUSH_TIMEOUT        - Response timeout in seconds (default: 120)
    FLUSH_TEMPERATURE    - LLM temperature (default: 0.3)
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

# ── Configuration ──────────────────────────────────────────────────────
LOCAL_LLM_URL = os.environ.get("LOCAL_LLM_URL", "http://localhost:1234/v1")
LOCAL_LLM_MODEL = os.environ.get("LOCAL_LLM_MODEL", "qwen/qwen3.6-35b-a3b")
FLUSH_TIMEOUT = int(os.environ.get("FLUSH_TIMEOUT", "120"))
FLUSH_TEMPERATURE = float(os.environ.get("FLUSH_TEMPERATURE", "0.3"))


def append_to_daily_log(content: str, section: str, daily_dir: str) -> None:
    """Append content to today's daily log."""
    today = datetime.now(timezone.utc).astimezone()
    log_path = Path(daily_dir) / f"{today.strftime('%Y-%m-%d')}.md"

    log_path.parent.mkdir(parents=True, exist_ok=True)

    if not log_path.exists():
        log_path.write_text(
            f"# Daily Log: {today.strftime('%Y-%m-%d')}\n\n## Sessions\n\n## Memory Maintenance\n\n",
            encoding="utf-8",
        )

    time_str = today.strftime("%H:%M")
    entry = f"### {section} ({time_str})\n\n{content}\n\n"

    with open(log_path, "a", encoding="utf-8") as f:
        f.write(entry)


async def run_flush(context: str) -> str:
    """Use local LLM to extract important knowledge from conversation context."""
    prompt = f"""Review the conversation context below and respond with a concise summary
of important items that should be preserved in the daily log.
Do NOT use any tools — just return plain text.

Format your response as a structured daily log entry with these sections:

**Context:** [One line about what the user was working on]

**Key Exchanges:**
- [Important Q&A or discussions]

**Decisions Made:**
- [Any decisions with rationale]

**Lessons Learned:**
- [Gotchas, patterns, or insights discovered]

**Action Items:**
- [Follow-ups or TODOs mentioned]

Skip anything that is:
- Routine tool calls or file reads
- Content that's trivial or obvious
- Trivial back-and-forth or clarification exchanges

Only include sections that have actual content. If nothing is worth saving,
respond with exactly: FLUSH_OK

## Conversation Context

{context}"""

    async with httpx.AsyncClient(timeout=FLUSH_TIMEOUT) as client:
        resp = await client.post(
            f"{LOCAL_LLM_URL}/chat/completions",
            json={
                "model": LOCAL_LLM_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 2048,
                "temperature": FLUSH_TEMPERATURE,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]


def main():
    if len(sys.argv) < 4:
        print(f"Usage: {sys.argv[0]} <context_file.md> <session_id> <daily_dir>")
        sys.exit(1)

    context_file = Path(sys.argv[1])
    session_id = sys.argv[2]
    daily_dir = sys.argv[3]

    if not context_file.exists():
        print(f"Context file not found: {context_file}")
        return

    context = context_file.read_text(encoding="utf-8").strip()
    if not context:
        print("Context file is empty, skipping")
        context_file.unlink(missing_ok=True)
        return

    print(f"Flushing session {session_id}: {len(context)} chars")

    response = asyncio.run(run_flush(context))

    if "FLUSH_OK" in response:
        print("Result: FLUSH_OK")
        append_to_daily_log(
            "FLUSH_OK - Nothing worth saving from this session",
            "Memory Flush",
            daily_dir,
        )
    else:
        print(f"Result: saved to daily log ({len(response)} chars)")
        append_to_daily_log(response, "Session", daily_dir)

    # Clean up context file
    context_file.unlink(missing_ok=True)
    print(f"Flush complete for session {session_id}")


if __name__ == "__main__":
    main()
