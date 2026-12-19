"""Export anonymous model request metrics or summarize the published CSV."""
import csv
import sqlite3
import sys
from pathlib import Path

from trace import outcome, turns, usage


def measure(message, parts):
    tools = [p for p in parts if p["type"] == "tool" and p["state"].get("time", {}).get("end")]
    denied = bool(tools) and all(outcome(p) == "denied" for p in tools)
    end = min((p["state"]["time"]["start"] for p in tools), default=message["time"]["completed"])
    tokens = usage(message["tokens"])
    return (denied, tokens["gen_ai.usage.input_tokens"], tokens["gen_ai.usage.cache_read.input_tokens"],
            end - message["time"]["created"])


def export(paths):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["run", "denied_only", "input", "cache_read", "chat_ms"])
    for path in paths:
        with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
            for turn in turns(db):
                for msg, parts in turn["steps"]:
                    writer.writerow([Path(path).stem, *measure(msg, parts)])


def report(rows):
    for run in sorted({r["run"] for r in rows}):
        for group in ("all", "denied"):
            subset = [r for r in rows if r["run"] == run and (group == "all" or r["denied_only"] == "True")]
            total, cached, ms = (sum(int(r[k]) for r in subset) for k in ("input", "cache_read", "chat_ms"))
            print(run, group, len(subset), "requests", total, "input", cached, "cache reads",
                  total - cached, "other input", ms, "ms")


if __name__ == "__main__":
    if sys.argv[1:]:
        export(sys.argv[1:])
    else:
        with Path(__file__).with_name("data").joinpath("requests.csv").open() as f:
            report(list(csv.DictReader(f)))
