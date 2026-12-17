// OpenCode matches bash permissions on the command text. An agent that writes an allowed command with
// `cd <job> &&` in front or `2>&1 | head -40` behind is denied, and may ask the same way forever.
// This plugin removes that wrapping when, and only when, what is left is literally an allowed command.

const TAIL = [
  /\s*\|\s*(?:head|tail)(?:\s+-n?\s*\d+)?\s*$/,
  /\s*2>&1\s*$/,
  /\s*\|\|\s*true\s*$/,
  /\s*(?:;|&&)\s*echo\s+"[\w :=]*\$\?"\s*$/,
]

/** Literal commands the policy allows, from V1 `permission.bash` or V2 `permissions`. Patterns are skipped. */
function literals(policy) {
  const rules = Array.isArray(policy)
    ? policy.filter((r) => r.action === "shell").map((r) => [r.resource, r.effect])
    : Object.entries(policy && typeof policy === "object" ? policy : {})
  return new Set(rules.filter(([k, v]) => v === "allow" && !/[*?]/.test(k)).map(([k]) => k))
}

/** The allowed command this one wraps, or null. */
function plain(command, allowed, directory) {
  let rest = command.trim()
  const cd = rest.match(/^cd\s+("?)([^\s"&;|$`]+)\1\s*&&\s*/)
  if (cd && cd[2].replace(/\/$/, "") === directory.replace(/\/$/, "")) rest = rest.slice(cd[0].length)
  for (let before = null; before !== rest; ) {
    if (allowed.has(rest)) return rest
    before = rest
    for (const t of TAIL) rest = rest.replace(t, "")
    rest = rest.trim()
  }
  return null
}

export const PlainSpelling = async ({ client, directory }) => {
  let allowed
  return {
    "tool.execute.before": async (input, output) => {
      if (input.tool !== "bash" || typeof output.args?.command !== "string") return
      allowed ??= literals((await client.config.get()).data?.permission?.bash)
      const asked = output.args.command
      const command = plain(asked, allowed, directory)
      if (!command || command === asked) return
      output.args.command = command
      await client.app.log({ body: { service: "plain-spelling", level: "info", message: `${asked} -> ${command}` } })
    },
  }
}

// V2 calls `setup`, V1 calls `server`. The rewrite happens before the permission check, so the policy still decides.
const setup = async (ctx) => {
  await ctx.tool.hook("execute.before", async (event) => {
    const asked = event.input?.command
    if (event.tool !== "shell" || typeof asked !== "string") return
    const agent = await ctx.agent.get({ agentID: event.agent })
    const command = plain(asked, literals((agent.data ?? agent).permissions), ctx.location.directory)
    if (!command || command === asked) return
    event.input = { ...event.input, command }
    console.log(`plain-spelling: ${asked} -> ${command}`)
  })
}

// Helpers for the tests and the demo page travel on the function: a V1 plugin file may only export plugins.
Object.assign(PlainSpelling, { literals, plain })
export default { id: "plain-spelling", server: PlainSpelling, setup }
