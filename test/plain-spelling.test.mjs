import assert from "node:assert/strict"
import test from "node:test"
import { PlainSpelling } from "../plugin/plain-spelling.js"
const { literals, plain } = PlainSpelling

const allowed = literals({ "*": "deny", "sh check.sh 1": "allow", "git status --short": "allow", "git commit -m *": "allow" })
const p = (c) => plain(c, allowed, "/job")

test("the wrapped forms the agents really used reach the allowed command", () => {
  for (const c of ["sh check.sh 1", "cd /job && sh check.sh 1 2>&1 | head -40", 'sh check.sh 1; echo "Exit code: $?"',
    "sh check.sh 1 2>&1 || true", "cd /job/ && sh check.sh 1 | tail -n 20"]) assert.equal(p(c), "sh check.sh 1", c)
})

test("anything that would run something else stays as written, so the policy still denies it", () => {
  for (const c of ["cd /other && sh check.sh 1", "sh check.sh 1; rm -rf .", "sh check.sh 1 | sh", "sh check.sh 1 > app.py",
    "sh check.sh 2", "rm -rf . && sh check.sh 1", "sh check.sh 1 `id` | head", "sh check.sh 1 | head -5 app.py",
    'sh check.sh 1; echo "$(id) $?"', "git commit -m x; id"]) assert.equal(p(c), null, c)
})
