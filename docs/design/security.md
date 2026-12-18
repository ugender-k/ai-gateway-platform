# Trust boundaries

Only operators configure destination URLs and credentials. Separate gateway bearer keys from upstream credentials. Reject unauthorized requests before provider work. Bind local development listeners to loopback. Keep secrets out of images, committed configuration, logs, traces, exception bodies and fixtures.

Resolve organizational roles and model access server-side. Scope cache keys by tenant, policy, model revision, generation options, tool schema and canonical input using a keyed digest. Apply TTL and invalidate on incompatible changes. Disable reuse for sensitive, stateful or stochastic work unless explicitly authorized.

Cap request bytes before parsing, bound generation and enforce provider-specific limits. Add PII checks and output validation before enabling approved sampling. Audit policy changes and key rotation. Agent tools require independent authorization. Test cross-tenant access, telemetry canaries and invalid output handling.

## Optional text screening

Set `GATEWAY_SCREENING` on the gateway. The default `off` preserves existing behavior. Mode `input` checks each message before admission, cache lookup or dispatch. Mode `full` also checks assistant content before forwarding or caching. It rejects streaming up front with HTTP 400 because sensitive text can cross chunk boundaries. Use input mode for SSE when input screening alone is appropriate.

Detection applies NFKC normalization to a temporary copy and searches for common email addresses, bearer strings, selected key prefixes and private key headers. The detector can miss obfuscated or split strings and can reject harmless examples. It does not cover all personal data, inspect tool calls or prevent prompt injection. No prompt or completion sampling is enabled.

Blocked input returns 400. Blocked output returns 422 after settling confirmed usage. Neither response echoes the matched text. Unknown usage follows normal reconciliation. Keep the service private and enforce upstream request limits, including for feedback, which does not consume the inference quota.
