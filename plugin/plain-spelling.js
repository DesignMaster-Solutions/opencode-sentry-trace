// OpenCode matches bash permissions on the command text. An agent that writes an allowed command with
// `cd <job> &&` in front or `2>&1 | head -40` behind is denied, and may ask the same way forever.
// This plugin removes that wrapping when, and only when, what is left is literally an allowed command.

const TAIL = [
  /\s*\|\s*(?:head|tail)(?:\s+-n?\s*\d+)?\s*$/,
  /\s*2>&1\s*$/,
  /\s*\|\|\s*true\s*$/,
  /\s*(?:;|&&)\s*echo\s+"[\w :=]*\$\?"\s*$/,
]

/** Literal commands the policy allows: last match wins in OpenCode, and patterns with * are skipped. */
function literals(bash) {
  if (!bash || typeof bash !== "object") return new Set()
  return new Set(Object.entries(bash).filter(([k, v]) => v === "allow" && !/[*?]/.test(k)).map(([k]) => k))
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

// OpenCode calls every export of a plugin file as a plugin, so the helpers travel on the one export.
Object.assign(PlainSpelling, { literals, plain })
