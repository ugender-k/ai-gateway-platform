# Model and dataset plan

Pilot 200 [GSM8K](https://github.com/openai/grade-school-math) training examples, 200 labeled [SST-2](https://huggingface.co/datasets/nyu-mll/glue) training examples and 200 seeded synthetic tasks. Use normalized final numeric equality, exact class labels and deterministic task validators respectively. Freeze output parsers before scoring. Treat unparsable outputs as failures.

Profile [Qwen2.5 1.5B](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) and [7B Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct) sequentially, 1200 planned pilot calls. Check available VRAM and supported precision first. Record quantization as part of identity. Add Gemma only after matching existing vLLM benchmark configurations. Verify dataset and model licenses before redistribution.

Record revision, split, stable example ID, template family, prompt hash, decoding settings, seed, tokenizer, serving configuration and evaluator version. Group duplicates and near-duplicates before splitting. Hold out entire synthetic templates. Keep pilot data out of final testing. Use only labeled splits and avoid repeated tuning on public evaluation examples. Approved SWE cases later require isolated execution and task-level outcomes.
