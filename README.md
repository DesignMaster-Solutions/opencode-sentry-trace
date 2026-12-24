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

| The agent writes | V2 (2.6.1 and 2.6.7) | with the plugin |
|---|---|---|
| `cd <job> && sh check.sh 1` | runs | runs |
| `sh check.sh 1 2>&1` | denied | runs |
| `sh check.sh 1 \| head -40` | denied, runs if `head *` is allowed | runs |
| `cd <job> && sh check.sh 1 2>&1 \| head -40` | denied, even if `head *` is allowed | runs |
| `sh check.sh 1; rm -rf .` | denied | denied |

All 66 real denials the plugin rescues on V1 are still denied on V2 without it, under the policy each agent had, and none with it. The commands were replayed in a scratch job with a stub `check.sh`. V2 also tells the model less: `Permission denied: shell`, with no rule listed.

### Can the policy do it without a plugin?

A maintainer [answered in the upstream issue](https://github.com/anomalyco/opencode/issues/72169) that keeping `2>&1` in the matched string is intentional, and gave two ways out: allow `sh check.sh 1 2>&1` explicitly, or normalize the command in an `execute.before` plugin, as this one does. I replayed the 66 denials on V2 2.6.7 with the first one:

| Policy | Of the 66, now run |
|---|---:|
| as it was | 0 |
| plus each allowed command with `2>&1` | 0 |
| plus `head *`, `tail *` and `echo *` too | 66 |
| as it was, with the plugin | 66 |

None of the 66 was only a redirect: each one also had a pipe or an `echo`. The rules that cover those work, and they allow more than the pipe: with `head *`, `head -5 check.sh` runs too, so the agent can read files with it. If that is fine in your setup, use the rules and skip the plugin.

## What it does not fix

On 241 real denials it rescues 66. The other 175 asked for something the policy really forbids, such as listing the parent folder. One agent asked for that 46 times, and this plugin does nothing about it.

## Where the 44% went

Run 5 made 212 model requests. In 80 of them every tool call hit a policy denial. Those requests accounted for 9,618,114 of 21,675,109 input tokens (44.4%). Of those 9,618,114 tokens, 9,279,552 were cache reads (96.5%). The remaining 338,562 were 19.5% of the run's 1,739,813 input tokens outside cache reads. Pricing depends on the provider.

Those 80 chat spans add up to 869.478 seconds. The original 944.160 seconds measured through message completion, including time after the first tool started. Summing spans measures cumulative time, so overlapping agents can count the same second twice.

Run `python3 audit.py` on [the 1,515 anonymous requests](data/requests.csv). Each row represents one completed model step, even when it called several tools. The replay above counts individual shell calls. The audit includes all tools and excludes mixed outcomes from the denied group. To regenerate from local OpenCode snapshots, run `python3 audit.py run3.db run5.db run6.db run7.db run8.db > requests.csv`. The first column uses the filename stem.

## How many denials were consecutive?

Run 5's Builder asked for the same wrapped check **39 times across eight turns**. The longest streak was five. The distinction matters if you want to spot a stuck agent while a job is in progress. A rule waiting for six identical refusals in one turn would have missed every case here.

Run `python3 audit.py --streaks` on the [anonymous sequence data](data/streaks.csv). Look for `run5 command 4`. Reading the rows in turn and step order gives these streak lengths:

```text
5   1 + 4   5   5   5   5   5   4
```

Turn 10 contains one attempt at step 3, a different step at 4, then four attempts at steps 5 through 8. The 39 requests used 5,299,296 input tokens, including 5,287,616 cache reads. Their chat spans totaled 88.855 seconds.

Across the five snapshots, I counted each streak once at each threshold it reached.

| Consecutive denials | Streaks reaching this count | Same command denied again immediately | Further requests in those streaks |
|---:|---:|---:|---:|
| 2 | 23 | 19 | 51 |
| 3 | 19 | 18 | 32 |
| 4 | 18 | 14 | 14 |
| 5 | 14 | 0 | 0 |

I would inspect the third denial. The 32 later requests used 4,668,054 input tokens, including 4,650,976 cache reads. This is a retrospective count on these runs. No job was interrupted and no saving was measured.

New exports record `factory.denial_streak` on each chat span and `factory.max_denial_streak` on each turn. The count starts at one for a single denied Bash call. It grows only if the next completed model step in that turn has exactly one tool call and the identical command is denied again. Other steps reset it. The exporter compares full commands before shortening them for display. With `--follow`, the newest turn still waits for the next turn before export.

To reproduce the CSV, run `python3 audit.py --streaks run3.db run5.db run6.db run7.db run8.db > streaks.csv`. The filename stem identifies the run. Command numbers restart in each run. Only single denied Bash calls appear, with the original step numbers so gaps stay visible. The CSV contains no command text, prompts or session IDs.

## Check it

```sh
node --test test/plain-spelling.test.mjs   # the rule
node test/replay.mjs                       # the 241 real denials
node test/live.mjs                         # real OpenCode V1, scripted model, with and without the plugin
node test/live-v2.mjs <opencode binary>    # the same on OpenCode V2, plus the 66 rescued denials
```

Tested on December 17 with OpenCode 1.18.30 and 1.19.6 (V1) and 2.6.1 (V2, `@opencode/cli`), and on December 24 with V2 2.6.7. Each test prints the version it ran. `data/denied.json` comes from five runs of [dark-factory](https://github.com/DesignMaster-Solutions/dark-factory); `denied.py` wrote it and the parent folder names were then shortened.

MIT.
