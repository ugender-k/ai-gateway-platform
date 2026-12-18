# Research and industry evidence

Reviewed on 16 December 2026. These are design references. No published result has been reproduced here.

| Primary source | Design implication |
|---|---|
| [LiteLLM routing](https://docs.litellm.ai/docs/routing) and [source](https://github.com/BerriAI/litellm) | Measure shared usage lookup overhead against simple dispatch |
| [Portkey](https://github.com/Portkey-AI/gateway) | Separate configurable fallback from retries and count attempts |
| [Helicone](https://github.com/Helicone/helicone) and [gateway](https://github.com/Helicone/ai-gateway) | Connect observable attempts to evaluation records |
| [OpenRouter](https://openrouter.ai/docs/features/provider-routing) | Distinguish provider selection from model identity |
| [Envoy](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking) | Bound active work and retries during overload |
| [FrugalGPT](https://arxiv.org/abs/2305.05176) | Compare escalation with one-shot routing and charge all stages |
| [RouteLLM](https://arxiv.org/abs/2406.18665) and [source](https://github.com/lm-sys/RouteLLM) | Contrast pairwise preference prediction with task correctness |
| [RouterBench](https://arxiv.org/abs/2403.12031) and [source](https://github.com/withmartian/routerbench) | Reuse paired model outcomes for offline comparison |
| [Unified routing and cascading](https://arxiv.org/abs/2410.10347) | Distinguish pre-dispatch choice from post-generation escalation |
| [Rethinking predictive modeling](https://arxiv.org/abs/2505.12601) | Include nearest neighbors before complex classifiers |
| [Dynamic LLM Routers are Often Misguided](https://arxiv.org/abs/2610.02762) | Test the incremental value of selection against matched-cost random mixtures |
| [Li et al.](https://arxiv.org/abs/1003.0146) | Consider contextual exploration only with logged actions and feedback assumptions |

The pilot compares routing policies on paired model outputs. Its simulated costs cannot establish how routing changes resource demand under concurrent inference. See the [technical report](technical_report.md) for the experimental design and limits.
