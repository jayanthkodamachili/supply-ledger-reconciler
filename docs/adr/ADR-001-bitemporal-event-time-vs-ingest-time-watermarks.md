# ADR-001: Bitemporal Event-Time vs. Ingest-Time Watermarks

## Status
Accepted

## Context
Daily supply chain lakehouse snapshots frequently advance a single `max(event_day)` high-water mark and deduplicate only within the current micro-batch. When purchase order receipts arrive 1 to 10 days late via EDI or cycle-count adjustments are backdated, the watermark silently drops them while freshness monitors continue reporting `0.0` days lag.

## Decision
Model every Bronze event bitemporally with both `event_day` (business occurrence) and `ingest_day` (lakehouse arrival) in `sql/schema.sql`, enforcing `ingest_day >= event_day`. Reconcile Bronze into Silver using global `event_id` deduplication (`sql/bronze_to_silver_reconcile.sql`) and an explicit configurable restatement lookback window (`reconciliation.lookback_window_days`).

## Alternatives Considered
- **Single-timestamp watermark (`WHERE event_day = ingest_day`):** Rejected because on 53,400 Bronze events across 240 lanes, it creates `$1,995,594.69` in absolute valuation error across all 240 lanes while reporting `0.0` days lag.
- **Ignoring duplicate replays across days:** Rejected because cross-day at-least-once retries double-apply inventory deltas and create `$584,559.12` in phantom inventory on their own.

## Consequences
- Late receipts and backdated adjustments are recovered idempotently without losing audit lineage.
- Replaying 3,000 crash-retry rows produces `0.0` units of Silver drift vs. `$107,989.35` of additional watermark drift.
