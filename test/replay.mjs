// Replays the shell calls the policy denied in the real runs (data/denied.json) through the plugin.
import { readFileSync } from "node:fs"
import { PlainSpelling } from "../plugin/plain-spelling.js"
const { literals, plain } = PlainSpelling

const rows = JSON.parse(readFileSync(new URL("../data/denied.json", import.meta.url)))
const total = {}
for (const r of rows) {
  const t = (total[r.run] ??= { denied: 0, rescued: 0, tokens: 0, rescuedTokens: 0 })
  const ok = plain(r.command, literals(r.policy), "/job")
  t.denied++; t.tokens += r.input_tokens
  if (ok) { t.rescued++; t.rescuedTokens += r.input_tokens }
}
console.table(total)
