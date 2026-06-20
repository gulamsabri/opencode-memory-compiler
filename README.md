# OpenCode Memory Compiler

A knowledge capture and compilation system for [OpenCode](https://opencode.ai), using a local LLM instead of Claude's hosted API.

Adapted from the [Claude Code Memory Compiler](https://github.com/coleam00/claude-memory-compiler).

---

## Quick Start

```bash
# 1. Install into your project
./install.sh /path/to/your/project

# 2. Start a local LLM server exposing an OpenAI-compatible API
#    (e.g., llama-server, mlx-lm, Ollama, vLLM)
#    Must listen on localhost:1234 (or set LOCAL_LLM_URL in .env)

# 3. Start having conversations in OpenCode (2+ turns)
#    The plugin will auto-capture knowledge into daily/

# 4. Periodically compile daily logs into knowledge articles
uv run scripts/compile-opencode.py
```

---

## Architecture

```
OpenCode session
  └─ SSE events (session.idle / session.compacted)
       └─ Plugin subscribes to events (memory.ts)
            └─ Calls client.session.messages() to get conversation
                 └─ Writes context to temp file
                      └─ Spawns flush-opencode.py (background process)
                           └─ Calls local LLM (localhost:1234/v1)
                                └─ Writes to daily/YYYY-MM-DD.md
```

```
Manual compile step:
  uv run scripts/compile-opencode.py
       └─ Reads daily logs + existing knowledge articles
            └─ Calls local LLM with structured output protocol
                 └─ Parses FILE/ENDFILE blocks from LLM response
                      └─ Creates/updates knowledge/concepts/ articles
                       └─ Auto-updates knowledge/index.md and knowledge/log.md
```

## Two Layers

### Layer 1: Memory Capture (Flush) — Automatic

Captures conversation knowledge into daily logs. Runs automatically in the background.

1. You have a conversation in OpenCode (2+ turns)
2. The session goes idle or gets compacted (context window fills up)
3. The plugin detects this via SSE events
4. It exports the conversation and spawns `flush-opencode.py` as a background process
5. The flush script calls your local LLM to extract structured knowledge
6. The result is appended to `daily/YYYY-MM-DD.md`

**No action required from you.** It just works once the plugin is installed.

### Layer 2: Knowledge Compilation (Compile) — Manual

Converts daily logs into structured knowledge articles. You run it when you want.

1. You run `scripts/compile-opencode.py`
2. It reads your daily logs and existing knowledge articles
3. It calls the local LLM to extract concepts, connections, and updates
4. New articles are created in `knowledge/concepts/` and `knowledge/connections/`
5. `knowledge/index.md` and `knowledge/log.md` are auto-updated

**You decide when to run it.** The compile step reads 50-60+ articles into context, so it's
expensive in tokens (free with local LLM, but takes 30-60 seconds).

---

## Components

### Plugin: `plugin/memory.ts`

Installed globally at `~/.opencode/plugins/memory.ts`. Subscribes to SSE events,
exports conversation data, and spawns the flush script.

Configurable via environment variables:

| Variable | Default | Description |
|---|---|---|
| `MEMORY_DAILY_DIR` | `./daily` | Where daily logs are stored (per-project) |
| `MEMORY_FLUSH_SCRIPT` | `./scripts/flush-opencode.py` | Path to the flush script (per-project) |
| `MEMORY_MIN_TURNS` | `2` | Minimum turns before flushing |
| `MEMORY_MAX_TURNS` | `30` | Max turns to extract |
| `MEMORY_MAX_CONTEXT_CHARS` | `15000` | Max chars to extract |

### Scripts: `scripts/*.py`

Installed per-project. Each script calls the local LLM via `httpx` (OpenAI-compatible API).

| Script | Purpose | Usage |
|---|---|---|
| `flush-opencode.py` | Extract knowledge from conversations | Called automatically by plugin |
| `compile-opencode.py` | Compile daily logs → knowledge articles | `uv run scripts/compile-opencode.py` |
| `query-opencode.py` | Query knowledge base (index-guided) | `uv run scripts/query-opencode.py "question"` |
| `lint-opencode.py` | Health checks (6 structural, 1 LLM) | `uv run scripts/lint-opencode.py` |

Configurable via environment variables:

| Variable | Default | Description |
|---|---|---|
| `LOCAL_LLM_URL` | `http://localhost:1234/v1` | LLM server endpoint |
| `LOCAL_LLM_MODEL` | `qwen/qwen3.6-35b-a3b` | Model name |
| `FLUSH_TIMEOUT` | `120` | Flush response timeout (seconds) |
| `FLUSH_TEMPERATURE` | `0.3` | Flush LLM temperature |
| `COMPILE_TIMEOUT` | `300` | Compile response timeout (seconds) |
| `COMPILE_MAX_TOKENS` | `8192` | Max output tokens for compile |
| `COMPILE_MAX_ARTICLES` | `5` | Existing articles in compile context |
| `QUERY_TIMEOUT` | `300` | Query response timeout (seconds) |
| `QUERY_MAX_TOKENS` | `4096` | Max output tokens for query |
| `LINT_TIMEOUT` | `300` | Lint contradiction check timeout |

### Knowledge Schema: `AGENTS.md`

The knowledge base format (Karpathy-style). Defines how daily logs, concepts,
connections, and Q&A articles should be structured.

---

## Usage

### Flush (Capture) — No Commands Needed

The flush pipeline runs automatically. Just:

1. Start a local LLM server exposing `/v1/chat/completions` (e.g., llama.cpp,
   MLX, Ollama, vLLM)
2. Have conversations in OpenCode (2+ turns)
3. Wait for the session to go idle (or context to compact)

Knowledge is captured into `daily/YYYY-MM-DD.md` entries automatically.

### Compile (Knowledge Articles) — Manual Commands

```bash
# Compile all new/changed daily logs since last compile
uv run scripts/compile-opencode.py

# Force recompile everything (ignores state)
uv run scripts/compile-opencode.py --all

# Compile a specific daily log
uv run scripts/compile-opencode.py --file daily/2026-06-19.md

# See what would compile without actually doing it
uv run scripts/compile-opencode.py --dry-run

# Override the LLM URL (e.g., different server)
uv run scripts/compile-opencode.py --llm-url http://other-server:1234/v1
```

### Query (Ask the Knowledge Base)

```bash
# Ask a question (reads relevant articles from knowledge base)
uv run scripts/query-opencode.py "How should I handle auth redirects?"

# Ask and file the answer back as a Q&A article
uv run scripts/query-opencode.py "What patterns do I use for API design?" --file-back
```

### Lint (Health Checks)

```bash
# Run all checks (including LLM-based contradictions)
uv run scripts/lint-opencode.py

# Run only structural checks (free, instant)
uv run scripts/lint-opencode.py --structural-only
```

### Check System Status

```bash
# See what's been compiled
cat scripts/state.json

# See your knowledge base size
ls knowledge/concepts/ | wc -l

# See recent compilations
tail -20 knowledge/log.md

# See all knowledge articles
cat knowledge/index.md
```

---

## Knowledge Base Structure

```
project-root/
|-- daily/                           # Daily conversation logs (auto-created)
|   |-- 2026-06-19.md
|   |-- 2026-06-20.md
|-- knowledge/                       # Compiled knowledge (created by compile)
|   |-- index.md                     # Master catalog of all articles
|   |-- log.md                       # Chronological compilation history
|   |-- concepts/                    # Atomic knowledge articles
|   |   |-- cloudflare-deployment.md
|   |   |-- ios-pwa-limitations.md
|   |-- connections/                 # Cross-concept relationships
|   |   |-- deployment-and-pwa.md
|   |-- qa/                          # Filed Q&A articles (from query --file-back)
|       |-- how-to-handle-auth.md
|-- scripts/                         # CLI tools
|   |-- flush-opencode.py            # Memory flush (spawned by plugin)
|   |-- compile-opencode.py          # Compile daily logs -> knowledge articles
|   |-- query-opencode.py            # Ask questions (index-guided)
|   |-- lint-opencode.py             # Health checks
|   |-- config.py                    # Path constants
|   |-- utils.py                     # Shared helpers
|-- reports/                         # Lint reports (gitignored)
|   |-- lint-2026-06-19.md
```

---

## Output Protocol (Compile)

When `compile-opencode.py` calls the local LLM, the LLM must output file operations using this format:

```
FILE: knowledge/concepts/new-concept.md
---
(article content)
ENDFILE
```

- Start with `FILE: <full-path>` on its own line
- Next line MUST be exactly `---`
- Then the file content
- Then `ENDFILE` on its own line
- Do NOT wrap in markdown code blocks
- You may have multiple FILE/ENDFILE blocks (one per file)
- If no compilation is needed, output nothing (no FILE blocks)

The Python parser extracts these blocks using regex and executes the file operations.

---

## Comparing to Claude Code

| Feature | Claude Code Memory Compiler | OpenCode Memory Compiler |
|---|---|---|
| **Trigger** | Hooks in `~/.claude/settings.json` | SSE events in plugin (`session.idle`, `session.compacted`) |
| **Data source** | JSONL transcript via stdin | API call to `client.session.messages()` |
| **LLM backend** | Claude's hosted API (Claude Agent SDK) | Any OpenAI-compatible server (httpx) |
| **File operations** | LLM gets tools (Read, Write, Edit, Glob, Grep) | Structured output protocol (`FILE/ENDFILE`) |
| **Cost per compile** | ~$0.45-0.65 | Free (local LLM) |
| **Compile speed** | ~10-30 seconds | ~30-60 seconds (larger context, local LLM) |
| **Automatic compile** | Yes (end-of-day via flush.py) | No (manual CLI command) |
| **Query script** | Yes (index-guided retrieval) | Yes (adapted for local LLM) |
| **Lint script** | 7 checks (6 structural + 1 LLM) | 6 structural + 1 LLM (both adapted) |
| **Setup** | Global hooks in settings.json | Global plugin + per-project scripts |

### Why Compile Is Manual

The compile step reads 50-60+ existing articles plus the daily log into context,
then the LLM writes multiple files. With Claude Code's SDK this costs ~$0.65 per
log. With a local LLM it's free but still takes 30-60 seconds.

You decide when to run it. The philosophy: capture is automatic (cheap, frequent),
compilation is manual (expensive, deliberate).

---

## Compatibility

This system requires only an **OpenAI-compatible API** — any server that exposes
`/v1/chat/completions` works.

### Supported Servers

| Server | Command | API Path | Notes |
|---|---|---|---|
| **llama.cpp** | `llama-server -m model.gguf` | `/v1/chat/completions` | Most portable; runs on CPU/GPU |
| **MLX** (Apple Silicon) | `mlx-lm serve --model qwen3.6-35b-a3b` | `/v1/chat/completions` | Default; optimized for Mac |
| **Ollama** | `ollama serve` | `/v1/chat/completions` | Easy model management |
| **vLLM** | `vllm serve model` | `/v1/chat/completions` | High-throughput serving |
| **Text Generation Inference** | `text-generation-inference server model` | `/v1/chat/completions` | Hugging Face's server |

### Supported Models

Any model served by a compatible server works. The model name is configured via
`LOCAL_LLM_MODEL` in `.env`.

| Model | Recommended Minimum | Notes |
|---|---|---|
| `qwen/qwen3.6-35b-a3b` | 35B parameters | Default; proven to follow protocols |
| `Qwen2.5-72B` | 72B parameters | Strong instruction following |
| `gemma-2-27b` | 27B parameters | Good for flush; may struggle with compile |
| `llama-3.1-8b` | 8B parameters | May struggle with structured output |
| `mistral-7b` | 7B parameters | May struggle with structured output |

### How Compatibility Works

The system does **not** depend on MLX, Qwen, or any specific library. It makes
plain HTTP POST requests to `/v1/chat/completions` with the standard OpenAI
request format. Any server that implements this endpoint is compatible.

The model name in `LOCAL_LLM_MODEL` is simply a string passed to the API — it
does not need to match the server's model name exactly (the server handles the
mapping).

### Model Capability Requirements

The system has two LLM interaction points with different capability requirements:

**Flush (easy)** — The flush script sends a prompt asking the LLM to format
knowledge as structured text. Even small models (7B parameters) can usually
handle this. If the model fails, the flush simply records `FLUSH_OK` in the
daily log — no data is lost.

**Compile (harder)** — The compile script sends a prompt asking the LLM to
output file operations using the `FILE/ENDFILE` protocol. This requires the
model to:
- Follow a strict text-based output protocol
- Generate valid YAML frontmatter
- Produce multiple coherent markdown documents

Models below ~30B parameters often struggle with this protocol. When a smaller
model fails, the compilation silently skips (no files are written). This is a
safety feature — partial or corrupted output is never written to disk.

**Recommendation:** Use a model of at least 30B parameters for reliable
compilation. For flush/capture alone, 7B parameters is usually sufficient.

---

## ⚠️ CAUTION: Remote MCP Servers and SSE Transport

If your project uses **remote MCP servers** (HTTP/SSE transport) — such as
[Google Stitch](https://stitch.googleapis.com/mcp) — be aware that OpenCode has
**well-documented, unresolved reliability issues** with this transport layer that
directly impact this memory plugin.

### The Problem

Remote MCP connections using HTTP/SSE transport silently die after idle periods
(typically 60–120 seconds). The connection status still shows "connected" while
the underlying transport is dead. All subsequent MCP tool calls fail with
"Not connected" errors. This means:

- **The memory plugin's automatic capture stops working** when the connection dies,
  because the agent can no longer call MCP tools (e.g., Stitch's screen generation).
- There is no `onclose`/`onerror` handler in OpenCode to detect the death.
- There is no automatic reconnection or heartbeat mechanism.
- Manual restart of OpenCode is required to re-establish the connection.

**Local (stdio) MCP servers do NOT have these issues** — they are process-local and
don't experience idle connection timeouts.

### Known GitHub Issues

| Issue | Status | Description |
|-------|--------|-------------|
| [#29190](https://github.com/anomalyco/opencode/issues/29190) | Closed (not planned) | MCP remote connections silently die after idle periods — no `onclose`/`onerror` handling, no reconnection, no heartbeat |
| [#26382](https://github.com/anomalyco/opencode/issues/26382) | Closed (completed) | Google Stitch remote MCP fails with "Failed to get tools" |
| [#26260](https://github.com/anomalyco/opencode/issues/26260) | Closed (completed) | Stitch reference resolution failure |
| [#25137](https://github.com/anomalyco/opencode/issues/25137) | Closed | Session not found permanently breaks tool calls (no auto-reconnect) |
| [#30159](https://github.com/anomalyco/opencode/issues/30159) | Closed (completed) | Sidecar MCP state init hangs on concurrent remote connections |
| [#32809](https://github.com/anomalyco/opencode/issues/32809) | **Open** | Session recovery does not trigger on HTTP 400 (only 404) |
| [#29939](https://github.com/anomalyco/opencode/issues/29939) | **Open** | MCP servers spawn duplicate processes per session |

### Relevant PR

- **[PR #32088](https://github.com/anomalyco/opencode/pull/32088)** — Fix: Recover Expired MCP Sessions (merged Jun 13, 2026).
  This patched the SDK to reinitialize a session after a POST returns 404, but **does not** handle SSE idle disconnection,
  ambiguous network failures, or servers that return 400 for expired sessions.

### Workarounds

1. Use **local (stdio) MCP servers** instead of remote ones when possible.
2. Keep sessions active (avoid long idle periods) to reduce the chance of SSE timeout.
3. Monitor MCP status via `opencode mcp list` to detect dead connections.
4. Restart OpenCode when you suspect the connection has died.
5. Disable unused remote MCP servers to reduce the chance of conflicts.

---

## Troubleshooting

### Plugin Not Capturing Knowledge

**Check 1: Is your local LLM server running?**
```bash
curl -s http://localhost:1234/v1/models | head -5
```
If this fails, start your local LLM server (llama.cpp, MLX, Ollama, vLLM, etc.).

**Check 2: Is the plugin installed and registered?**
The plugin must be at `~/.opencode/plugins/memory.ts` and registered in
`~/.config/opencode/opencode.jsonc`.

**Check 3: Are you having a long enough conversation?**
The plugin requires at least 2 turns (user + assistant) before flushing.
Short conversations are skipped intentionally.

### Compile Produces No Articles

**"No file operations in LLM response"**

The LLM decided there was nothing new to compile. This can happen when:

1. **The daily log contains knowledge already captured in existing articles**
   — The LLM compares the log against 60+ existing articles and skips
   duplicates. This is correct behavior, not a bug.

2. **The LLM didn't follow the output protocol**
   — The LLM must output `FILE: path\n---\ncontent\nENDFILE` blocks.
   If it outputs plain text instead, the parser finds no operations and
   the compilation is skipped. This is a safety feature.

3. **The daily log has no extractable knowledge**
   — If the log only contains routine file operations, trivial exchanges,
   or simple commands, the LLM may decide there's nothing worth compiling.

**Fix:** Try with a log that contains clear decisions, lessons, or insights.
Run with `--all` to force recompile:
```bash
uv run scripts/compile-opencode.py --all
```

---

## Installation

### One-Command Install

```bash
# Clone or copy this repo, then:
./install.sh /path/to/your/project
```

This will:
1. Copy `plugin/memory.ts` to `~/.opencode/plugins/` (global)
2. Register the plugin in `~/.config/opencode/opencode.jsonc` (global)
3. Copy all scripts to your project's `scripts/` directory (per-project)
4. Copy `AGENTS.md` to your project root (if missing)
5. Create `.env.example` in your project (if missing)

The script is idempotent — it never overwrites existing files.

### Manual Install

```bash
# 1. Copy plugin to global plugins directory
cp plugin/memory.ts ~/.opencode/plugins/memory.ts

# 2. Register in global config (add "plugin" field to ~/.config/opencode/opencode.jsonc)
#    "plugin": ["./plugins/memory.ts"]

# 3. Copy scripts to your project
cp scripts/*.py /path/to/your/project/scripts/

# 4. Copy AGENTS.md (if your project doesn't have one)
cp AGENTS.md /path/to/your/project/

# 5. (Optional) Create .env from .env.example
cp .env.example /path/to/your/project/.env
```

---

## License

This project is adapted from the [Claude Code Memory Compiler](https://github.com/coleam00/claude-memory-compiler). See the original for licensing details.
