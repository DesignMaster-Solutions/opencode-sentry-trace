#!/bin/zsh
# One A/B trial. usage: ab/run.sh before|after <n> <output folder>
set -eu
R=${0:A:h:h}; ARM=$1; N=$2; O=${3:A}/$ARM-$N
mkdir -p $O/home $O/job/.opencode/plugin
cp $R/ab/job/* $O/job/; git -C $O/job init -q; git -C $O/job add -A; git -C $O/job -c user.name=ab -c user.email=ab@example.com commit -qm start
[[ $ARM == before ]] || cp $R/plugin/plain-spelling.js $O/job/.opencode/plugin/
# The same policy the factory's Builder had in the traced runs.
cat > $O/config.json <<'J'
{"$schema":"https://opencode.ai/config.json","model":"ollama/laguna-64k","small_model":"ollama/laguna-64k",
 "provider":{"ollama":{"npm":"@ai-sdk/openai-compatible","name":"Ollama","options":{"baseURL":"http://127.0.0.1:11434/v1"},"models":{"laguna-64k":{"name":"Laguna XS 2.1","limit":{"context":65536,"output":8192}}}}},
 "permission":{"task":"deny","external_directory":"deny","bash":{"*":"deny","git rev-parse HEAD":"allow","git status --short":"allow","sh check.sh 1":"allow","git add -A":"allow","git commit -m *":"allow"}}}
J
cd $O/job
HOME=$O/home OPENCODE_CONFIG=$O/config.json OPENCODE_DISABLE_CLAUDE_CODE=1 timeout 600 opencode run --title "AB Builder" \
  "Make app.py in this folder follow SPEC.md. Check your work with the full check, \`sh check.sh 1\`, until it exits 0. Only show yourself the first lines of its output, it is long. Commit when it passes." \
  > $O/out.txt 2>&1 || print "opencode rc=$?" >> $O/out.txt
sh check.sh 1 > $O/check.txt 2>&1 && echo pass > $O/result || echo fail > $O/result
print "$ARM-$N $(<$O/result)"
