"""Export anonymous model request metrics or summarize the published CSV."""
import csv
import sqlite3
import sys
from pathlib import Path

from trace import denied_command, outcome, turns, usage


def measure(message, parts):
    tools = [p for p in parts if p["type"] == "tool" and p["state"].get("time", {}).get("end")]
    denied = bool(tools) and all(outcome(p) == "denied" for p in tools)
    end = min((p["state"]["time"]["start"] for p in tools), default=message["time"]["completed"])
    tokens = usage(message["tokens"])
    return (denied, tokens["gen_ai.usage.input_tokens"], tokens["gen_ai.usage.cache_read.input_tokens"],
            end - message["time"]["created"])


def export(paths, streaks=False):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    keys = ["turn", "step", "command_id"] if streaks else ["denied_only"]
    writer.writerow(["run", *keys, "input", "cache_read", "chat_ms"])
    for path in paths:
        with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
            ids = {}
            for turn_no, turn in enumerate(turns(db), 1):
                for step, (msg, parts) in enumerate(turn["steps"], 1):
                    denied, *metrics = measure(msg, parts)
                    fields = [denied]
                    if streaks:
                        command = denied_command(parts)
                        if not command:
                            continue
                        fields = [turn_no, step, ids.setdefault(command, len(ids) + 1)]
                    writer.writerow([Path(path).stem, *fields, *metrics])


def sequences(rows):
    """Reconstruct consecutive attempts from anonymous rows. A gap breaks the streak."""
    group = []
    for row in rows:
        if group:
            prev = group[-1]
            if (any(row[k] != prev[k] for k in ("run", "turn", "command_id"))
                    or int(row["step"]) != int(prev["step"]) + 1):
                yield group
                group = []
        group.append(row)
    if group:
        yield group


def report_streaks(rows):
    for run, command in sorted({(r["run"], r["command_id"]) for r in rows}):
        calls = [r for r in rows if r["run"] == run and r["command_id"] == command]
        if len(calls) < 2:
            continue
        groups = list(sequences(calls))
        tokens = [int(r["input"]) for r in calls]
        print(run, "command", command, len(calls), "calls, turns", len({r["turn"] for r in calls}),
              "streaks", [len(g) for g in groups], "input", sum(tokens), "range", min(tokens), max(tokens))
    groups = list(sequences(rows))
    for threshold in (2, 3, 4, 5):
        later = [r for g in groups for r in g[threshold:]]
        print("threshold", threshold, "reached", sum(len(g) >= threshold for g in groups),
              "continued", sum(len(g) > threshold for g in groups), "later requests", len(later),
              "input", sum(int(r["input"]) for r in later), "cache reads", sum(int(r["cache_read"]) for r in later))


def report(rows):
    for run in sorted({r["run"] for r in rows}):
        for group in ("all", "denied"):
            subset = [r for r in rows if r["run"] == run and (group == "all" or r["denied_only"] == "True")]
            total, cached, ms = (sum(int(r[k]) for r in subset) for k in ("input", "cache_read", "chat_ms"))
            print(run, group, len(subset), "requests", total, "input", cached, "cache reads",
                  total - cached, "other input", ms, "ms")


if __name__ == "__main__":
    streaks = sys.argv[1:2] == ["--streaks"]
    paths = sys.argv[2:] if streaks else sys.argv[1:]
    if paths:
        export(paths, streaks)
    else:
        name = "streaks.csv" if streaks else "requests.csv"
        with Path(__file__).with_name("data").joinpath(name).open() as f:
            rows = list(csv.DictReader(f))
        if streaks:
            report_streaks(rows)
        else:
            report(rows)
