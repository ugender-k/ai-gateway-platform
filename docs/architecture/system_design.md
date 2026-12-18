# Request lifecycle

The default route maps a public alias to one configured deployment. The
predictor is evaluated offline. The exact cache is limited to eligible local
mock requests. Shared accounting disables that cache.

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant R as Redis
    participant L as SQL ledger
    participant P as Provider
    C->>G: Authenticated chat request
    G->>G: Validate, screen if enabled, admit locally
    opt Shared mode
        G->>R: Acquire lease and check limits
        G->>L: Reserve capped generation
    end
    alt Denied
        G-->>C: Reject before provider dispatch
    else Authorized
        G->>P: Send capped request
        alt Buffered response
            P-->>G: Completion and usage
            G->>G: Validate and apply output policy
            G->>L: Settle known usage in shared mode
            G-->>C: Reply or policy error
        else Stream
            P-->>G: Incremental chunks
            G-->>C: Forward committed chunks
            alt Confirmed usage and complete stream
                G->>L: Settle and append outbox event in shared mode
                G-->>C: Terminal marker
            else Interrupted after dispatch
                G->>G: Retain uncertain hold in shared mode
            end
        end
    end
    opt Shared lease acquired
        G->>R: Release lease on normal cleanup
    end
```

Full output screening rejects streaming before dispatch. Local streams can
finish without reported usage. A committed stream cannot transparently
restart. A terminating process may leave a lease to expire, and a SQL hold
can outlive that lease. See [accounting](../design/accounting.md) and
[replica replacement](../guides/replica-lifecycle.md).

One logical request can have multiple attempts. Record policy version, deployment, attempt ID, exclusion reasons and deadline remaining. Before any new attempt repeat admission checks for remaining spend, health and time. A client disconnect cancels local work and closes upstream transport. Provider execution may continue. Track unresolved charges until reconciliation. See [failure policy](../design/reliability.md).
