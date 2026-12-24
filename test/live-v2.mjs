// Real OpenCode V2, scripted model: which spellings of an allowed command does the policy run, without and with the plugin?
// usage: npm i @opencode/cli somewhere, then: node test/live-v2.mjs <path to its opencode binary>
import assert from "node:assert/strict"
import { execFile } from "node:child_process"
import { cpSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { promisify } from "node:util"
import { PlainSpelling } from "../plugin/plain-spelling.js"

const bin = process.argv[2] ?? "opencode"
const exec = promisify(execFile)

/** One session: the model asks for `spelling`, gets the answer, stops. Returns what the model was told. */
async function ask(spelling, allow, withPlugin) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "plain-v2-"))), job = join(root, "job"), home = join(root, "home")
  mkdirSync(job), mkdirSync(home)
  writeFileSync(join(job, "check.sh"), "echo THE CHECK RAN\n")
  if (withPlugin) {
    mkdirSync(join(job, ".opencode/plugins"), { recursive: true })
    cpSync(new URL("../plugin/plain-spelling.js", import.meta.url), join(job, ".opencode/plugins/plain-spelling.js"))
  }
  let told = "", tools = []
  const server = createServer(async (req, res) => {
    let raw = ""
    for await (const c of req) raw += c
    const body = JSON.parse(raw || "{}"), last = body.messages?.at(-1)
    const chunk = (delta, finish_reason = null) =>
      res.write(`data: ${JSON.stringify({ id: "x", object: "chat.completion.chunk", created: 1, model: "m", choices: [{ index: 0, delta, finish_reason }] })}\n\n`)
    res.writeHead(200, { "content-type": "text/event-stream" })
    if (last?.role === "tool") told = JSON.stringify(last.content)
    if (last?.role === "user" && body.tools?.length) {
      tools = body.tools.map((t) => t.function.name)
      const args = JSON.stringify({ command: spelling.replaceAll("$JOB", job), description: "Run the check" })
      chunk({ role: "assistant", tool_calls: [{ index: 0, id: "call_1", type: "function", function: { name: "shell", arguments: args } }] })
      chunk({}, "tool_calls")
    } else {
      chunk({ role: "assistant", content: "done" })
      chunk({}, "stop")
    }
    res.end("data: [DONE]\n\n")
  }).listen(0, "127.0.0.1")
  await new Promise((r) => server.once("listening", r))
  const rule = (action, resource, effect) => ({ action, resource, effect })
  writeFileSync(join(job, "opencode.json"), JSON.stringify({
    model: "fake/m",
    providers: { fake: { package: "@opencode/ai/providers/openai-compatible", settings: { baseURL: `http://127.0.0.1:${server.address().port}/v1`, apiKey: "none" }, models: { m: {} } } },
    permissions: [rule("external_directory", "*", "deny"), rule("shell", "*", "deny"), ...allow.map((r) => rule("shell", r, "allow"))],
  }))
  const env = { PATH: process.env.PATH, PWD: job, HOME: home, TMPDIR: process.env.TMPDIR ?? "/tmp" }
  const child = exec(bin, ["run", "--standalone", "--model", "fake/m", "--title", "t", "check"], { cwd: job, timeout: 90_000, env })
  child.child.stdin.end()
  const out = await child.catch((e) => e).finally(() => { server.closeAllConnections(); server.close() })
  assert.ok(told, `the tool was never answered; tools offered: ${tools}; ${out.stderr ?? out}`)
  return told
}

console.log((await exec(bin, ["--version"])).stdout.trim())
// [spelling, extra allow rules, runs without the plugin, runs with it]
const cases = [
  ["sh check.sh 1", [], true, true],
  ["cd $JOB && sh check.sh 1", [], true, true],
  ["sh check.sh 1 2>&1", [], false, true],
  ["sh check.sh 1 | head -40", [], false, true],
  ["sh check.sh 1 | head -40", ["head *"], true, true],
  ["cd $JOB && sh check.sh 1 2>&1 | head -40", [], false, true],
  ["cd $JOB && sh check.sh 1 2>&1 | head -40", ["head *"], false, true],
  ["sh check.sh 1; rm -rf .", [], false, false],
]
for (const [spelling, extra, bare, fixed] of cases) {
  const told = await Promise.all([false, true].map((plugin) => ask(spelling, ["sh check.sh 1", ...extra], plugin)))
  const ran = told.map((t) => /THE CHECK RAN/.test(t))
  console.log(ran.map((r) => (r ? "ran   " : "denied")).join(" -> "), "|", spelling, extra.length ? `(also allowed: ${extra})` : "")
  for (const t of told) if (!/THE CHECK RAN/.test(t)) assert.match(t, /permission.rejected/)
  assert.deepEqual(ran, [bare, fixed], told.join("\n"))
}

// The route the maintainers suggest in #72169: no plugin, spell the redirect out in the policy.
const redirect = (allow) => [...allow, ...allow.map((r) => `${r} 2>&1`)]
const pipes = (allow) => [...redirect(allow), "head *", "tail *", "echo *"]
{
  // `head *` is there for the pipe, but it is a rule like any other: the agent can now read a file with it
  const ran = await Promise.all([redirect, pipes].map(async (f) => /THE CHECK RAN/.test(await ask("head -5 check.sh", f(["sh check.sh 1"]), false))))
  console.log("head -5 check.sh:", ran.map((r) => (r ? "ran" : "denied")).join(" -> "), "(redirect rule -> redirect and pipe rules)")
  assert.deepEqual(ran, [false, true])
}

// The real denials the plugin rescues on V1: how many does V2 still deny on its own, with the plugin, and with explicit rules?
const { literals, plain } = PlainSpelling
const rescued = new Map()
for (const r of JSON.parse(readFileSync(new URL("../data/denied.json", import.meta.url)))) {
  if (!plain(r.command, literals(r.policy), "/job")) continue
  const allow = Object.entries(r.policy).filter(([, v]) => v === "allow").map(([k]) => k)
  const seen = rescued.get(r.command) ?? { n: 0, tokens: 0, allow }
  seen.n++, (seen.tokens += r.input_tokens), rescued.set(r.command, seen)
}
const total = { calls: 0, deniedBare: 0, tokensBare: 0, deniedWithPlugin: 0, deniedWithRedirectRule: 0, deniedWithPipeRules: 0 }
for (const [command, { n, tokens, allow }] of rescued) {
  const spelling = command.replaceAll("/job", "$JOB")
  const told = await Promise.all([ask(spelling, allow, false), ask(spelling, allow, true), ask(spelling, redirect(allow), false), ask(spelling, pipes(allow), false)])
  const [bare, fixed, one, all] = told.map((t) => /permission.rejected/.test(t))
  console.log([bare, fixed, one, all].map((d) => (d ? "denied" : "ran   ")).join(" "), "|", n, "x", spelling)
  total.calls += n
  if (bare) (total.deniedBare += n), (total.tokensBare += tokens)
  if (fixed) total.deniedWithPlugin += n
  if (one) total.deniedWithRedirectRule += n
  if (all) total.deniedWithPipeRules += n
}
console.log(total)
assert.equal(total.deniedWithPlugin, 0)
