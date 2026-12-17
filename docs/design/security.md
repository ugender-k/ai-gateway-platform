# Trust boundaries

Only operators configure destination URLs and credentials. Separate gateway bearer keys from upstream credentials. Reject unauthorized requests before provider work. Bind local development listeners to loopback. Keep secrets out of images, committed configuration, logs, traces, exception bodies and fixtures.

Resolve organizational roles and model access server-side. Scope cache keys by tenant, policy, model revision, generation options, tool schema and canonical input using a keyed digest. Apply TTL and invalidate on incompatible changes. Disable reuse for sensitive, stateful or stochastic work unless explicitly authorized.

Cap request bytes before parsing, bound generation and enforce provider-specific limits. Add PII checks and output validation before enabling approved sampling. Audit policy changes and key rotation. Agent tools require independent authorization. Test cross-tenant access, telemetry canaries and invalid output handling.
