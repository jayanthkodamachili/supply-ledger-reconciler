# ADR-003: Quarantine on Mutated event_id Payload Conflicts

## Status
Accepted

## Context
At-least-once delivery in Azure Data Factory, Event Hubs, or ERP connectors frequently replays the same `event_id`. Most retries carry identical payloads and can be collapsed safely. Occasionally, an upstream ERP user edits a PO receipt quantity and re-emits the *same* `event_id` with a different `qty_delta`.

## Decision
Count `COUNT(DISTINCT qty_delta)` per `event_id` in `sql/bronze_to_silver_reconcile.sql`. When `distinct_deltas > 1`, classify the event as `quarantined_conflict`, exclude it from automated Gold balance updates, and report both the conflict count (`253`) and dollar exposure (`$116,029.73`) explicitly in the audit output.

## Alternatives Considered
- **Last-write-wins (`ORDER BY ingest_day DESC`):** Rejected because silently overwriting an inventory ledger entry hides upstream ERP tampering or race conditions.
- **First-write-wins (`DROP DUPLICATES` on `event_id`):** Rejected because it silently discards valid ERP corrections without alerting operations.

## Consequences
- Automated reconciliation stays honest: it never fabricates certainty over conflicting ERP payloads.
- Operations teams receive an exact `$116,029.73` quarantine queue to resolve at the ERP source.
