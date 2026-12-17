# Request lifecycle

The diagram describes the target flow. The default mock stack uses local configuration and worker-local admission.

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant S as State
    participant R as Router
    participant P as Deployment
    C->>G: Request
    G->>G: Assign ID, deadline, authenticate and validate
    G->>S: Check admission and scoped cache
    alt Valid hit
        G-->>C: Authorized cached response
    else Miss
        G->>R: Features, policy and live state
        R-->>G: Eligible plan or rejection
        alt Infeasible or reservation denied
            G-->>C: Explicit error
        else Eligible
            G->>S: Reserve before dispatch
            S-->>G: Reservation confirmed
            G->>P: Capped attempt
            alt Valid response
                P-->>G: Response or chunks
                G-->>C: Forward output
            else Failed attempt
                G->>G: Check commitment, execution certainty and deadline
                G-->>C: Error or incomplete stream if terminal
            end
            G->>S: Settle or retain uncertain charges
        end
    end
    G->>G: Release leases and finalize metadata
```

One logical request can have multiple attempts. Record policy version, deployment, attempt ID, exclusion reasons and deadline remaining. Before any new attempt repeat admission checks for remaining spend, health and time. A client disconnect cancels local work and closes upstream transport. Provider execution may continue. Track unresolved charges until reconciliation. See [failure policy](../design/reliability.md).
