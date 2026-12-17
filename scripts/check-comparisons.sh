#!/usr/bin/env bash
# Recheck the original synthetic comparisons without modifying any pilot files.
set -euo pipefail
umask 077
here="$(cd "$(dirname "$0")" && pwd)"
exports="$(bash "$here/vllm-vm.sh" env)"
eval "$exports"
python3 - "${1:-vm-pilot}" <<'PY'
from collections import Counter
from pathlib import Path
import hashlib, http.client, json, os, re, sys

folder = Path(sys.argv[1])
manifest = (folder / "cases.jsonl").read_bytes()
digest = hashlib.sha256(manifest).hexdigest()
if digest != "71a2de3641d73376fd0faed2221760bda92c431639cc1f9cc8c1cd068caf714d":
    sys.exit("Expected the original synthetic pilot manifest.")
cases = [json.loads(line) for line in manifest.splitlines()]
model = os.environ["MODEL"]
if model != "Qwen/Qwen2.5-1.5B-Instruct-AWQ":
    sys.exit("Start the small model before running this diagnostic.")
original = folder / "small.jsonl"
prior = {}
if original.exists():
    for line in original.read_text().splitlines():
        row = json.loads(line)
        for field in ("model","revision","tokenizer","serving"):
            if row[field] != os.environ[field.upper()]:
                sys.exit("Original configuration differed: " + field + ". Check small.jsonl before rerunning.")
        if row["manifest_sha256"] != digest:
            sys.exit("Original manifest differs.")
        prior[row["case_id"]] = row["correct"]

client = http.client.HTTPConnection("127.0.0.1", int(os.environ["PORT"]), timeout=90)
headers = {"Authorization": "Bearer " + os.environ["PROFILE_API_KEY"], "Content-Type":"application/json"}
counts = Counter()
rows = []
for case in cases:
    if case["template"] != "comparison":
        continue
    body = dict(model=model,temperature=0,seed=1729,max_tokens=256,stream=False,
                messages=[{"role":"user","content":case["prompt"]}])
    client.request("POST","/v1/chat/completions",json.dumps(body),headers)
    response = client.getresponse()
    if response.status != 200:
        sys.exit(f"HTTP {response.status}. Diagnostic incomplete.")
    result = json.loads(response.read())
    if result["model"] != model:
        sys.exit("Unexpected served model.")
    answer = result["choices"][0]["message"]["content"].strip()
    match = re.fullmatch(r"(yes|no)[.!?]?",answer,flags=re.I|re.ASCII)
    label = match[1].lower() if match else None
    exact = answer == case["gold"]
    category = ("exact" if exact else "format_only" if label==case["gold"] else
                "wrong_label" if label else "unparsed")
    counts[category]+=1
    if case["id"] in prior and prior[case["id"]] != exact:
        counts["changed"]+=1
    rows.append(dict(id=case["id"],category=category,gold=case["gold"],normalized=label))
client.close()
summary = dict(model=model,revision=os.environ["REVISION"],manifest_sha256=digest,
               requests=len(rows),strict_correct=counts["exact"],format_only=counts["format_only"],
               normalized_correct=counts["exact"]+counts["format_only"],
               wrong_label=counts["wrong_label"],unparsed=counts["unparsed"],
               strict_changes_vs_original=counts["changed"] if prior else None)
out=folder/"comparison-check.json"
if out.exists():
    import time
    out=folder/f"comparison-check-{time.time_ns()}.json"
with out.open("x") as f:
    json.dump({"summary":summary,"cases":rows},f,indent=2)
print(json.dumps(summary,indent=2))
print("Saved",out)
PY
