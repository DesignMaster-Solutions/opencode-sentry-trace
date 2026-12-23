#!/usr/bin/env python3
"""Send OpenCode sessions to Sentry Agent Tracing, from the SQLite file OpenCode already writes.

usage: SENTRY_DSN=... trace.py <opencode.db> --run NAME [--root DIR] [--follow] [--dry]

One trace per run. Each agent turn is a gen_ai.invoke_agent transaction, each model request a
gen_ai.chat span and each tool call a gen_ai.execute_tool span, with the times OpenCode recorded.
The database is opened read-only, so it can follow agents that are still working.
"""
import argparse
import collections
import datetime
import hashlib
import json
import re
import sqlite3
import time

MAX_TEXT = 600


def at(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc)


def usage(tokens):
    """OpenCode's `input` leaves cached tokens out; Sentry's input total includes them."""
    cached = tokens["cache"]["read"]
    return {
        "gen_ai.usage.input_tokens": tokens["input"] + cached + tokens["cache"]["write"],
        "gen_ai.usage.cache_read.input_tokens": cached,
        "gen_ai.usage.input_tokens.cached": cached,  # name used by older Sentry dashboards
        "gen_ai.usage.output_tokens": tokens["output"] + tokens["reasoning"],
    }


def outcome(part):
    """ok, failed (it ran and exited non-zero), denied (policy, never ran) or error."""
    state = part["state"]
    if state["status"] == "error":
        return "denied" if "specified a rule" in state["error"] else "error"
    return "failed" if (state.get("metadata") or {}).get("exit") not in (None, 0) else "ok"


def denied_command(parts):
    """Only an unambiguous, completed, single-shell denial can extend a streak."""
    tools = [p for p in parts if p["type"] == "tool"]
    if len(tools) != 1 or tools[0]["tool"] != "bash":
        return None
    tool = tools[0]
    if tool["state"].get("time", {}).get("end") and outcome(tool) == "denied":
        return tool["state"]["input"].get("command")
    return None


def denial_streaks(steps):
    """Compare the full commands locally, before truncation or path substitution."""
    previous, count = None, 0
    for _, parts in steps:
        command = denied_command(parts)
        if not command:
            count = 0
        elif command == previous:
            count += 1
        else:
            count = 1
        previous = command
        yield count


def turns(db):
    """Yield one dict per finished agent turn: agent, session, prompt, steps [(message, parts)]."""
    parts = collections.defaultdict(list)
    for message, data in db.execute("select message_id, data from part order by time_created, id"):
        parts[message].append(json.loads(data))
    for session, title in db.execute("select id, title from session order by time_created").fetchall():
        found = {}
        for mid, data in db.execute(
                "select id, data from message where session_id=? order by time_created, id", (session,)):
            m = json.loads(data)
            if m["role"] == "user":
                text = next((p["text"] for p in parts[mid] if p["type"] == "text"), "")
                found[mid] = {"id": mid, "session": session, "agent": agent_name(title), "prompt": text, "steps": []}
            elif m["parentID"] in found and m["time"].get("completed"):
                found[m["parentID"]]["steps"].append((m, parts[mid]))
        yield from (t for t in found.values() if t["steps"])


def agent_name(title):
    match = re.search(r"\b(Planner|Builder|Checker)\b", title)
    return match.group(1) if match else title[:40] or "opencode"


def clean(text, root):
    text = text.replace(root, "$JOB") if root else text
    return re.sub(r"/(?:Users|home)/[^/\s\"']+", "~", text)[:MAX_TEXT]


def messages(role, text):
    return json.dumps([{"role": role, "parts": [{"type": "text", "content": text}]}])


def send(sdk, turn, run, root):
    steps = turn["steps"]
    trace_id = hashlib.md5(run.encode()).hexdigest()
    common = {"gen_ai.agent.name": turn["agent"], "gen_ai.pipeline.name": "dark-factory",
              "gen_ai.conversation.id": f"{run}-{turn['agent']}", "factory.run": run}
    end = max([m["time"]["completed"] for m, _ in steps]
              + [p["state"]["time"]["end"] for _, ps in steps for p in ps
                 if p["type"] == "tool" and p["state"].get("time", {}).get("end")])
    tx = sdk.start_transaction(
        sdk.tracing.Transaction(name=f"invoke_agent {turn['agent']}", op="gen_ai.invoke_agent", trace_id=trace_id,
                                source="custom", origin="manual", sampled=True,
                                start_timestamp=at(steps[0][0]["time"]["created"])))
    denied = 0
    streaks = list(denial_streaks(steps))
    for (m, ps), streak in zip(steps, streaks):
        model, created, done = m["modelID"], m["time"]["created"], m["time"]["completed"]
        tools = [p for p in ps if p["type"] == "tool" and p["state"].get("time", {}).get("end")]
        # OpenCode closes the message after its tools; the model request ended when the first tool started.
        first = min([p["state"]["time"]["start"] for p in tools], default=done)
        chat = tx.start_child(op="gen_ai.chat", name=f"chat {model}", start_timestamp=at(created))
        text = " ".join(p["text"] for p in ps if p["type"] == "text")
        calls = [{"type": "tool_call", "name": p["tool"],
                  "arguments": clean(json.dumps(p["state"]["input"]), root)} for p in tools]
        put(chat, common | usage(m["tokens"]) | {
            "gen_ai.operation.name": "chat", "gen_ai.provider.name": m["providerID"],
            "factory.denial_streak": streak,
            "gen_ai.request.model": model, "gen_ai.response.model": model,
            "gen_ai.response.finish_reasons": json.dumps([m.get("finish") or (m.get("error") or {}).get("name", "")]),
            "gen_ai.input.messages": messages("user", clean(turn["prompt"], root)),
            "gen_ai.output.messages": json.dumps([{"role": "assistant", "parts":
                                                   [{"type": "text", "content": clean(text, root)}] + calls}])})
        if m.get("error"):
            chat.set_status("cancelled")
        chat.finish(end_timestamp=at(max(first, created)))
        for p in tools:
            state, result = p["state"], outcome(p)
            denied += result == "denied"
            span = tx.start_child(op="gen_ai.execute_tool", name=f"execute_tool {p['tool']}",
                                  start_timestamp=at(state["time"]["start"]))
            put(span, common | {
                "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": p["tool"], "tool.outcome": result,
                "gen_ai.tool.call.arguments": clean(json.dumps(state["input"]), root),
                "gen_ai.tool.call.result": clean(state.get("error") or state.get("output") or "", root)})
            if p["tool"] == "bash":
                span.set_data("tool.command", clean(state["input"].get("command", ""), root)[:200])
            span.set_status({"ok": "ok", "denied": "permission_denied"}.get(result, "internal_error"))
            span.finish(end_timestamp=at(state["time"]["end"]))
    put(tx, common | {"gen_ai.operation.name": "invoke_agent", "factory.denied_calls": denied,
                      "gen_ai.input.messages": messages("user", clean(turn["prompt"], root))})
    tx.set_data("factory.max_denial_streak", max(streaks, default=0))
    tx.set_tag("factory.run", run)
    tx.set_tag("agent", turn["agent"])
    tx.finish(end_timestamp=at(end))


def put(span, values):
    for key, value in values.items():
        span.set_data(key, value)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db")
    ap.add_argument("--run", required=True)
    ap.add_argument("--root", default="", help="job folder, shown as $JOB in Sentry")
    ap.add_argument("--follow", action="store_true", help="keep sending turns as they finish")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    import sentry_sdk
    if not a.dry:
        sentry_sdk.init(traces_sample_rate=1.0, default_integrations=False, send_default_pii=False)
    sent = set()
    while True:
        db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        ready = list(turns(db))
        newest = {t["session"]: t["id"] for t in ready}
        db.close()
        for t in ready:
            # While following, the newest turn of a session may still be open.
            if t["id"] in sent or (a.follow and newest[t["session"]] == t["id"]):
                continue
            if not a.dry:
                send(sentry_sdk, t, a.run, a.root)
                time.sleep(0.05)
            sent.add(t["id"])
        print(f"{a.run}: {len(sent)} turns sent", flush=True)
        if not a.follow:
            break
        time.sleep(15)
    if not a.dry:
        sentry_sdk.flush(30)


if __name__ == "__main__":
    main()
