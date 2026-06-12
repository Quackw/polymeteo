# Agent Control Plane

## Agent can do autonomously
- audits of live/nightly contour health
- Telegram card improvements and wording cleanup
- integration of analytical modules into the canonical nightly package
- monitoring/report generation
- shadow/challenger benchmarking
- Decision Lab synthesis and next-step recommendations
- preview-only gate logging and reporting

## Agent may only propose
- changing the forecast champion
- changing thresholds or guardrails in a way that changes decision policy
- promoting any layer from shadow to preview/canary/live
- widening actionability for cities or regimes

## Agent must not do
- direct live trading actions
- autonomous order placement
- bypassing guardrails because a signal “looks strong”
- silently enabling challenger models in the live path

## Working rule
- If a change affects live actionability, the agent stops at proposal/report level.
- If a change only improves observability, nightly analytics, or preview-only enforcement, the agent may implement it autonomously.
