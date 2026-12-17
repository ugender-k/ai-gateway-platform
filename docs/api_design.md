# Chat completions API contract

One deployment exposes its configured ID and gateway-default. Authorization uses a single local bearer key.

| Path | Behavior |
|---|---|
| GET /healthz | Process is alive, no upstream dependency |
| GET /readyz | Configuration validated and client initialized, no paid inference probe |
| GET /v1/models | Authenticated list of permitted IDs in an OpenAI list envelope |
| POST /v1/chat/completions | Authenticated single text completion via a configured alias or pin |

Accept a nonempty model and nonempty messages with system, user or assistant roles and string content. Support optional bounded temperature, positive capped max_tokens and a strict boolean stream. Reject tools, media, multiple completions and unsupported fields. Never accept a client-provided upstream URL.

Return id, object, created, resolved model, indexed assistant choice, finish reason and usage when reported. Missing usage is unknown. Echo a gateway-generated X-Request-ID on all responses. Use an error object containing message, type, param and code. Strip upstream bodies from errors.

Reserved status 403 is for future policy denials. Current mappings include 400 invalid or unsupported, 401 invalid credential, 404 unknown model, 413 oversized input, 429 throttled, 502 malformed upstream response, 503 unavailable and 504 deadline expired. Map framework validation errors explicitly. SSE uses data frames and [DONE] only on successful completion.


Require application/json. Request body cap defaults to 1 MiB, messages to 1–256, temperature to 0–2 if supplied and max_tokens to 1–4096 with default 256. False or omitted stream returns JSON. True selects [SSE](design/streaming.md). Errors are intentionally generic. The upstream model must match the configured served ID. Usage is omitted when unknown. Provider extensions are stripped. A single shared wire adapter covers mock and vLLM.

For non-streaming requests the 30 second default deadline covers request parsing through gateway response construction, excluding downstream socket flush. Counters are process-local by status. Structured completion logs include ID, provider type, attempts, elapsed milliseconds and status count. They are not durable accounting.
