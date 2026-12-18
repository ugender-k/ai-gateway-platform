# Sequential model profiling on the GPU VM

The profiling command runs on the same machine as the operator-controlled vLLM server. It uses only loopback, checks the advertised model ID and requires a new output file. Check available GPU memory, precision, model terms and the serving configuration before starting. No cloud provisioning or model downloads are included.

## Prepare the workload once

Run from the project root with Python 3.12 and uv. Use a fresh working directory for each study. This creates 200 deterministic synthetic arithmetic and comparison cases. They are a pilot, separate from the simulated routing matrix.

```sh
uv sync --locked --python 3.12
mkdir -p benchmarks/raw_results/vm-pilot
cd_run=benchmarks/raw_results/vm-pilot
uv run --locked python -m benchmarks.pilot --out "$cd_run/cases.jsonl"
```

Optional approved GSM8K and SST-2 pilot rows must have id, split set to pilot, task set to gsm8k or sst2, template, prompt and string gold. For GSM8K ask for a final line ending in #### followed by the number. Store normalized decimal gold. For SST-2 require the exact lowercase label positive or negative. Keep source splits, hashes and template families with the study. Do not use pilot prompts for final testing.

## Start the Docker server on a 16 GiB VM

Run from the project root on Linux with Docker GPU support, nvidia-smi, Bash and Python 3. Both presets use Qwen2.5 Instruct AWQ checkpoints. These are quantized variants of the models in the original plan. Record their results separately from unquantized baselines.

```bash
bash scripts/vllm-vm.sh start small
eval "$(bash scripts/vllm-vm.sh env)"
```

The launcher uses the previously selected vllm/vllm-openai:v0.31.0 image, one GPU, 4,096 context tokens, four sequences, eager mode and 80% VRAM. These are starting settings. If port 8000 is occupied, prefix start with PORT=8001. Run check for another synthetic completion, logs to follow startup or status to inspect settings. Set MODEL_REVISION to a known full checkpoint hash to repeat a run. Otherwise the launcher resolves the repository head on Hugging Face and pins both tokenizer and model. The ai-gateway-hf Docker volume persists across model changes.

Run both scripts as your normal VM user from the same writable working directory. The launcher uses Docker directly when available, otherwise it calls sudo docker. Set DOCKER_SUDO=always to force that choice. The key is stored in $PWD/.config/ai-gateway-vllm/api-key with directory mode 700 and file mode 600. Docker receives the key through a temporary private environment file. For a previously started launcher container, run `bash scripts/vllm-vm.sh import-key` and then `bash scripts/vllm-vm.sh check`. Existing different keys are never overwritten. The old key file is left untouched. Docker administrators can read it. Never share docker inspect output or shell environment dumps. The gateway's own GATEWAY_KEY must be separate. The env command is for the same VM shell and exports the provider URL, model ID, credentials and profiling metadata. Re-run it after each model change. Use --port "$PORT" for the profiler.

After the first run finishes, switch checkpoints explicitly.

```bash
bash scripts/vllm-vm.sh stop
bash scripts/vllm-vm.sh start large
eval "$(bash scripts/vllm-vm.sh env)"
```

For the Mac, forward a separate local port with `ssh -N -L 127.0.0.1:18001:127.0.0.1:8000 user@vm`. Use http://127.0.0.1:18001/v1 with a native gateway and securely supply the VM key as UPSTREAM_KEY. The stock Compose gateway is mock-only. Do not expose the Docker port publicly.

## Run one model at a time

Serve the first model locally. Set MODEL to the exact served ID, REVISION to the weights revision, TOKENIZER to its revision, and SERVING to a stable, nonsecret configuration identifier. Record hardware, vLLM build, precision, quantization, scheduler limits and batching settings separately. If authentication is required, provide PROFILE_API_KEY through the VM environment only.

```sh
uv run --locked python -m benchmarks.profile \
  --manifest "$cd_run/cases.jsonl" --out "$cd_run/small.jsonl" \
  --model "${MODEL:?}" --revision "${REVISION:?}" \
  --tokenizer "${TOKENIZER:?}" --serving "${SERVING:?}" \
  --max-tokens 256 --port 8000
```

After the small run, switch to the larger deployment, update the four identifiers and repeat with large.jsonl. The planned models are Qwen2.5 1.5B and 7B Instruct. Stop if the VM cannot support the chosen configuration. Repeat in reverse order in another directory for a separate temporal block.

```sh
uv run --locked python -m benchmarks.pilot \
  --pair "$cd_run/small.jsonl" "$cd_run/large.jsonl" \
  --out "$cd_run/paired.jsonl"
```

The join checks matching workload hashes, evaluator and decoding configuration. It rejects duplicate IDs and flags missing counterparts. Reconcile both runs against the original manifest because an ID missing from both files cannot appear in the union. No prompt or answer text is written in result rows. Protect the original manifest and hashes. HTTP or parsing errors are retained. Authentication, missing endpoint or transport failure stops a run with its partial evidence preserved.

## What remains unmeasured

Client latency includes request handling and validation. The profiler leaves gpu_ms null. To estimate GPU demand collect occupied-device time independently over aligned, isolated workload windows with known batching and failures. Do not substitute wall time or sum overlapping request latencies. Profile rows are not automatically promoted to live routing policy. Compare against the [evaluation plan](../../research/experimental_design.md) before using real evidence.

## Standalone VM shortcut

Copy scripts/vllm-pilot.sh beside the trusted vllm-vm.sh launcher on the VM. With the small model already running, execute `bash vllm-pilot.sh small`. Keep the output directory. After a successful run switch with `bash vllm-vm.sh stop` then `bash vllm-vm.sh start large` and run `bash vllm-pilot.sh large` from the same working directory. The client needs Bash and Python 3 only. It obtains the key locally from the launcher. Each run makes 200 sequential synthetic calls and writes vm-pilot/{small,large}.jsonl and separate summaries. Retain cases.jsonl locally and compare manifest hashes. Existing runs are protected. Pass a new directory as argument two for a fresh block.

Accuracy requires exact numeric or yes/no text after trimming whitespace. Additional explanation fails this format check even when the final answer is correct. Latency covers valid responses including HTTP overhead. No GPU utilization or resource savings are inferred.

## Investigating the 1.5B comparison result

With the original VM working directory, cases.jsonl and the small checkpoint running, place check-comparisons.sh beside vllm-vm.sh and run `bash check-comparisons.sh vm-pilot`. This sends 100 new comparison requests and writes comparison-check.json separately. If small.jsonl exists, the script checks the original configuration and compares strict flags. It reports strict matches, labels matched after ignoring case and one optional trailing punctuation mark (. ! ?), opposite labels and unparsed responses. It stores no raw response content. This diagnostic is a rerun, not a retrospective regrade. Never replace the original numbers with diagnostic scores.

## Expanded paired VM pilot

Copy `scripts/vllm-benchmark.sh` beside the existing `vllm-vm.sh`. Stay in the same VM working directory for the key and run as the normal user. Prepare once with internet access. Check the active model before starting. If small is already serving, skip its start.

```bash
bash vllm-benchmark.sh prepare
bash vllm-vm.sh start small
bash vllm-benchmark.sh small
bash vllm-vm.sh stop
bash vllm-vm.sh start large
bash vllm-benchmark.sh large
bash vllm-benchmark.sh compare
```

Check each command before switching. Stop large after the run if no longer needed. Keep the private case file on the VM. Transfer only `vm-benchmark/results.zip`, containing source metadata, per-case measurements, load samples and comparison. Existing model files are protected from reruns. For a fresh pair pass the same new directory as the second argument to every benchmark command. Keep partial evidence when diagnosing failures.

The seeded pilot samples 200 GSM8K train rows and 100 unique sentences per label from the first 400 SST-2 train rows, then shuffles with the original 200 synthetic cases. SST-2 is a balanced convenience sample. Source hashes identify downloaded bytes including when no revision header exists. Model passes share a manifest, temperature zero, seed 1729 and 512-token cap. One warmup precedes serial scoring. Count errors and truncations as wrong. GSM8K requires a final line starting with #### and a numerically equal answer. Addition uses exact integer text. Class labels use trimmed exact text, with lowercase and one optional trailing punctuation mark scored separately. The earlier nonstreaming pilot used a different cap and remains separate.

Each load window submits the same 12 tutorial prompts at 1, 2 or 4 workers with natural stopping. Each request opens a loopback connection. TTFT ends at first nonempty content. Latency includes stream completion. Percentiles use nearest rank on complete streams with usage. Throughput divides confirmed completion tokens by elapsed window seconds. Inspect failures and length finishes before interpreting it. GPU samples use nvidia-smi at roughly half-second intervals during load only. Missing counters remain null. These device-wide readings and small windows cannot establish per-request GPU cost, sustained capacity or gateway overhead. Compare only under similar background load and review prefix caching and run order effects.

## Diagnose answer formatting

Keep the original VM directory, manifest, cases and both load files. Replace the client with the updated `scripts/vllm-benchmark.sh`. Run the matching command once per active model in either order, switching models with the launcher between commands.

```bash
bash vllm-benchmark.sh diagnose-large
# After switching to small
bash vllm-benchmark.sh diagnose-small
```

Each run repeats the first 40 shuffled GSM8K cases and all 300 classification cases. It verifies the original model revision and serving settings. The two new files `vm-benchmark/large-diagnostic.json` and `vm-benchmark/small-diagnostic.json` contain counts, selection hashes and run metadata. Existing results are preserved. Only transfer those two files. A failed request aborts the diagnostic.

Math diagnostics distinguish the original strict match, alternative numeric matches, wrong numbers, truncation and unparsed text. The alternative parser accepts a standalone number, boxed number or explicit answer on the last line. Unparsed answers remain unresolved. The rerun cannot recover historical answers or replace the original scores. See [pilot analysis](../../research/vm_pilot.md).

## Private GSM8K review

For the original public training examples only, run the updated client from the same VM working directory with the original 1.5B profile active. Keep the original cases, manifest, small load file and small diagnostic file in place.

```bash
bash vllm-benchmark.sh capture-small
```

The command checks the profile and selection digest, then generates 40 new responses. It writes `vm-benchmark/small-gsm8k-private.json` with owner-only access. Each record contains the final 400 characters at most, a clipping flag, case and prompt identifiers, timing, finish reason, original diagnostic classification and candidate numeric extraction. Keep this file private. Copy it only to an ignored local review location. The command refuses to overwrite a previous capture and never adds it to the comparison archive.

Review the final answer independently of the candidate field and gold label. Mark ambiguous or clipped answers unresolved when context is insufficient. Inspect disagreements with the candidate before comparing the reviewed number with the gold value. The candidate accepts standalone numbers, explicit answer phrases, selected units and boxed LaTeX. It skips truncated completions and avoids guessing from trailing digits in prose. Do not use these development cases for independent validation.

## Numeric parser validation

Keep the original manifest, cases and load files. With each matching profile active, run `bash vllm-benchmark.sh validate-small` or `bash vllm-benchmark.sh validate-large`. Each runs the last 160 GSM8K prompts in original manifest order, skipping the first 40 used for parser development. The commands leave previous scores unchanged.

Transfer only `vm-benchmark/small-gsm8k-validation.json` and `vm-benchmark/large-gsm8k-validation.json`. Each contains the numeric-v2 counts, selection hash and profile metadata. Match, wrong, unparsed and truncated are mutually exclusive. Strict correct is a separate comparison on the same outputs. Absent categories have zero observations. Review extraction reliability independently before adopting this metric.

To verify the reruns, place the two aggregate files alongside the original archive and run the analyzer from the repository root.

```sh
uv run --locked python -m benchmarks.analyze scripts/results.zip --validation-dir scripts --out benchmarks/raw_results/recomputed
```

The analyzer checks both model profiles and the SHA-256 digest of the ordered 160 case IDs reconstructed from the original rows. It checks category totals before writing `math-validation.json`. The original pilot JSON and chart use only the archive.

## Direct inference capacity

Copy [vllm-capacity.sh](../../scripts/vllm-capacity.sh) beside the existing Linux launcher. Keep the same VM working directory, use the normal user and reserve the GPU for this experiment. Stop the launcher-managed container first if it is already running. Confirm each command completes before switching models.

```bash
MAX_NUM_SEQS=16 bash vllm-vm.sh start small
bash vllm-capacity.sh small
bash vllm-vm.sh stop
MAX_NUM_SEQS=16 bash vllm-vm.sh start large
bash vllm-capacity.sh large
bash vllm-capacity.sh compare
```

Transfer only `vm-capacity/capacity-results.zip`. Stop the last server if no longer needed. Rerun the same client command after interruption to resume completed windows with identical metadata. Use a fresh directory for a new experiment. To repeat with four scheduler slots, set MAX_NUM_SEQS=4 at each start and append `vm-capacity-control` to **all three** capacity commands. Keep the archives separate. If 16 slots fail to start, inspect launcher logs before changing settings.

The direct client uses one warmup per invocation, then three seeded randomized blocks. Each exercises both 128 and 512 output tokens at 1, 2, 4, 8 and 16 workers. Each window sends 16 requests with distinct IDs on fresh loopback connections. The synthetic stress workload requests ignore_eos and checks returned token counts. Across both profiles this targets 960 measured requests and 307,200 generated tokens. No semantic grading applies. The two models run sequentially. Repeated windows within a process share server state and are not independent cold starts.

Throughput counts confirmed completion tokens over the measured window. The three-run median requires all three windows to have complete, on-target responses. Inspect failures and off-target counts separately. First-token timing starts at request preparation and ends at first nonempty content. Client TPOT approximates (last content time minus first content time) divided by (reported completion tokens minus one). Chunk grouping and hidden special tokens can bias this estimate. Each 16-request nearest-rank P95 is the maximum. Worker count sets an upper bound on client overlap. At 16 workers the window is one burst, so the sweep alone cannot establish sustained production capacity.

The monitor samples vLLM /metrics and nvidia-smi roughly twice per second. Compare observed client overlap with sampled running and waiting counts. KV usage is a fraction. Preemptions use counter differences. Mean queue time requires the queue histogram count to advance by exactly 16. Missing or reset counters yield null. Sampling and asynchronous export may miss short queues. GPU measurements are device-wide. Do not infer per-request cost or gateway overhead from these direct measurements.

## Queueing follow-up

The [initial sweep](../../research/capacity.md) stopped at the server slot count. The updated client supports three 96-request windows for each of 8, 16 and 32 workers, always targeting 512 tokens. Each 32-worker window now has three waves. Use the existing 16-slot server for the active model first. If large is active, run these commands in order.

```bash
bash vllm-capacity.sh queue16-large
bash vllm-vm.sh stop
MAX_NUM_SEQS=16 bash vllm-vm.sh start small
bash vllm-capacity.sh queue16-small
bash vllm-capacity.sh queue16-compare
```

Keep `vm-queue16/queue16-results.zip` separate from the initial sweep. For the matched scheduler control, start each profile with MAX_NUM_SEQS=32 and use queue32-small, queue32-large and queue32-compare. That produces `vm-queue32/queue32-results.zip`. If startup fails, retain the logs locally and do not change other settings during comparison. Summaries use queue-time deltas only when the counter advances by 96. Use the capacity analyzer on each archive with a separate output directory.

Compare 32-client throughput, running counts, wait time and first-content latency at the two server limits. If raising the limit relieves waiting and improves throughput, the earlier ceiling was scheduler-dependent. If the higher limit still yields a plateau, investigate the client, host, device and virtualization before attributing a cause. These are closed-loop workloads.
