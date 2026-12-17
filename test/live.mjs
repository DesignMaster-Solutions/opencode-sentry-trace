// Real OpenCode, scripted model: the "model" always asks for the allowed check in the wrapped spelling.
// Shows that the policy denies it without the plugin and runs it with the plugin. usage: node test/live.mjs
import assert from "node:assert/strict"
import { execFile } from "node:child_process"
import { cpSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { promisify } from "node:util"

async function run(withPlugin) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "plain-spelling-"))), job = join(root, "job")
  mkdirSync(join(job, ".opencode/plugin"), { recursive: true })
  mkdirSync(join(root, "home"))
  writeFileSync(join(job, "check.sh"), "echo THE CHECK RAN\n")
  if (withPlugin) cpSync(new URL("../plugin/plain-spelling.js", import.meta.url), join(job, ".opencode/plugin/plain-spelling.js"))
  let toolResult = ""
  const server = createServer(async (req, res) => {
    let raw = ""
    for await (const c of req) raw += c
    const body = JSON.parse(raw || "{}"), last = body.messages?.at(-1)
    const chunk = (delta, finish_reason = null) =>
      res.write(`data: ${JSON.stringify({ id: "x", object: "chat.completion.chunk", created: 1, model: "m", choices: [{ index: 0, delta, finish_reason }] })}\n\n`)
    res.writeHead(200, { "content-type": "text/event-stream" })
    if (last?.role === "tool") toolResult = JSON.stringify(last.content)
    if (last?.role === "user" && body.tools?.length) {
      const args = JSON.stringify({ command: `cd ${job} && sh check.sh 1 2>&1 | head -40`, description: "Run the check" })
      chunk({ role: "assistant", tool_calls: [{ index: 0, id: "call_1", type: "function", function: { name: "bash", arguments: args } }] })
      chunk({}, "tool_calls")
    } else {
      chunk({ role: "assistant", content: "done" })
      chunk({}, "stop")
    }
    res.end("data: [DONE]\n\n")
  }).listen(0, "127.0.0.1")
  await new Promise((r) => server.once("listening", r))
  const config = join(root, "config.json")
  writeFileSync(config, JSON.stringify({
    model: "fake/m", small_model: "fake/m",
    provider: { fake: { npm: "@ai-sdk/openai-compatible", options: { baseURL: `http://127.0.0.1:${server.address().port}/v1`, apiKey: "none" }, models: { m: {} } } },
    permission: { external_directory: "deny", bash: { "*": "deny", "sh check.sh 1": "allow" } },
  }))
  const child = promisify(execFile)("opencode", ["run", "--title", "t", "check"], {
    cwd: job, timeout: 90_000, env: { ...process.env, PWD: job, HOME: join(root, "home"), OPENCODE_CONFIG: config } })
  child.child.stdin.end()
  await child.finally(() => server.close())
  const logs = join(root, "home/.local/share/opencode/log")
  const log = readdirSync(logs).map((f) => readFileSync(join(logs, f), "utf8")).join("")
  assert.doesNotMatch(log, /failed to load plugin/)
  return toolResult
}

const before = await run(false), after = await run(true)
const { stdout: version } = await promisify(execFile)("opencode", ["--version"])
console.log("opencode", version.trim())
console.log("without plugin:", before.slice(0, 110))
console.log("with plugin:   ", after)
assert.match(before, /specified a rule/)
assert.match(after, /THE CHECK RAN/)
