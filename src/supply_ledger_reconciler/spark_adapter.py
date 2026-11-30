"""Optional PySpark medallion adapter validated strictly prior to importing pyspark.

Exists to bridge the offline ANSI SQL reference semantics to Azure Databricks /
Microsoft Fabric PySpark DataFrames while guaranteeing (per CI Trap 1) that
input schema and lookback validation fire before any optional pyspark import.
"""

from __future__ import annotations

from supply_ledger_reconciler.config import ReconcilerValidationError

REQUIRED_BRONZE_COLUMNS = (
    "event_id",
    "sku_id",
    "warehouse_id",
    "event_type",
    "event_day",
    "ingest_day",
    "qty_delta",
)


def validate_spark_contract(columns: list[str] | tuple[str, ...], lookback_days: int) -> None:
    """Validate Bronze DataFrame columns and lookback window before importing pyspark."""
    missing = [c for c in REQUIRED_BRONZE_COLUMNS if c not in columns]
    if missing:
        raise ReconcilerValidationError(f"Bronze DataFrame missing required columns: {missing}")
    if lookback_days < -1:
        raise ReconcilerValidationError(f"lookback_days must be >= -1, got {lookback_days}")


def reconcile_bronze_spark_df(bronze_df: object, lookback_days: int = 14) -> object:
    """Deduplicate Bronze PySpark DataFrame and quarantine mutated event_id conflicts.

    Validates schema contract and lookback_days BEFORE importing pyspark so
    invalid calls fail immediately even in JVM-free environments.
    """
    cols = getattr(bronze_df, "columns", None)
    if cols is None:
        raise ReconcilerValidationError("bronze_df must expose a .columns attribute")
    validate_spark_contract(list(cols), lookback_days)

    from pyspark.sql import Window  # noqa: PLC0415
    from pyspark.sql import functions as F  # noqa: PLC0415

    sig_win = Window.partitionBy("event_id")
    order_win = Window.partitionBy("event_id").orderBy(F.col("ingest_day").asc())
    enriched = (
        bronze_df.withColumn("distinct_deltas", F.approx_count_distinct("qty_delta").over(sig_win))
        .withColumn("rn", F.row_number().over(order_win))
        .withColumn("arrival_lag_days", F.col("ingest_day") - F.col("event_day"))
        .filter(F.col("rn") == 1)
        .withColumn(
            "silver_status",
            F.when(F.col("distinct_deltas") > 1, F.lit("quarantined_conflict"))
            .when(
                (F.lit(lookback_days) >= 0) & (F.col("arrival_lag_days") > F.lit(lookback_days)),
                F.lit("escaped_beyond_lookback"),
            )
            .otherwise(F.lit("accepted_silver")),
        )
    )
    return enriched
