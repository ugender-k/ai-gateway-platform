#!/usr/bin/env bash
# Linux VM, one NVIDIA GPU. Requires Docker with NVIDIA runtime and Python 3.
set -euo pipefail
umask 077
name=ai-gateway-vllm
label=ai-gateway.vm-launcher
state="$PWD/.config/ai-gateway-vllm"
keyfile="$state/api-key"
image="${VLLM_IMAGE:-vllm/vllm-openai:v0.31.0}"
port="${PORT:-8000}"
gpu="${GPU_ID:-0}"
fraction="${GPU_MEMORY_UTILIZATION:-0.80}"
context="${MAX_MODEL_LEN:-4096}"
seqs="${MAX_NUM_SEQS:-4}"
timeout="${STARTUP_TIMEOUT:-1800}"
die(){ echo "$*" >&2; exit 1; }
usage(){
  cat <<'EOF'
Usage: bash scripts/vllm-vm.sh start [small|large]
       bash scripts/vllm-vm.sh check|logs|status|stop|import-key
       eval "$(bash scripts/vllm-vm.sh env)"
Run from the same working directory as your normal VM user.
Docker access: DOCKER_SUDO=auto (default), always, or never.
import-key copies the running launcher's key to .config/ai-gateway-vllm/api-key.
small: Qwen2.5-1.5B-Instruct-AWQ (default)
large: Qwen2.5-7B-Instruct-AWQ
Optional start overrides: GPU_ID, PORT, GPU_MEMORY_UTILIZATION, MAX_MODEL_LEN,
MAX_NUM_SEQS, STARTUP_TIMEOUT, VLLM_IMAGE, MODEL_REVISION (full HF commit).
The env command emits shell exports for the running server, never the key itself.
EOF
}
action="${1:-help}"
case "$action" in
  help|-h|--help) usage; exit 0 ;;
  start) case "${2:-small}" in
    small) model=Qwen/Qwen2.5-1.5B-Instruct-AWQ ;;
    large) model=Qwen/Qwen2.5-7B-Instruct-AWQ ;;
    *) usage >&2; exit 2 ;;
  esac ;;
  check|logs|status|stop|import-key|env) ;;
  *) usage >&2; exit 2 ;;
esac
command -v docker >/dev/null || die "Docker CLI required"
if [[ $EUID == 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != root ]]; then
  die "Run bash vllm-vm.sh as your normal user. The launcher calls sudo for Docker when needed."
fi
docker_cli=(docker)
case "${DOCKER_SUDO:-auto}" in
  auto) if ! docker info >/dev/null 2>&1; then docker_cli=(sudo docker); fi ;;
  always) docker_cli=(sudo docker) ;;
  never) ;;
  *) die "DOCKER_SUDO must be auto, always or never" ;;
esac
vm_docker(){ "${docker_cli[@]}" "$@"; }
vm_docker info >/dev/null || die "Cannot access Docker daemon"
inspect(){ vm_docker inspect --type container -f "$1" "$name"; }
owned(){ [[ "$(inspect '{{index .Config.Labels "ai-gateway.vm-launcher"}}')" == "1" ]] || die "No launcher-owned $name container"; }
running(){ [[ "$(inspect '{{.State.Running}}')" == true ]] || die "Container exited. Run: bash vllm-vm.sh logs"; }
prepare_state(){
  [[ ! -L "$PWD/.config" && ! -L "$state" && ! -L "$keyfile" ]] || die "Refusing a symlink in the local key path"
  mkdir -p "$state" || die "Use a writable working directory owned by your VM user"
  [[ -O "$state" ]] || die "Key directory is owned by another user. Use a fresh working directory."
  chmod 700 "$state"
  if [[ -e "$keyfile" ]]; then
    [[ -f "$keyfile" && -O "$keyfile" ]] || die "Key must be a regular file owned by your VM user"
    chmod 600 "$keyfile"
  fi
  if [[ ! -e "$state/.gitignore" ]]; then printf '*\n' > "$state/.gitignore"; fi
}
if [[ "$action" != start ]]; then
  owned
  case "$action" in
    stop) id="$(inspect '{{.Id}}')"; vm_docker stop -t 45 "$id" >/dev/null; vm_docker rm "$id" >/dev/null; echo "Stopped $name. Weights and key retained."; exit ;;
    logs) exec "${docker_cli[@]}" logs --tail 100 -f "$name" ;;
    status) inspect '{{.State.Status}} {{.Config.Image}} {{.Config.Labels}}'; exit ;;
  esac
  running
  port="$(inspect '{{index .Config.Labels "gateway.port"}}')"
  model="$(inspect '{{index .Config.Labels "gateway.model"}}')"
  prepare_state
  if [[ "$action" == import-key ]]; then
    active="$(vm_docker exec "$name" printenv VLLM_API_KEY)" || die "Cannot retrieve the launcher key"
    [[ "$active" =~ ^[0-9a-f]{64}$ ]] || die "Unexpected launcher key format"
    if [[ -e "$keyfile" ]]; then
      [[ "$(cat "$keyfile")" == "$active" ]] || die "Different key exists. Refusing to overwrite it."
    else
      (set -C; printf '%s\n' "$active" > "$keyfile")
    fi
    unset active
    echo "Verified local key at $keyfile"
    exit 0
  fi
  [[ -s "$keyfile" ]] || die "Run bash vllm-vm.sh import-key from this directory first"
  if [[ "$action" == env ]]; then
    revision="$(inspect '{{index .Config.Labels "gateway.revision"}}')"
    serving="$(inspect '{{index .Config.Labels "gateway.serving"}}')"
    printf 'export MODEL=%q REVISION=%q TOKENIZER=%q SERVING=%q PORT=%q\n' "$model" "$revision" "$revision" "$serving" "$port"
    printf 'export PROFILE_API_KEY="$(cat %q)"\n' "$keyfile"
    printf 'export PROVIDER=vllm UPSTREAM_MODEL="$MODEL" UPSTREAM_KEY="$PROFILE_API_KEY" UPSTREAM_URL="http://127.0.0.1:$PORT/v1"\n'
    exit
  fi
fi
command -v python3 >/dev/null || die "Python 3 required"
if [[ "$action" == start ]]; then
  if inspect '{{.Id}}' >/dev/null 2>&1; then die "$name exists. Check status or explicitly stop it before switching."; fi
  command -v nvidia-smi >/dev/null || die "nvidia-smi required"
  [[ "$gpu" =~ ^[0-9]+$ ]] || die "GPU_ID must be a numeric NVIDIA device index"
  memory="$(nvidia-smi -i "$gpu" --query-gpu=memory.total,memory.free --format=csv,noheader,nounits)"
  python3 - "$memory" "$fraction" "$port" "$context" "$seqs" "$timeout" <<'PY'
import sys,socket,math
total,free=map(int,sys.argv[1].split(','))
fraction=float(sys.argv[2])
port,context,seqs,timeout=map(int,sys.argv[3:])
if not (0<fraction<1 and 1024<=port<=65535 and min(context,seqs,timeout)>0):
    sys.exit("Invalid memory fraction, port or limits")
need=math.ceil(total*fraction)
print(f"VRAM (MiB): total={total} free={free} requested={need}")
if free<need:
    sys.exit("Insufficient free VRAM. Inspect nvidia-smi. No processes were stopped.")
with socket.socket() as s:
    try: s.bind(("127.0.0.1",port))
    except OSError: sys.exit("Port unavailable. Try PORT=8001")
PY
  prepare_state
  if [[ ! -e "$keyfile" ]]; then
    python3 - "$keyfile" <<'PY'
import secrets,sys
with open(sys.argv[1],"x") as f: print(secrets.token_hex(32),file=f)
PY
  fi
  chmod 600 "$keyfile"
  VLLM_API_KEY="$(cat "$keyfile")"
  [[ "$VLLM_API_KEY" =~ ^[0-9a-f]{64}$ ]] || die "Invalid key file"
  revision="${MODEL_REVISION:-}"
  if [[ -z "$revision" ]]; then
    revision="$(python3 - "$model" <<'PY'
import json,sys,urllib.request
try:
    with urllib.request.urlopen("https://huggingface.co/api/models/"+sys.argv[1],timeout=30) as r:
        print(json.load(r)["sha"])
except Exception:
    sys.exit("Unable to resolve model revision. Set MODEL_REVISION to its cached full HF commit.")
PY
)"
  fi
  [[ "$revision" =~ ^[a-f0-9]{40}$ ]] || die "Expected a 40-character model commit"
  serving="$image;awq;fp16;ctx=$context;seqs=$seqs;mem=$fraction;eager;gpu=$gpu"
  # sudo may strip environment variables. Pass a private env file to Docker.
  envfile="$(mktemp "$state/.docker-env.XXXXXXXX")"
  trap 'rm -f -- "$envfile"' EXIT
  printf 'VLLM_API_KEY=%s\n' "$VLLM_API_KEY" > "$envfile"
  unset VLLM_API_KEY
  vm_docker run -d --name "$name" --label "$label=1" \
    --label "gateway.model=$model" --label "gateway.port=$port" \
    --label "gateway.revision=$revision" --label "gateway.serving=$serving" \
    --gpus "device=$gpu" --shm-size=2g \
    -p "127.0.0.1:$port:8000" -v ai-gateway-hf:/hf \
    -e HF_HOME=/hf --env-file "$envfile" -e VLLM_NO_USAGE_STATS=1 \
    "$image" --model "$model" --served-model-name "$model" \
    --revision "$revision" --tokenizer-revision "$revision" \
    --host 0.0.0.0 --port 8000 --dtype half --quantization awq \
    --max-model-len "$context" --max-num-seqs "$seqs" \
    --gpu-memory-utilization "$fraction" --enforce-eager --disable-uvicorn-access-log >/dev/null
  rm -f -- "$envfile"
  trap - EXIT
  echo "Starting $model at revision $revision. Initial downloads may take several minutes."
  deadline=$((SECONDS + timeout))
  until python3 - "$port" <<'PY'
import sys,urllib.request
try:
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        "http://127.0.0.1:"+sys.argv[1]+"/health",timeout=3) as r:
        sys.exit(0 if r.status==200 else 1)
except OSError: sys.exit(1)
PY
  do
    running
    (( SECONDS < deadline )) || die "Startup timed out. Inspect logs, then run check. Container left in place."
    sleep 5
  done
fi
python3 - "$port" "$model" "$keyfile" <<'PY'
import json,sys,urllib.request,urllib.error
port,model,keyfile=sys.argv[1:]
base=f"http://127.0.0.1:{port}/v1"
client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
key=open(keyfile).read().strip()
def call(path,payload=None,auth=True):
    headers={"Content-Type":"application/json"}
    if auth: headers["Authorization"]="Bearer "+key
    req=urllib.request.Request(base+path,headers=headers,data=json.dumps(payload).encode() if payload else None)
    with client.open(req,timeout=90) as response: return json.load(response)
try:
    call("/models",auth=False)
except urllib.error.HTTPError as err:
    if err.code not in (401,403): raise
else: sys.exit("Authentication check failed: unauthenticated access succeeded")
if model not in {row["id"] for row in call("/models")["data"]}: sys.exit("Served model ID mismatch")
reply=call("/chat/completions",{"model":model,"messages":[{"role":"user","content":"Reply with OK."}],"max_tokens":16,"temperature":0,"stream":False})
if reply["model"]!=model or not reply["choices"][0]["message"]["content"].strip() or "completion_tokens" not in (reply.get("usage") or {}):
    sys.exit("Invalid chat completion or missing usage")
print("Authenticated completion and usage verified:",model,base)
PY
