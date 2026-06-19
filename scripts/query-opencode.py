"""
Query the knowledge base using index-guided retrieval (no RAG).

The LLM reads the index, picks relevant articles, and synthesizes an answer.
No vector database, no embeddings, no chunking - just structured markdown
and an index the LLM can reason over.

Calls the local LLM (MLX/Qwen) via the OpenAI-compatible API.

Usage:
    uv run scripts/query-opencode.py "How should I handle auth redirects?"
    uv run scripts/query-opencode.py "What patterns do I use for API design?" --file-back

Configuration (environment variables):
    LOCAL_LLM_URL       - LLM server endpoint (default: http://localhost:1234/v1)
    LOCAL_LLM_MODEL     - Model name (default: qwen/qwen3.6-35b-a3b)
    QUERY_TIMEOUT       - Response timeout in seconds (default: 300)
    QUERY_MAX_TOKENS    - Max output tokens (default: 4096)
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from config import (
    LOCAL_LLM_MODEL,
    LOCAL_LLM_URL,
    QA_DIR,
    now_iso,
)
from utils import (
    load_state,
    read_all_wiki_content,
    save_state,
    slugify,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
QUERY_TIMEOUT = int(os.environ.get("QUERY_TIMEOUT", "300"))
QUERY_MAX_TOKENS = int(os.environ.get("QUERY_MAX_TOKENS", "4096"))


async def run_query(question: str, file_back: bool = False) -> str:
    """Query the knowledge base and optionally file the answer back."""
    wiki_content = read_all_wiki_content()

    timestamp = now_iso()
    ts_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    file_back_instructions = ""
    if file_back:
        file_back_instructions = f"""

## File Back Instructions

After answering, do the following:

1. Create a Q&A article at {QA_DIR}/ with the filename being a slugified version
   of the question (e.g., knowledge/qa/how-to-handle-auth-redirects.md)
2. Use the Q&A article format from the schema (frontmatter with title, question,
   consulted articles, filed date)
3. Update {ROOT_DIR / 'knowledge' / 'index.md'} with a new row for this Q&A article
4. Append to {ROOT_DIR / 'knowledge' / 'log.md'}:
   ## [{timestamp}] query (filed) | question summary
   - Question: {question}
   - Consulted: [[list of articles read]]
   - Filed to: [[qa/article-name]]

Use the FILE/ENDFILE output protocol for all file operations:

FILE: knowledge/qa/slugified-question.md
---
(article content)
ENDFILE

FILE: knowledge/index.md
---
(index with new entry)
ENDFILE

FILE: knowledge/log.md
---
(existing log with new entry)
ENDFILE

Do NOT wrap FILE/ENDFILE blocks in markdown code blocks."""

    prompt = f"""You are a knowledge base query engine. Answer the user's question by
consulting the knowledge base below.

## How to Answer

1. Read the INDEX section first - it lists every article with a one-line summary
2. Identify 3-10 articles that are relevant to the question
3. Read those articles carefully (they're included below)
4. Synthesize a clear, thorough answer
5. Cite your sources using [[wikilinks]] (e.g., [[concepts/supabase-auth]])
6. If the knowledge base doesn't contain relevant information, say so honestly

## Knowledge Base

{wiki_content}

## Question

{question}
{file_back_instructions}"""

    answer = ""

    try:
        async with httpx.AsyncClient(timeout=300) as client:
            resp = await client.post(
                f"{LOCAL_LLM_URL}/chat/completions",
                json={
                    "model": LOCAL_LLM_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": QUERY_MAX_TOKENS,
                    "temperature": 0.3,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            answer = data["choices"][0]["message"]["content"]
    except Exception as e:
        answer = f"Error querying knowledge base: {e}"

    # Update state
    state = load_state()
    state["query_count"] = state.get("query_count", 0) + 1
    state["total_cost"] = state.get("total_cost", 0.0)
    save_state(state)

    return answer


def main():
    parser = argparse.ArgumentParser(description="Query the personal knowledge base")
    parser.add_argument("question", help="The question to ask")
    parser.add_argument(
        "--file-back",
        action="store_true",
        help="File the answer back into the knowledge base as a Q&A article",
    )
    args = parser.parse_args()

    print(f"Question: {args.question}")
    print(f"File back: {'yes' if args.file_back else 'no'}")
    print("-" * 60)

    answer = asyncio.run(run_query(args.question, file_back=args.file_back))
    print(answer)

    if args.file_back:
        print("\n" + "-" * 60)
        qa_count = len(list(QA_DIR.glob("*.md"))) if QA_DIR.exists() else 0
        print(f"Answer filed to knowledge/qa/ ({qa_count} Q&A articles total)")


if __name__ == "__main__":
    main()
