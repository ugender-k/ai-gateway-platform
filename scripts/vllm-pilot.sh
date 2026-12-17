#!/usr/bin/env bash
# Standalone client. Keep this beside vllm-vm.sh on the GPU VM.
set -euo pipefail
umask 077
if [[ $EUID == 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != root ]]; then
  echo "Run bash vllm-pilot.sh as your normal user. The launcher handles Docker sudo." >&2
  exit 1
fi
# Keep PWD unchanged: the launcher reads the VM key here, and results belong to this user.
here="$(cd "$(dirname "$0")" && pwd)"
exports="$(bash "$here/vllm-vm.sh" env)"
eval "$exports"
: "${MODEL:?}" "${PROFILE_API_KEY:?}" "${PORT:?}" "${REVISION:?}" "${TOKENIZER:?}" "${SERVING:?}"
case "${1:-}" in
  small) expected=Qwen/Qwen2.5-1.5B-Instruct-AWQ ;;
  large) expected=Qwen/Qwen2.5-7B-Instruct-AWQ ;;
  *) echo "Usage: bash vllm-pilot.sh small|large [output-directory]" >&2; exit 2 ;;
esac
[[ "$MODEL" == "$expected" ]] || { echo "Expected $expected but found $MODEL" >&2; exit 1; }
python3 - "$1" "${2:-vm-pilot}" <<'PY'
import hashlib, http.client, json, math, os, random, sys, time
from pathlib import Path

def generate():
    rng = random.Random(1729)
    for i in range(200):
        a, b = rng.sample(range(1, 1000), 2)
        if i % 2:
            template = "addition"
            prompt = f"Compute {a} + {b}. Reply with only the integer."
            gold = str(a + b)
        else:
            template = "comparison"
            prompt = f"Is {a} greater than {b}? Reply with only yes or no."
            gold = "yes" if a > b else "no"
        yield {
            "id": f"{template}-{i:03d}",
            "task": "synthetic",
            "template": template,
            "split": "pilot",
            "prompt": prompt,
            "gold": gold,
        }


size, directory=sys.argv[1:]
folder=Path(directory)
folder.mkdir(parents=True,exist_ok=True)
out=folder/(size+".jsonl")
summary=folder/(size+"-summary.json")
if out.exists() or summary.exists():
    sys.exit("Existing run protected. Use a fresh output directory.")
manifest=folder/"cases.jsonl"
cases=list(generate())
content="".join(json.dumps(c)+"\n" for c in cases).encode()
if not manifest.exists():
    with manifest.open("xb") as f:
        f.write(content)
if manifest.read_bytes()!=content:
    sys.exit("Case manifest differs. Use a fresh directory.")
model=os.environ["MODEL"]
metadata=dict(model=model,revision=os.environ["REVISION"],tokenizer=os.environ["TOKENIZER"],
    serving=os.environ["SERVING"],manifest_sha256=hashlib.sha256(content).hexdigest(),
    evaluator="pilot-v1",temperature=0,max_tokens=256,seed=1729,split="pilot",task="synthetic")
client=http.client.HTTPConnection("127.0.0.1",int(os.environ["PORT"]),timeout=90)
headers={"Authorization":"Bearer "+os.environ["PROFILE_API_KEY"],"Content-Type":"application/json"}
def call(path,payload=None):
    client.request("POST" if payload else "GET","/v1/"+path,
                   json.dumps(payload) if payload else None,headers)
    response=client.getresponse()
    data=response.read()
    return response.status,json.loads(data) if response.status==200 else {}

status,models=call("models")
if status!=200 or model not in {m["id"] for m in models["data"]}:
    sys.exit("Model discovery or authentication failed.")
rows=[]
with out.open("x") as f:
    for i,c in enumerate(cases,1):
        row=dict(metadata,case_id=c["id"],template=c["template"],
            prompt_sha256=hashlib.sha256(c["prompt"].encode()).hexdigest(),
            valid=False,correct=False,gpu_ms=None,started_ns=time.time_ns())
        start=time.perf_counter_ns()
        try:
            code,obj=call("chat/completions",dict(model=model,temperature=0,seed=1729,
                max_tokens=256,stream=False,messages=[dict(role="user",content=c["prompt"])]))
            row["status"]=code
            if code==200:
                choice=obj["choices"][0]
                msg=choice["message"]
                if (obj["model"]!=model or obj["object"]!="chat.completion" or len(obj["choices"])!=1
                    or msg["role"]!="assistant" or not isinstance(msg["content"],str)
                    or choice["finish_reason"] not in ("stop","length","content_filter")):
                    raise ValueError("invalid response")
                usage=obj.get("usage")
                if usage:
                    counts={k:usage[k] for k in ("prompt_tokens","completion_tokens","total_tokens")}
                    if not all(type(n) is int and n>=0 for n in counts.values()):
                        raise ValueError("invalid usage")
                    row["usage"]=counts
                row.update(valid=True,correct=msg["content"].strip()==c["gold"],
                           finish_reason=choice["finish_reason"])
        except (OSError,http.client.HTTPException,ValueError,KeyError,IndexError,TypeError) as err:
            row["error"]=type(err).__name__
        row["latency_ms"]=round((time.perf_counter_ns()-start)/1e6,3)
        f.write(json.dumps(row)+"\n")
        f.flush()
        rows.append(row)
        if not row["valid"] and (row.get("status") in (None,401,403,404) or
            (i>=3 and not any(x["valid"] for x in rows[-3:]))):
            sys.exit("Provider error. Partial evidence retained in "+str(out))
        if i%25==0:
            print(f"{i}/{len(cases)}",flush=True)
client.close()
times=sorted(r["latency_ms"] for r in rows if r["valid"])
def pct(q):
    return times[math.ceil(len(times)*q)-1] if times else None
stats=dict(model=model,requests=len(rows),valid=len(times),correct=sum(r["correct"] for r in rows),
           latency_p50_ms=pct(.5),latency_p95_ms=pct(.95),
           reported_output_tokens=sum(r["usage"]["completion_tokens"] for r in rows if "usage" in r),
           usage_reports=sum("usage" in r for r in rows),manifest_sha256=metadata["manifest_sha256"])
for task in ("addition","comparison"):
    stats[task+"_correct"]=sum(r["correct"] for r in rows if r["template"]==task)
with summary.open("x") as f:
    json.dump(stats,f,indent=2)
print(json.dumps(stats,indent=2))
print("Saved",out,summary)
PY
