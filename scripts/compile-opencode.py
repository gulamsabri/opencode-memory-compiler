"""
Compile daily conversation logs into structured knowledge articles.

Adapted from the Claude Code memory compiler. Calls the local LLM (MLX/Qwen)
via the OpenAI-compatible API and parses a structured output protocol for
file operations.

Usage:
    uv run scripts/compile-opencode.py              # compile new/changed logs
    uv run scripts/compile-opencode.py --all         # force recompile everything
    uv run scripts/compile-opencode.py --file daily/2026-06-01.md  # specific log
    uv run scripts/compile-opencode.py --dry-run     # show what would compile

Configuration (environment variables):
    LOCAL_LLM_URL           - LLM server endpoint (default: http://localhost:1234/v1)
    LOCAL_LLM_MODEL         - Model name (default: qwen/qwen3.6-35b-a3b)
    COMPILE_TIMEOUT         - Response timeout in seconds (default: 300)
    COMPILE_MAX_TOKENS      - Max output tokens (default: 8192)
    COMPILE_MAX_ARTICLES    - Existing articles to include in context (default: 5)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from config import (
    AGENTS_FILE,
    COMPILE_MAX_ARTICLES,
    COMPILE_MAX_TOKENS,
    COMPILE_TIMEOUT,
    CONCEPTS_DIR,
    CONNECTIONS_DIR,
    DAILY_DIR,
    FLUSH_TIMEOUT,
    FLUSH_TEMPERATURE,
    INDEX_FILE,
    KNOWLEDGE_DIR,
    LOCAL_LLM_MODEL,
    LOCAL_LLM_URL,
    LOG_FILE,
    QA_DIR,
    QUERY_MAX_TOKENS,
    QUERY_TIMEOUT,
    REPORTS_DIR,
    SCRIPTS_DIR,
    STATE_FILE,
    now_iso,
    today_iso,
)
from utils import (
    build_index_entry,
    count_inbound_links,
    extract_wikilinks,
    file_hash,
    get_article_word_count,
    list_raw_files,
    list_wiki_articles,
    load_state,
    read_wiki_index,
    save_state,
    wiki_article_exists,
)


# ── Output protocol ────────────────────────────────────────────────────
# The LLM outputs file operations using this format:
#   FILE: path/to/file.md
#   ---
#   file content
#   ENDFILE
# Multiple FILE/ENDFILE blocks allowed (one per file).


def parse_file_operations(llm_response: str) -> list[tuple[str, str]]:
    """Parse FILE/ENDFILE blocks from LLM response.

    Handles both raw protocol output and code-block-wrapped output.

    Returns list of (path, content) tuples.
    """
    # Try raw protocol first (FILE: path\n---\ncontent\nENDFILE)
    pattern = r"FILE:\s*(.+?)\n---\n(.*?)\nENDFILE"
    matches = re.findall(pattern, llm_response, re.DOTALL)
    if matches:
        return [(path.strip(), content.strip()) for path, content in matches]

    # Fallback: try to extract from markdown code blocks
    block_pattern = r"```\nFILE:\s*(.+?)\n---\n(.*?)\nENDFILE\s*```"
    block_matches = re.findall(block_pattern, llm_response, re.DOTALL)
    if block_matches:
        return [(path.strip(), content.strip()) for path, content in block_matches]

    return []


def build_existing_articles_context(max_articles: int = 5) -> str:
    """Read existing wiki articles for context, limited to most relevant."""
    articles = list_wiki_articles()

    if not articles:
        return "(No existing articles yet)"

    # Include the first N articles from the index
    relevant_slugs = set()
    for article_path in articles[:max_articles]:
        rel = article_path.relative_to(KNOWLEDGE_DIR)
        relevant_slugs.add(str(rel))

    parts = []
    for article_path in articles:
        rel = str(article_path.relative_to(KNOWLEDGE_DIR))
        if rel in relevant_slugs:
            content = article_path.read_text(encoding="utf-8")
            parts.append(f"### {rel}\n```markdown\n{content}\n```")

    return "\n\n".join(parts) if parts else "(No existing articles yet)"


def _update_index(log_name: str, ts: str, operations: list[tuple[str, str]]) -> None:
    """Append new concept entries to index.md based on created files."""
    new_entries = []
    for path, content in operations:
        rel = path.replace(str(ROOT_DIR) + "/", "")
        if "/concepts/" not in rel:
            continue
        title_match = re.search(r'title:\s*"([^"]+)"', content)
        summary = title_match.group(1) if title_match else rel.split("/")[-1]
        entry = build_index_entry(rel, summary, f"daily/{log_name}", ts)
        new_entries.append(entry)

    if not new_entries:
        return

    if INDEX_FILE.exists():
        index_content = INDEX_FILE.read_text(encoding="utf-8")
        sep_idx = index_content.find("|---------")
        if sep_idx != -1:
            insert_pos = index_content.find("\n", sep_idx) + 1
            new_content = (
                index_content[:insert_pos]
                + "\n".join(new_entries)
                + "\n"
                + index_content[insert_pos:]
            )
            INDEX_FILE.write_text(new_content, encoding="utf-8")
            print(f"  Updated index.md with {len(new_entries)} entries")
    else:
        header = "# Knowledge Base Index\n\n| Article | Summary | Compiled From | Updated |\n|---------|---------|---------------|---------|"
        INDEX_FILE.write_text(header + "\n" + "\n".join(new_entries) + "\n", encoding="utf-8")


def _update_log(log_name: str, created: int, operations: list[tuple[str, str]]) -> None:
    """Append compilation entry to log.md."""
    ts = now_iso()
    created_articles = []
    for path, _ in operations:
        rel = path.replace(str(ROOT_DIR) + "/", "")
        if "/concepts/" in rel or "/connections/" in rel:
            slug = rel.replace(".md", "")
            created_articles.append(f"[[{slug}]]")

    entry = f"\n## [{ts}] compile | {log_name}\n- Source: daily/{log_name}\n"
    if created_articles:
        entry += f"- Articles created: {', '.join(created_articles)}\n"
    else:
        entry += "- Articles created: (none)\n"

    if LOG_FILE.exists():
        log_content = LOG_FILE.read_text(encoding="utf-8")
        LOG_FILE.write_text(log_content + entry, encoding="utf-8")
        print(f"  Updated log.md")
    else:
        LOG_FILE.write_text(entry, encoding="utf-8")


async def call_local_llm(prompt: str) -> str:
    """Call the local LLM via OpenAI-compatible API."""
    async with httpx.AsyncClient(timeout=COMPILE_TIMEOUT) as client:
        resp = await client.post(
            f"{LOCAL_LLM_URL}/chat/completions",
            json={
                "model": LOCAL_LLM_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": COMPILE_MAX_TOKENS,
                "temperature": 0.3,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]


async def compile_daily_log(log_path: Path, state: dict) -> tuple[int, int]:
    """Compile a single daily log into knowledge articles.

    Returns (files_created, files_updated) count.
    """
    log_content = log_path.read_text(encoding="utf-8")
    schema = AGENTS_FILE.read_text(encoding="utf-8") if AGENTS_FILE.exists() else ""
    wiki_index = read_wiki_index()
    existing_articles = build_existing_articles_context(max_articles=COMPILE_MAX_ARTICLES)

    # Build list of existing article slugs for reference
    existing_slugs = []
    for article_path in list_wiki_articles():
        rel = article_path.relative_to(KNOWLEDGE_DIR)
        existing_slugs.append(f"- {rel.stem}")

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    prompt = f"""You are a knowledge compiler. Your job is to read daily conversation logs
and extract knowledge into structured wiki articles.

## Schema (AGENTS.md)

{schema}

## Current Wiki Index

{wiki_index}

## Existing Wiki Articles

{existing_articles}

## Existing Article Slugs (for cross-referencing):
{chr(10).join(existing_slugs)}

## Daily Log to Compile

**File:** {log_path.name}

{log_content}

## Your Task

Read the daily log above and compile it into wiki articles following the schema exactly.

### Rules:

1. **Extract key concepts** — Identify 3-7 distinct concepts worth their own article
2. **Create concept articles** in `knowledge/concepts/` — One .md file per concept
   - Use the exact article format from AGENTS.md (YAML frontmatter + sections)
   - Include `sources:` in frontmatter pointing to the daily log file
   - Use `[[concepts/slug]]` wikilinks to link to related concepts
   - Write in encyclopedia style — neutral, comprehensive
3. **Create connection articles** in `knowledge/connections/` if this log reveals
   non-obvious relationships between 2+ existing concepts
4. **Update existing articles** if this log adds new information to concepts already in the wiki
   - Read the existing article, add the new information, add the source to frontmatter
5. **Update knowledge/index.md** — Add new entries to the table
   - Each entry: `| [[path/slug]] | One-line summary | source-file | {ts} |`
6. **Append to knowledge/log.md** — Add a timestamped entry:
   ```
   ## [{ts}] compile | {log_path.name}
   - Source: daily/{log_path.name}
   - Articles created: [[concepts/x]], [[concepts/y]]
   - Articles updated: [[concepts/z]] (if any)
   ```

### CRITICAL: Output Protocol

You MUST output your work using the FILE/ENDFILE protocol. This is NOT optional.

Each file you create or update MUST be wrapped in exactly this format (no markdown code blocks, no backticks):

FILE: knowledge/concepts/new-concept.md
---
---
title: "New Concept"
aliases: []
tags: [tag1, tag2]
sources:
  - "daily/2026-06-18.md"
created: 2026-06-18
updated: 2026-06-18
---

# New Concept

Content here...
## Key Points
- ...
## Details
- ...
## Related Concepts
- [[concepts/other-concept]]
## Sources
- [[daily/2026-06-18.md]]
ENDFILE

Then another file:

FILE: knowledge/index.md
---
(index content with new entries appended)
ENDFILE

RULES:
- Start with `FILE: <full-path>` on its own line
- Next line MUST be exactly `---`
- Then the file content
- Then `ENDFILE` on its own line
- Do NOT wrap in markdown code blocks (no ``` around the blocks)
- Do NOT add explanatory text between FILE blocks
- You may have multiple FILE/ENDFILE blocks (one per file)
- If no compilation is needed, output ONLY: (nothing to compile)

### File paths:
- Write concept articles to: {CONCEPTS_DIR}
- Write connection articles to: {CONNECTIONS_DIR}
- Update index at: {INDEX_FILE}
- Append log at: {LOG_FILE}

### Quality standards:
- Every article must have complete YAML frontmatter
- Every article must link to at least 2 other articles via [[wikilinks]]
- Key Points section should have 3-5 bullet points
- Details section should have 2+ paragraphs
- Related Concepts section should have 2+ entries
- Sources section should cite the daily log with specific claims extracted
"""

    try:
        llm_response = await call_local_llm(prompt)
    except Exception as e:
        print(f"  Error calling LLM: {e}")
        return 0, 0

    # Parse file operations from LLM response
    operations = parse_file_operations(llm_response)
    if not operations:
        print("  No file operations in LLM response (nothing new to compile)")
        return 0, 0

    created = 0
    updated = 0

    for file_path, content in operations:
        full_path = Path(file_path)
        # Resolve relative to ROOT_DIR
        if not full_path.is_absolute():
            full_path = ROOT_DIR / full_path

        full_path.parent.mkdir(parents=True, exist_ok=True)

        if full_path.exists():
            updated += 1
            print(f"  Updated: {full_path.relative_to(ROOT_DIR)}")
        else:
            created += 1
            print(f"  Created: {full_path.relative_to(ROOT_DIR)}")

        full_path.write_text(content, encoding="utf-8")

    # Update state
    rel_path = log_path.name
    state.setdefault("ingested", {})[rel_path] = {
        "hash": file_hash(log_path),
        "compiled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files_created": created,
        "files_updated": updated,
    }
    state["total_cost"] = state.get("total_cost", 0.0)
    save_state(state)

    # Auto-update index.md and log.md based on created concepts
    if created > 0:
        _update_index(log_path.name, ts, operations)
        _update_log(log_path.name, created, operations)

    return created, updated


def main():
    parser = argparse.ArgumentParser(
        description="Compile daily logs into knowledge articles (local LLM version)"
    )
    parser.add_argument("--all", action="store_true", help="Force recompile all logs")
    parser.add_argument("--file", type=str, help="Compile a specific daily log file")
    parser.add_argument("--dry-run", action="store_true", help="Show what would compile")
    parser.add_argument(
        "--llm-url", type=str, default=None, help="Override LLM URL (default: env or localhost:1234)"
    )
    args = parser.parse_args()

    if args.llm_url:
        global LOCAL_LLM_URL
        LOCAL_LLM_URL = args.llm_url

    state = load_state()

    # Ensure directories exist
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    CONCEPTS_DIR.mkdir(parents=True, exist_ok=True)
    CONNECTIONS_DIR.mkdir(parents=True, exist_ok=True)

    # Determine which files to compile
    if args.file:
        target = Path(args.file)
        if not target.is_absolute():
            target = DAILY_DIR / target.name
        if not target.exists():
            target = ROOT_DIR / args.file
        if not target.exists():
            print(f"Error: {args.file} not found")
            sys.exit(1)
        to_compile = [target]
    else:
        all_logs = list_raw_files()
        if args.all:
            to_compile = all_logs
        else:
            to_compile = []
            for log_path in all_logs:
                rel = log_path.name
                prev = state.get("ingested", {}).get(rel, {})
                if not prev or prev.get("hash") != file_hash(log_path):
                    to_compile.append(log_path)

    if not to_compile:
        print("Nothing to compile - all daily logs are up to date.")
        return

    print(f"{'[DRY RUN] ' if args.dry_run else ''}Files to compile ({len(to_compile)}):")
    for f in to_compile:
        print(f"  - {f.name}")

    if args.dry_run:
        return

    total_created = 0
    total_updated = 0

    for i, log_path in enumerate(to_compile, 1):
        print(f"\n[{i}/{len(to_compile)}] Compiling {log_path.name}...")
        created, updated = asyncio.run(compile_daily_log(log_path, state))
        total_created += created
        total_updated += updated
        print(f"  Done. Created: {created}, Updated: {updated}")

    articles = list_wiki_articles()
    print(f"\nCompilation complete.")
    print(f"  Files created: {total_created}")
    print(f"  Files updated: {total_updated}")
    print(f"  Knowledge base: {len(articles)} articles")


if __name__ == "__main__":
    main()
