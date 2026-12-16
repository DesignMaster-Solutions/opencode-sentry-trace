"""Write data/denied.json: every shell call the policy denied, with the input tokens of the step that made it.

usage: denied.py RUN=opencode.db=JOB_FOLDER ...
"""
import json
import sqlite3
import sys

from trace import clean, outcome

rows = []
for spec in sys.argv[1:]:
    run, path, root = spec.split("=")
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    steps = {i: json.loads(d) for i, d in db.execute("select id, data from message")}
    for mid, data in db.execute("select message_id, data from part where json_extract(data,'$.type')='tool' order by time_created, id"):
        p = json.loads(data)
        if p["tool"] != "bash" or outcome(p) != "denied":
            continue
        rules = json.loads(p["state"]["error"].split("relevant rules ", 1)[1])
        t = steps[mid]["tokens"]
        rows.append({"run": run, "command": clean(p["state"]["input"]["command"], root).replace("$JOB", "/job"),
                     "policy": {r["pattern"]: r["action"] for r in rules if r["permission"] == "bash"},
                     "input_tokens": t["input"] + t["cache"]["read"]})
json.dump(rows, open("data/denied.json", "w"), indent=0)
print(len(rows))
