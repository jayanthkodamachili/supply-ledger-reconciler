# ADR-002: SQLite3 Medallion SQL with Optional Pre-Validated PySpark Adapter

## Status
Accepted

## Context
In enterprise Azure Databricks and Microsoft Fabric environments, Bronze-Silver-Gold pipelines execute in PySpark or Spark SQL. Requiring a JVM and PySpark cluster to run unit tests and verify published numbers breaks zero-setup offline reproducibility and slows down CI.

## Decision
This is a deliberate boring choice:
1. Express the Bronze-Silver-Gold reconciliation semantics in standard PostgreSQL-compatible ANSI SQL (`sql/bronze_to_silver_reconcile.sql`, `sql/gold_divergence_audit.sql`) executed offline via Python's built-in `sqlite3`.
2. Ship an optional `PySpark` adapter (`src/supply_ledger_reconciler/spark_adapter.py`) behind `pip install -e ".[spark]"`. Per CI Trap 1, `reconcile_bronze_spark_df` validates all required Bronze columns and `lookback_days >= -1` *before* importing `pyspark`, pinned by `tests/test_spark_adapter.py` with `pyspark` forced unimportable.

## Alternatives Considered
- **Making `pyspark` a mandatory dependency:** Rejected because JVM startup overhead and missing Java runtimes break minimal offline verification.
- **Omitting Spark integration completely:** Rejected because lakehouse deployments need a concrete contract-checked bridge to PySpark Window functions.

## Consequences
- `make verify` runs JVM-free across Python 3.11, 3.12, and 3.13 in seconds.
- Any caller passing malformed Bronze DataFrames receives an immediate `ReconcilerValidationError` without waiting for a JVM.
