<p align="center">
  <img src="docs/banner.svg" alt="supply-ledger-reconciler banner" width="100%">
</p>

<p align="center">
  <a href="https://github.com/jayanthkodamachili/supply-ledger-reconciler/actions/workflows/ci.yml"><img src="https://github.com/jayanthkodamachili/supply-ledger-reconciler/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://jayanthkodamachili.github.io/supply-ledger-reconciler/"><img src="https://img.shields.io/badge/Interactive_Explorer-GitHub_Pages-1f6feb" alt="Interactive Explorer"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-60a5fa" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/tests-75%20passed-2dd4bf" alt="Tests">
  <img src="https://img.shields.io/badge/coverage-96.53%25-2dd4bf" alt="Coverage">
  <img src="https://img.shields.io/badge/license-MIT-94a3b8" alt="License: MIT">
</p>

<p align="center">
  <strong>Auditing phantom inventory and understated stock in high-water-mark lakehouse pipelines vs. bitemporal Bronze-Silver-Gold SQL and PySpark reconciliation.</strong>
</p>

<p align="center">
  <a href="https://jayanthkodamachili.github.io/supply-ledger-reconciler/">Interactive GitHub Pages Explorer</a> &middot;
  <a href="docs/adr/">Architecture ADRs</a> &middot;
  <a href="docs/metrics.json">Experiment Receipts</a>
</p>

## The Impossibility

**A daily warehouse inventory snapshot built from latest-timestamp watermarks cannot detect late-arriving purchase order receipts or backdated shipment adjustments, so row counts and freshness checks read green while on-hand balances are silently wrong.**

Four questions this repository answers that a watermark freshness dashboard cannot:

1. How many dollars of phantom and understated inventory accumulate across 240 SKU-warehouse lanes while freshness lag still reports `0.0` days?
2. How much late-arrival valuation error still escapes a 3-day bitemporal restatement window, and what lookback window is actually required to reach `$0.00`?
3. When the same `event_id` arrives twice with *different* `qty_delta` payloads (an ERP edit resend), how much inventory value must be quarantined rather than silently deduplicated?
4. When an ingestion job crashes and replays 3,000 retry rows across subsequent days, how much extra error compounds in a batch-local watermark pipeline vs. a globally idempotent Silver layer?

## The Uncomfortable Numbers

- **Even a 3-day bitemporal restatement window (4.0x compute) fails:** **$1,657,082.04 still escapes** across **239 of 240 lanes**; eliminating late-arrival error requires a **10-day lookback** (11.0x daily reprocessing).
- **253 mutated `event_id` conflicts ($116,029.73 in quarantined exposure)** cannot be auto-resolved by any deduplication rule and require human ERP reconciliation.
- **Naive watermarks report `0.0` days freshness lag while diverging on 240 of 240 lanes**, accumulating **$1,995,594.69 in absolute valuation error** ($27,882.95 phantom overstated + $1,967,711.74 understated) across 53,400 Bronze events (50,000 unique Silver events).
- **Opposite corruption modes mask each other:** Late PO receipts alone cause $2,334,300.15 in understated stock, while duplicate replays alone create $584,559.12 in phantom stock; combined, they partially cancel in aggregate balance checks while leaving every lane wrong.

Every figure in this document is backed by **75 tests**, **96.53% line coverage**, and deterministic offline experiments verified directly against `README.md` by `make verify` in CI.

## Quickstart

Prerequisites: Python 3.11+ (`numpy`, `pandas`, `PyYAML`; JVM-free offline path, optional `[spark]` extra for PySpark).

```bash
git clone https://github.com/jayanthkodamachili/supply-ledger-reconciler.git
cd supply-ledger-reconciler
python3 -m pip install -e .

# Run the Bronze-Silver-Gold reconciliation audit offline (returns exit code 2 when drift > $1,000)
PYTHONPATH=src python3 -m supply_ledger_reconciler.cli audit --policy config/default_policy.yaml

# Run full JVM-free offline verification (hygiene + lint + 75 tests + receipts check)
make verify
```

## 1. Zero Freshness Lag, $1.99M Valuation Error

Executing `sql/bronze_to_silver_reconcile.sql` and `sql/gold_divergence_audit.sql` across 53,400 Bronze events (50,000 unique Silver events across 60 SKUs x 4 warehouses) exposes how high-water-mark ingestion passes freshness monitors while corrupting every lane.

| Metric | Naive Watermark | Bitemporal Silver (14d) |
| :--- | ---: | ---: |
| Reported Freshness Lag | 0.0 days | 0.0 days |
| Diverged SKU-Warehouse Lanes | 240 / 240 | 0 / 240 |
| Phantom Inventory Overstated ($) | $27,882.95 | $0.00 |
| Understated Inventory ($) | $1,967,711.74 | $0.00 |
| **Absolute Valuation Error ($)** | **$1,995,594.69** | **$0.00** |
| Quarantined Mutated `event_id` Conflicts | Silently corrupted | 253 ($116,029.73) |

See [ADR-001](docs/adr/ADR-001-bitemporal-event-time-vs-ingest-time-watermarks.md) and [ADR-003](docs/adr/ADR-003-quarantine-on-mutated-event-id-conflicts.md).

## 2. What It Costs vs. What It Buys: Lookback Window Trade-Off

Sweeping `lookback_window_days` from `0d` to `14d` (`experiments/exp2_lookback_window_tradeoff.py`) prices partition reprocessing overhead against escaped inventory dollars.

| Lookback Window | Compute Multiplier | Escaped Events | Diverged Lanes | Escaped Error ($) |
| :---: | :---: | ---: | :---: | ---: |
| 0d | 1.0x | 1,861 | 240 / 240 | $2,267,883.59 |
| 1d | 2.0x | 1,670 | 240 / 240 | $2,063,088.40 |
| **3d** | **4.0x** | **1,310** | **239 / 240** | **$1,657,082.04** |
| 5d | 6.0x | 951 | 235 / 240 | $1,199,190.43 |
| 7d | 8.0x | 569 | 219 / 240 | $699,745.13 |
| **10d** | **11.0x** | **0** | **0 / 240** | **$0.00** |
| 14d | 15.0x | 0 | 0 / 240 | $0.00 |

See [ADR-004](docs/adr/ADR-004-bounded-lookback-restatement-cost-tradeoff.md).

## 3. Corruption Mode Attribution and Error Cancellation

| Corruption Mode | Diverged Lanes | Phantom ($) | Understated ($) | Abs Error ($) | Quarantined Conflicts |
| :--- | :---: | ---: | ---: | ---: | :---: |
| `late_po_receipt_only` | 240 / 240 | $0.00 | $2,334,300.15 | $2,334,300.15 | 0 ($0.00) |
| `backdated_adjustment_only` | 169 / 240 | $83,134.10 | $16,624.36 | $99,758.46 | 0 ($0.00) |
| `duplicate_replay_only` | 240 / 240 | $584,559.12 | $85,496.11 | $670,055.23 | 264 ($132,416.92) |
| `all_combined` | 240 / 240 | $27,882.95 | $1,967,711.74 | $1,995,594.69 | 253 ($116,029.73) |

## 4. Crash-Replay Idempotency Harness

Replaying 3,000 cross-day crash-retry rows (`experiments/exp4_idempotency_crash_replay.py`) produces **0.0 units** of Silver Gold drift while shifting Naive Watermark valuation error by an additional **$107,989.35**.

## Bugs the Measurement Found

1. **Positional row-order bug in crash-replay drift (`98,262` false drift):** Experiment 4 initially subtracted `r1.gold["bounded_on_hand_qty"] - r_crash.gold["bounded_on_hand_qty"]` without joining on `(sku_id, warehouse_id)`. Because `gold_divergence_audit.sql` sorts by `ABS(watermark_val_error_usd) DESC`, crash retries reordered rows and created a fake 98,262-unit diff while valuation error was `$0.00`. Merging explicitly on lane keys fixed the measurement to `0.0`.
2. **Bounded phantom/understated display zeroing:** The first CLI build hardcoded `$0.00` for bounded Silver phantom and understated rows even at `3d` lookback (`$1,657,082.04` error). Computing `bounded_phantom_usd` and `bounded_understated_usd` directly in `reconciler.py` fixed the table; pinned by `test_bounded_phantom_plus_understated_equals_bounded_abs_error_at_3d_lookback`.

## Architecture

<img src="docs/architecture.svg" alt="supply-ledger-reconciler architecture diagram" width="100%" />

```mermaid-source
flowchart LR
    A[Bronze Immutable Log\n53,400 Events] --> B[Silver Bitemporal SQL\nsql/bronze_to_silver_reconcile.sql]
    B --> C[Quarantine & Lookback\nMutated event_id + 0d-14d Window]
    C --> D[Gold Divergence Audit\nWatermark vs. Bitemporal]
    D --> E[Crash-Replay & Receipts\nJVM-Free CI + PySparkAdapter]
```

## Evidence

### Lookback Trade-Off and Corruption Mode Chart

Generated directly from `docs/metrics.json` and `docs/experiments/*.json` by `tools/render_diagrams.py`:

<img src="docs/screenshots/reconciler_overview.png" alt="Lookback window trade-off and corruption mode phantom vs understated chart" width="100%" />

### Terminal Replay

Captured from live CLI stdout by `tools/record_demo.py` (see [docs/video/manifest.json](docs/video/manifest.json) and [docs/video/demo.mp4](docs/video/demo.mp4)):

<img src="docs/video/demo.gif" alt="CLI terminal replay comparing 14d and 3d lookback windows" width="100%" />

## What This Cannot Measure

Per [ADR-005](docs/adr/ADR-005-measurement-boundaries-and-unrecorded-physical-shrink.md), this offline lakehouse reconciler cannot detect unrecorded physical store shrink (theft/mispicks with zero electronic event), real Databricks/Fabric DBU cloud billing (we publish machine-independent `reprocess_multiplier` ratios instead), or upstream scanner clock skew where `event_day > ingest_day`.

## Layout, Exit Codes, and Reproduction

- `0` (`EXIT_RECONCILED`): Watermark valuation error is within `divergence_alert_usd`.
- `2` (`EXIT_DIVERGENCE_DETECTED`): Valuation divergence exceeds the policy threshold (default `$1,000.00`).
- `1` (`EXIT_RUNTIME_ERROR`): Invalid policy, schema violation, or missing file.

Run `make verify` to execute `hygiene`, `lint`, `test` (75 tests, 96.53% line coverage, JVM-free), and `receipts` (matching short anchor phrases directly against `README.md`).

## Tech Stack and ADRs

| Technology | Role | Why Chosen Here |
| :--- | :--- | :--- |
| **PostgreSQL-compatible ANSI SQL + SQLite3** | `sql/schema.sql`, `sql/bronze_to_silver_reconcile.sql`, `sql/gold_divergence_audit.sql` | Executes bitemporal window deduplication, quarantine logic, and Gold diffs offline with zero DB setup |
| **Optional PySpark Adapter (`[spark]`)** | `src/supply_ledger_reconciler/spark_adapter.py` | Bridges directly to Databricks/Fabric while validating Bronze schemas *before* importing `pyspark` (CI Trap 1) |
| **Python 3.11 + NumPy + Pandas + PyYAML** | 53.4k-event Bronze generator, crash-replay harness, CLI | Reproduces all 4 medallion experiments deterministically offline |
| **Docker + Bash + Makefile + GitHub Actions** | `Dockerfile`, `scripts/run_reconcile.sh`, `.github/workflows/ci.yml` | Guarantees JVM-free one-command `make verify` across Python 3.11, 3.12, and 3.13 |

- [ADR-001: Bitemporal Event-Time vs. Ingest-Time Watermarks](docs/adr/ADR-001-bitemporal-event-time-vs-ingest-time-watermarks.md)
- [ADR-002: SQLite3 Medallion SQL with Optional Pre-Validated PySpark Adapter](docs/adr/ADR-002-sqlite-medallion-sql-with-optional-pyspark-adapter.md)
- [ADR-003: Quarantine on Mutated event_id Payload Conflicts](docs/adr/ADR-003-quarantine-on-mutated-event-id-conflicts.md)
- [ADR-004: Bounded Lookback Restatement Window Cost Trade-Off](docs/adr/ADR-004-bounded-lookback-restatement-cost-tradeoff.md)
- [ADR-005: Measurement Boundaries and Unrecorded Physical Shrink](docs/adr/ADR-005-measurement-boundaries-and-unrecorded-physical-shrink.md)

## The Pivot and Future Work

**Intentionally out of scope (The Pivot):** Live Delta Lake `MERGE INTO` Z-order compaction benchmarks and physical cycle-count shrink prediction are excluded from v1. Trigger condition: Bronze daily volume exceeding 10M events/day where partition-overwrite compute exceeds Delta merge cost.

Next steps for v2:
- **Adaptive per-feed lookback windows:** Apply a 10-day lookback only to `po_receipt` and `backdated_adjustment` partitions while keeping high-volume `pos_sale` partitions at a 2-day window.
- **First metric to watch in production:** Weekly ratio of `quarantined_conflict_usd` to total received PO dollars; any spike above 0.25% signals an upstream ERP connector retry bug.
