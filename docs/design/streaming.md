# Follow a streamed chat completion

The existing POST /v1/chat/completions accepts stream=true in JSON. It returns UTF-8 text/event-stream. Leave stream out for a single JSON result. Use the [local example](../../README.md#stream-a-completion) after rebuilding both services.

## From bytes to events

1. In contracts.py, Chat accepts only a JSON boolean for stream. The same authentication, body cap and model allowlist apply to both modes.
2. In providers.py, _post shares URL selection, separate credentials, model rewriting and HTTP status mapping. The upstream must return HTTP 200 and text/event-stream.
3. events() collects data fields up to a blank line. It supports LF and CRLF, joins multiple data lines, ignores comments and handles UTF-8 split across reads. A decoded upstream response has a 4 MiB cumulative limit, including framing.
4. OpenAICompatible.stream validates each chat.completion.chunk against the configured model and a stable completion ID. Only choice zero is supported. Unknown extensions are discarded. A delta may contain an assistant role or text. A terminal finish_reason must be stop, length or content_filter. There is no stream_options support or standalone usage event.
5. In execution.py, Inference.stream awaits one valid frame before sending headers. This preserves HTTP error mapping without waiting for the entire completion. A role-only first frame can commit headers before the first visible text.
6. Inference relays frames in order under the absolute deadline including downstream sends. Only pre-send connection failures can retry within policy. After commitment there is no replacement.

## Success and failure

| Provider behavior | Client observation |
|---|---|
| Throttle before first frame | 429 JSON error |
| Invalid first frame or wrong media type | 502 JSON error |
| Timeout before first frame | 504 JSON error |
| Malformed event, timeout or premature EOF after commitment | HTTP status remains 200, stream ends without [DONE], gateway records stream_incomplete |
| Finish chunk followed by upstream [DONE] | Gateway forwards the success marker once |

Treat missing [DONE] as incomplete. Some SDK iterators end quietly at EOF. Use raw SSE when verifying the marker. Boundary logs the final outcome and elapsed time through ASGI delivery. HTTP 200 alone cannot establish success.

## Reproduce the checks

Run from the repository root with Python 3.12 and the locked dependencies.

```sh
uv run --locked pytest -q
PYTHONPATH=src:. uv run --locked python tests/smoke/socket_smoke.py
```

The deterministic mock emits O and K followed by stop and [DONE]. With max_tokens=1 it emits O followed by length and [DONE]. MOCK_DELAY_MS delays the initial response. MOCK_CHUNK_DELAY_MS delays subsequent JSON events. These are synthetic fragments, independent of model tokenization.

The incremental test blocks the second upstream event until ASGI sends the first. The socket test uses a separate Uvicorn mock with a 100 ms delay and records gateway ASGI sends. Neither measures the client's display time. See the [verification report](../verification.md) for the recorded sample. Run uv run --locked python tests/smoke/tcp_smoke.py to exercise disconnects and saturation on two temporary loopback servers.
