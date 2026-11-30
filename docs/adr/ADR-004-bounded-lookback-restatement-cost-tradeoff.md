# ADR-004: Bounded Lookback Restatement Window Cost Trade-Off

## Status
Accepted

## Context
Replaying the entire Bronze table from day zero on every daily run guarantees zero late-arrival error, but scales linearly with table history (`O(H)` compute). Bounding daily restatement to a fixed lookback window (`L` days) caps compute at `(L + 1)x` daily volume, but any event arriving later than `L` days escapes reconciliation.

## Decision
Parameterize `reconciliation.lookback_window_days` in `config/default_policy.yaml` and sweep `0d` through `14d` in Experiment 2 (`exp2_lookback_window_tradeoff.json`) so teams price compute cost against escaped valuation dollars explicitly.

## Alternatives Considered
- **Hardcoding a 3-day restatement window:** Rejected because Experiment 2 proves that a 3-day lookback (4.0x compute) still leaks `$1,657,082.04` across `239` of `240` lanes when EDI receipts arrive up to 10 days late.
- **Unbounded full-history rebuilds by default:** Expensive on multi-year lakehouses; `10d` achieves `$0.00` escaped error at `11.0x` daily compute on this stream, and `14d` provides a 4-day safety buffer.

## Consequences
- Platform engineers can size Fabric/Databricks partition-overwrite windows from measured arrival-lag percentiles rather than guesswork.
