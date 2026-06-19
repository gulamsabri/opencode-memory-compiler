/**
 * Memory compiler plugin for OpenCode.
 *
 * Subscribes to SSE events (session.idle, session.compacted), exports
 * conversation data via the OpenCode SDK, and spawns a background flush
 * process that extracts knowledge into daily logs.
 *
 * This is a general-purpose plugin — install once globally, works in any project.
 *
 * Configuration (environment variables):
 *   MEMORY_DAILY_DIR          - Where context files are written (default: ./daily)
 *   MEMORY_FLUSH_SCRIPT       - Path to flush script (default: ./scripts/flush-opencode.py)
 *   MEMORY_MIN_TURNS          - Minimum turns before flushing (default: 2)
 *   MEMORY_MAX_TURNS          - Max turns to extract (default: 30)
 *   MEMORY_MAX_CONTEXT_CHARS  - Max chars to extract (default: 15000)
 *
 * Installed globally at: ~/.opencode/plugins/memory.ts
 * Resolves scripts relative to the project root (directory containing .opencode/).
 */

import type { Plugin, PluginInput, Hooks } from "@opencode-ai/plugin";

// ── Configuration (env vars with defaults) ─────────────────────────────

const DAILY_DIR = process.env.MEMORY_DAILY_DIR || "./daily";
const FLUSH_SCRIPT = process.env.MEMORY_FLUSH_SCRIPT || "./scripts/flush-opencode.py";
const MAX_TURNS = parseInt(process.env.MEMORY_MAX_TURNS || "30", 10);
const MAX_CONTEXT_CHARS = parseInt(process.env.MEMORY_MAX_CONTEXT_CHARS || "15000", 10);
const MIN_TURNS_TO_FLUSH = parseInt(process.env.MEMORY_MIN_TURNS || "2", 10);

// ── Conversation extraction ────────────────────────────────────────────

/**
 * Extracts the last N turns from session messages as readable text.
 * Caps at MAX_CONTEXT_CHARS to fit in the LLM's context window.
 */
function extractConversation(messages: Array<{ info: any; parts: any[] }>): string {
  const turns = messages
    .filter((m) => {
      const role = m.info?.role;
      return role === "user" || role === "assistant";
    })
    .slice(-MAX_TURNS)
    .map((m) => {
      const role = m.info?.role;
      const label = role === "user" ? "User" : "Assistant";
      const textParts = (m.parts || [])
        .filter((p: any) => p.type === "text")
        .map((p: any) => p.text || "");
      const text = textParts.join("\n").trim();
      if (!text) return "";
      return `**${label}:** ${text}\n`;
    })
    .filter(Boolean)
    .join("");

  // Truncate at a turn boundary to avoid cutting mid-message
  if (text.length > MAX_CONTEXT_CHARS) {
    const boundary = text.lastIndexOf("\n**");
    return boundary > 0 ? text.slice(boundary + 1) : text.slice(-MAX_CONTEXT_CHARS);
  }

  return text;
}

// ── Flush spawner ──────────────────────────────────────────────────────

/**
 * Writes conversation context to a temp file and spawns the flush script
 * as a detached background process.
 */
function spawnFlush(context: string, sessionID: string, dailyDir: string): void {
  const timestamp = new Date().toISOString().replace(/[:.]/g, "").slice(0, 14);
  const contextFile = `${dailyDir}/flush-${sessionID}-${timestamp}.md`;

  const fs = require("fs");
  fs.writeFileSync(contextFile, context, "utf-8");

  const { spawn } = require("child_process");

  const cmd = ["uv", "run", "python", FLUSH_SCRIPT, contextFile, sessionID, dailyDir];

  const child = spawn(cmd[0], cmd.slice(1), {
    detached: true,
    stdio: ["ignore", "ignore", "ignore"],
  });

  child.unref();
  console.log(`[memory] Spawned flush for session ${sessionID} (${context.length} chars)`);
}

// ── Plugin entry point ────────────────────────────────────────────────

export default (async (input: PluginInput): Promise<Hooks> => {
  const { client, directory } = input;
  const dailyDir = `${directory}/${DAILY_DIR}`;

  // Ensure daily directory exists
  const fs = require("fs");
  fs.mkdirSync(dailyDir, { recursive: true });

  console.log(`[memory] Plugin active — watching for session.idle and session.compacted`);
  console.log(`[memory] Daily dir: ${dailyDir}`);
  console.log(`[memory] Min turns: ${MIN_TURNS}, Max turns: ${MAX_TURNS}`);

  // Subscribe to SSE events (runs indefinitely in background)
  try {
    const eventStream = await client.event.subscribe();

    for await (const event of eventStream) {
      const payload = event.payload;
      if (!payload) continue;

      const eventType = (payload as any).type;
      const sessionID = (payload as any).properties?.sessionID || (payload as any).info?.id;

      if (!sessionID) continue;

      // Handle session.idle — user has been inactive
      if (eventType === "session.idle") {
        try {
          const messages = await client.session.messages({ id: sessionID });
          const context = extractConversation(messages);
          if (!context.trim()) continue;

          const turnCount = messages.filter(
            (m) => m.info?.role === "user" || m.info?.role === "assistant"
          ).length;

          if (turnCount < MIN_TURNS_TO_FLUSH) continue;

          spawnFlush(context, sessionID, dailyDir);
        } catch (e) {
          console.error(`[memory] Error exporting session ${sessionID}:`, e);
        }
      }

      // Handle session.compacted — context window filling up, save before loss
      if (eventType === "session.compacted") {
        try {
          const messages = await client.session.messages({ id: sessionID });
          const context = extractConversation(messages);
          if (!context.trim()) continue;

          const turnCount = messages.filter(
            (m) => m.info?.role === "user" || m.info?.role === "assistant"
          ).length;

          if (turnCount < MIN_TURNS_TO_FLUSH) continue;

          spawnFlush(context, sessionID, dailyDir);
        } catch (e) {
          console.error(`[memory] Error exporting session ${sessionID}:`, e);
        }
      }
    }
  } catch (e) {
    console.error("[memory] Failed to subscribe to events:", e);
  }

  return {};
}) satisfies Plugin;
