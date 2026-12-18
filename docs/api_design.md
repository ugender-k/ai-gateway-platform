# Chat completions API contract

One deployment exposes its configured ID and gateway-default. Authorization uses a local bearer key or a tenant key in shared accounting mode.

| Path | Behavior |
|---|---|
| GET /healthz | Process is alive, no upstream dependency |
| GET /readyz | Configuration validated and client initialized, no paid inference probe |
| GET /v1/models | Authenticated list of permitted IDs in an OpenAI list envelope |
| POST /v1/feedback | Optional tenant-scoped rating for a settled generation |
| POST /v1/chat/completions | Authenticated single text completion via a configured alias or pin |

Accept a nonempty model and nonempty messages with system, user or assistant roles and string content. Support optional bounded temperature, positive capped max_tokens and a strict boolean stream. Reject tools, media, multiple completions and unsupported fields. Never accept a client-provided upstream URL.

Return id, object, created, resolved model, indexed assistant choice, finish reason and usage when reported. Missing usage is unknown. Echo a gateway-generated X-Request-ID on all responses. Use an error object containing message, type, param and code. Strip upstream bodies from errors.

Reserved status 403 is for future policy denials. Current mappings include 400 invalid or unsupported, 401 invalid credential, 404 unknown model, 413 oversized input, 429 throttled, 502 malformed upstream response, 503 unavailable and 504 deadline expired. Map framework validation errors explicitly. SSE uses data frames and [DONE] only on successful completion.


Require application/json. Request body cap defaults to 1 MiB, messages to 1–256, temperature to 0–2 if supplied and max_tokens to 1–4096 with default 256. False or omitted stream returns JSON. True selects [SSE](design/streaming.md). Errors are intentionally generic. The upstream model must match the configured served ID. Usage is omitted when unknown. Provider extensions are stripped. A single shared wire adapter covers mock and vLLM.

For non-streaming requests the 30 second default deadline covers request parsing through gateway response construction, excluding downstream socket flush. Counters are process-local by status. Structured completion logs include ID, provider type, attempts, elapsed milliseconds and status count. They are not durable accounting.

## Optional feedback

Use shared accounting, run the [migration](design/accounting.md) before deployment and set `GATEWAY_FEEDBACK=true`. The feature defaults to off. The local single-key stack does not store ratings. Use the chat response's X-Request-ID rather than the provider completion ID.

```sh
curl -i "$GATEWAY_URL/v1/feedback" \
  -H "Authorization: Bearer $TENANT_KEY" \
  -H "Content-Type: application/json" \
  -d "{\"request_id\":\"$CHAT_REQUEST_ID\",\"rating\":1}"
```

Only integer ratings 1 and -1 are accepted. The endpoint rejects comments, supplied tenant IDs and other extra fields. The JSON body limit is 1,024 bytes or the configured gateway limit, whichever is smaller.

| HTTP status | Meaning |
|---|---|
| 204 | First submission or identical retry |
| 400 / 413 | Invalid or oversized request |
| 401 / 403 | Authentication or authorization failed |
| 404 | Disabled, unknown, ineligible or another tenant's request |
| 409 | A different rating was already recorded |
| 503 | Store unavailable or deadline expired |

Requests become eligible at settlement when the provider completed a nonempty response with confirmed positive generation and no policy block. This includes completed streams. Settlement precedes final downstream delivery, so eligibility cannot prove client receipt. Feedback does not trigger inference, billing, training or immediate routing changes.
