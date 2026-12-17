# Gateway foundations

The local stack gives an OpenAI SDK client a single endpoint for model discovery and text completions. The gateway authenticates callers, resolves the public model alias and forwards requests to a separate HTTP provider. Using a separate mock process exercises transport errors and connection reuse without a GPU.

## Request contract

| Boundary | Expected behavior | Test |
|---|---|---|
| Discovery | Return the models available to the authenticated caller | [SDK smoke](../../tests/smoke/sdk_smoke.py) |
| Validation | Reject malformed input or unsupported models before dispatch | [Gateway tests](../../tests/integration/test_gateway.py) |
| Provider | Map the alias to an upstream model and isolate upstream credentials | [Gateway tests](../../tests/integration/test_gateway.py) |
| Streaming | Forward partial output and release capacity on disconnect | [TCP smoke](../../tests/smoke/tcp_smoke.py) |
| Admission | Bound active work and the waiting queue | [Control tests](../../tests/unit/test_control.py) |

The default mock configuration uses a static route. A shared budget adds a durable reservation for each attempt. Once streaming output is committed, the gateway cannot silently replace the response with another attempt.

See the [API contract](../api_design.md), [reliability rules](../design/reliability.md), [deployment guide](../guides/deployment.md) and [verification report](../verification.md).
