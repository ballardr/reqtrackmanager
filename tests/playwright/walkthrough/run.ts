/**
 * Module: walkthrough/run
 *
 * Runs the governance tasks (`tests/governanceTasks/tasks.ts`) past a fresh AI session that has no repository context and
 * drives the running application through a browser, then checks each result with the task's machine check.
 *
 * Responsibilities:
 * - builds a disposable organisation per task through the API and gives the session only the sign-in, the person it plays
 *   and the task wording;
 * - records per task the number of browser actions, the session's own report (steps, dead ends, missing knowledge) and the
 *   machine verdict, in `<out>/<task>.json`, with the full transcript in `<out>/<task>.jsonl`;
 * - removes the organisation afterwards.
 *
 * Usage: `node walkthrough/run.ts --out <dir> [--tasks M1,A1] [--parallel 3]` from `tests/playwright`, with the local stack
 * up. Environment: `PLAYWRIGHT_MCP_BIN` names the Playwright MCP executable (default: `npx @playwright/mcp`).
 *
 * Design decisions: the session starts in an empty directory with `--strict-mcp-config` and only the browser tool, so it
 * knows the product only through its screens; it is told nothing about the interface. It is local-only: the base address
 * is the local stack and the accounts are the disposable ones created for the run.
 *
 * Dependencies: the Claude Code command line, the Playwright MCP server, `world.ts` and `tasks.ts`.
 */
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync, createWriteStream } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { request } from "@playwright/test";

import { TASKS, startTask, type Task } from "../tests/governanceTasks/tasks.ts";
import { APP, PASSWORD } from "../tests/governanceTasks/world.ts";

const args = new Map<string, string>();
for (let i = 2; i < process.argv.length; i += 2) args.set(process.argv[i].replace(/^--/, ""), process.argv[i + 1]);
const out = args.get("out");
if (!out) throw new Error("Usage: node walkthrough/run.ts --out <dir> [--tasks M1,A1] [--parallel 3]");
mkdirSync(out, { recursive: true });
const wanted = args.get("tasks")?.split(",");
const parallel = Number(args.get("parallel") ?? 3);
const mcpBin = process.env.PLAYWRIGHT_MCP_BIN;

/** The text given to the session: where to go, who it is, the task and the report format. */
function prompt(task: Task, wording: string, email: string, title: string): string {
  return [
    `You are trying out a web application as someone who has never used it. Open ${APP} in the browser tool and sign in with the email ${email} and the password ${PASSWORD}. You are signed in as ${title}.`,
    "",
    `TASK: ${wording}`,
    task.asks ? `Also: ${task.asks}` : "",
    "",
    "Rules: use only the browser tool and only what the screens show you; do not call any API, read any file or guess hidden addresses. Work as a person would: read the screen, follow what it tells you, and when something stops you, read the message and act on it. Do not give up early, and stop after about 60 browser actions if the task is still not done.",
    "",
    "When you are finished or stuck, reply with a report in exactly this form:",
    "OUTCOME: done | partly | not done",
    "STEPS: a numbered list, one line per thing you did (screen and control)",
    "DEAD ENDS: every place you went that did not help, or a wrong turn, and why you thought it was right",
    "MISSING KNOWLEDGE: every point where you needed to know something the screen did not tell you (name the screen)",
    "ANSWER: your answer to anything the task asked you to say, else 'none'",
  ].filter((line, index, all) => line !== "" || all[index - 1] !== "").join("\n");
}

/** Runs one task end to end and writes its result files. */
async function runTask(task: Task): Promise<void> {
  const ctx = await request.newContext();
  const started = Date.now();
  const { world, state, wording } = await startTask(ctx, task);
  const person = world.people[task.actor];
  const dir = mkdtempSync(join(tmpdir(), `walk-${task.id}-`));
  const config = join(dir, "mcp.json");
  const command = mcpBin ?? "npx";
  const commandArgs = [...(mcpBin ? [] : ["-y", "@playwright/mcp@latest"]), "--headless", "--isolated", "--viewport-size", "1440x900"];
  writeFileSync(config, JSON.stringify({ mcpServers: { browser: { command, args: commandArgs } } }));
  const transcript = createWriteStream(join(out!, `${task.id}.jsonl`));
  let actions = 0;
  let final = "";
  let buffer = "";
  await new Promise<void>((resolve) => {
    const child = spawn(
      "claude",
      ["-p", "--output-format", "stream-json", "--verbose", "--strict-mcp-config", "--mcp-config", config,
        "--allowedTools", "mcp__browser", "--model", "sonnet", "--setting-sources", "", "--max-turns", "120"],
      { cwd: dir, stdio: ["pipe", "pipe", "pipe"] },
    );
    const timer = setTimeout(() => child.kill("SIGKILL"), 20 * 60 * 1000);
    child.stdout.on("data", (chunk: Buffer) => {
      transcript.write(chunk);
      buffer += chunk.toString();
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        try {
          const event = JSON.parse(line);
          if (event.type === "assistant") {
            for (const part of event.message?.content ?? []) if (part.type === "tool_use" && /browser_/.test(part.name) && !/snapshot|screenshot|wait_for|console|network/.test(part.name)) actions += 1;
          }
          if (event.type === "result") final = String(event.result ?? "");
        } catch {
          /* a partial line */
        }
      }
    });
    child.on("close", () => { clearTimeout(timer); resolve(); });
    child.stdin.end(prompt(task, wording, person.email, person.title));
  });
  transcript.end();
  const verdict = await task.verify(world, state, final).catch((error) => ({ ok: false, detail: `verify failed: ${String(error).slice(0, 300)}` }));
  writeFileSync(join(out!, `${task.id}.json`), JSON.stringify({
    id: task.id, group: task.group, title: task.title, actor: task.actor, wording, verdict, actions,
    seconds: Math.round((Date.now() - started) / 1000), report: final,
  }, null, 2));
  console.log(`${task.id} ${verdict.ok ? "PASS" : "FAIL"} (${actions} actions, ${Math.round((Date.now() - started) / 1000)}s): ${verdict.detail}`);
  await world.dispose().catch(() => undefined);
  await ctx.dispose();
}

const queue = TASKS.filter((t) => !wanted || wanted.includes(t.id));
const workers = Array.from({ length: Math.min(parallel, queue.length) }, async () => {
  for (let task = queue.shift(); task; task = queue.shift()) {
    await runTask(task).catch((error) => console.log(`${task.id} ERROR ${String(error).slice(0, 300)}`));
  }
});
await Promise.all(workers);
