# Decision Rules Flowchart

```mermaid
flowchart TD
    A["Primary forecast + Consensus forecast"] --> B["Compute alignment metrics"]
    B --> C{"Missing / invalid path?"}
    C -->|Yes| D["BREAKDOWN_STATE"]
    C -->|No| E{"Strong agreement?"}
    E -->|Yes| F["PRIMARY_WITH_CONSENSUS_SUPPORT"]
    E -->|No| G{"Divergence or regime mismatch?"}
    G -->|No| H["PRIMARY_LOCK"]
    G -->|Yes| I{"Consensus quality > Primary quality + 15 and shadow rate healthy?"}
    I -->|Yes| J["CONSENSUS_CANDIDATE"]
    I -->|No| K["DIVERGENCE_MONITOR"]
    D --> L["shadow_mode=true; no execution override"]
    F --> L
    H --> L
    J --> L
    K --> L
```

## Rule Notes

- `PRIMARY_LOCK` is the conservative default.
- `PRIMARY_WITH_CONSENSUS_SUPPORT` can improve observability but does not raise trade size.
- `DIVERGENCE_MONITOR` means watch closer, not trade differently.
- `CONSENSUS_CANDIDATE` is evidence for future review only.
- `BREAKDOWN_STATE` is the safe fallback when either forecast path is missing or invalid.
