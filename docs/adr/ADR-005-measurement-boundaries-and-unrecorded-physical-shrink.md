# ADR-005: Measurement Boundaries and Unrecorded Physical Shrink

## Status
Accepted

## Context
Bitemporal Silver-to-Gold reconciliation eliminates pipeline-induced inventory drift, but a software ledger cannot observe physical warehouse reality that never generated an electronic event.

## Decision
Record clearly which claims survive on live lakehouse telemetry and which require physical warehouse controls:

### Claims that survive identically on live lakehouses
1. **Zero-lag false confidence:** High-water-mark freshness monitors read `0.0` days lag even when 100% of SKU-warehouse lanes carry wrong balances (`$1,995,594.69` here).
2. **Error cancellation hazard:** Phantom inventory from duplicate replays (`$584,559.12`) and backdated adjustments (`$83,134.10`) partially cancels understated inventory from late PO receipts (`$2,334,300.15`), masking both defects in aggregate balance totals.
3. **Quarantine necessity:** Mutated `event_id` conflicts (`253` events, `$116,029.73`) cannot be auto-resolved safely by any deduplication rule.

### Claims this repository deliberately cannot measure offline
1. **Unrecorded physical shrink (theft, mispicks, unmarked damage):** If 12 units vanish from a bin with zero POS or adjustment event, both watermark and bitemporal ledgers report the same phantom on-hand balance until a physical cycle count posts an adjustment.
2. **Distributed Delta Lake / Spark shuffle skew and cloud I/O latency:** Reprocessing cost is measured as a machine-independent partition multiplier (`reprocess_multiplier`), not wall-clock Databricks DBU billing.
3. **Cross-system clock skew:** Our schema assumes `ingest_day >= event_day`; misconfigured warehouse scanners with future clocks require clock-skew clamping before Bronze ingestion.

## Consequences
- Every published compute figure is a machine-independent count or ratio.
- Physical shrink detection remains explicitly paired with scheduled cycle-count feeds.
