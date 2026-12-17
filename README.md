# opencode-sentry-trace

Two small tools for people who let [OpenCode](https://opencode.ai) agents work alone behind a permission policy.

1. `trace.py` sends OpenCode sessions to [Sentry Agent Tracing](https://docs.sentry.io/product/insights/ai/agents/). It reads the SQLite file OpenCode already writes, so it needs no change to the agents and can also send runs that already finished.
2. `plugin/plain-spelling.js` fixes what the traces showed: an agent that is allowed to run `sh check.sh 1` keeps asking for `cd <job> && sh check.sh 1 2>&1 | head -40`, is denied, and asks again.

[Replay the 241 real denials in your browser](https://designmaster-solutions.github.io/opencode-sentry-trace/)

![The same denied command, four times in a row, about 187K tokens each](img/same-denied-command.png)

## Send a run to Sentry

```sh
SENTRY_DSN=... uv run --no-project --with 'sentry-sdk<3' python3 trace.py \
  ~/.local/share/opencode/opencode.db --run my-run --root /path/to/job
```

Add `--follow` to keep sending turns while the agents work, or `--dry` to only count them. The database is opened read-only. Prompts, outputs and commands are cut to 600 characters, the job folder becomes `$JOB` and home folders become `~`. Read your own sessions before sending them: nothing else is removed.

Each tool call carries `tool.outcome`: `ok`, `failed` (it ran and exited non-zero), `denied` (the policy stopped it) or `error`. Agent names come from the session title, where `Planner`, `Builder` and `Checker` are recognised.

## Use the plugin

Copy `plugin/plain-spelling.js` to `.opencode/plugins/` in the project (`.opencode/plugin/` on OpenCode V1). The same file works on both versions. It reads the shell permissions from your OpenCode config and rewrites a command only when, after removing the wrapping, what is left is literally a command you allow. Patterns with `*` are ignored. Each rewrite goes to the OpenCode log.

It removes: `cd <project folder> &&` in front, and `2>&1`, `| head -N`, `| tail -N`, `|| true`, `; echo "... $?"` behind. The agent then sees the full output and the real exit code.

## OpenCode V2

V2 splits a compound command and checks each part, so `cd <project folder> && sh check.sh 1` now runs on its own. The other wrappings are still denied when the policy allows only `sh check.sh 1`:

| The agent writes | V2 2.6.1 | with the plugin |
|---|---|---|
| `cd <job> && sh check.sh 1` | runs | runs |
| `sh check.sh 1 2>&1` | denied | runs |
| `sh check.sh 1 \| head -40` | denied, runs if `head *` is allowed | runs |
| `cd <job> && sh check.sh 1 2>&1 \| head -40` | denied, even if `head *` is allowed | runs |
| `sh check.sh 1; rm -rf .` | denied | denied |

All 66 real denials the plugin rescues on V1 are still denied on V2 without it, under the policy each agent had, and none with it. The commands were replayed in a scratch job with a stub `check.sh`. V2 also tells the model less: `Permission denied: shell`, with no rule listed.

## What it does not fix

On 241 real denials it rescues 66. The other 175 asked for something the policy really forbids, such as listing the parent folder. One agent asked for that 46 times, and this plugin does nothing about it.

## Check it

```sh
node --test test/plain-spelling.test.mjs   # the rule
node test/replay.mjs                       # the 241 real denials
node test/live.mjs                         # real OpenCode V1, scripted model, with and without the plugin
node test/live-v2.mjs <opencode binary>    # the same on OpenCode V2, plus the 66 rescued denials
```

Tested on December 17 with OpenCode 1.18.30 and 1.19.6 (V1) and 2.6.1 (V2, `@opencode/cli`). Each test prints the version it ran. `data/denied.json` comes from five runs of [dark-factory](https://github.com/DesignMaster-Solutions/dark-factory); `denied.py` wrote it and the parent folder names were then shortened.

MIT.
