"""SQLite3 medallion engine executing Bronze-Silver-Gold bitemporal SQL.

Exists to run sql/bronze_to_silver_reconcile.sql and sql/gold_divergence_audit.sql
offline against the Bronze event stream, measure phantom inventory vs. silent
negative stock, price bounded lookback restatement costs, and verify crash-replay
idempotency.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from supply_ledger_reconciler.config import ReconcilerConfig, ReconcilerValidationError
from supply_ledger_reconciler.stream_gen import BronzeStream

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


@dataclass(frozen=True)
class ReconciliationResult:
    silver: pd.DataFrame
    gold: pd.DataFrame
    summary: dict[str, object]


def _connect(db_path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _read_sql(filename: str) -> str:
    p = SQL_DIR / filename
    if not p.exists():
        raise ReconcilerValidationError(f"Missing required SQL file: {p}")
    return p.read_text(encoding="utf-8")


def run_reconciliation(
    stream: BronzeStream,
    config: ReconcilerConfig,
    lookback_override: int | None = None,
    db_path: str | Path = ":memory:",
) -> ReconciliationResult:
    """Load Bronze events into SQL, run Silver/Gold reconciliation, and summarize drift."""
    if stream.lanes.empty or stream.events.empty:
        raise ReconcilerValidationError("BronzeStream must contain non-empty lanes and events")

    eff_lb = (
        lookback_override
        if lookback_override is not None
        else config.reconciliation.lookback_window_days
    )
    if eff_lb is not None and eff_lb < -1:
        raise ReconcilerValidationError(f"lookback_override must be >= -1, got {eff_lb}")
    sql_lb = -1 if eff_lb is None else int(eff_lb)

    conn = _connect(db_path)
    try:
        conn.executescript(_read_sql("schema.sql"))
        stream.lanes.to_sql("sku_warehouse_lanes", conn, if_exists="append", index=False)
        stream.events.to_sql("bronze_events", conn, if_exists="append", index=False)

        silver = pd.read_sql_query(
            _read_sql("bronze_to_silver_reconcile.sql"),
            conn,
            params={"lookback_days": sql_lb},
        )
        gold = pd.read_sql_query(
            _read_sql("gold_divergence_audit.sql"),
            conn,
            params={"lookback_days": sql_lb},
        )
    finally:
        conn.close()

    total_lanes = int(len(gold))
    wm_diverged = gold.loc[gold["watermark_qty_error"] != 0]
    bd_diverged = gold.loc[gold["bounded_qty_error"] != 0]

    # Phantom inventory: watermark overstates on-hand qty (> true_on_hand_qty)
    phantom_val = round(
        float(gold.loc[gold["watermark_val_error_usd"] > 0, "watermark_val_error_usd"].sum()), 2
    )
    # Understated inventory: watermark understates on-hand qty (< true_on_hand_qty)
    understated_val = round(
        float(
            gold.loc[gold["watermark_val_error_usd"] < 0, "watermark_val_error_usd"].abs().sum()
        ),
        2,
    )
    wm_abs_err = round(float(gold["watermark_val_error_usd"].abs().sum()), 2)
    bd_abs_err = round(float(gold["bounded_val_error_usd"].abs().sum()), 2)
    bd_phantom = round(
        float(gold.loc[gold["bounded_val_error_usd"] > 0, "bounded_val_error_usd"].sum()), 2
    )
    bd_understated = round(
        float(gold.loc[gold["bounded_val_error_usd"] < 0, "bounded_val_error_usd"].abs().sum()),
        2,
    )

    silent_negative_lanes = int((gold["watermark_on_hand_qty"] < 0).sum())
    quarantined_rows = silver.loc[silver["silver_status"] == "quarantined_conflict"]
    escaped_rows = silver.loc[silver["silver_status"] == "escaped_beyond_lookback"]

    # Dollar exposure of quarantined mutated-payload conflicts
    q_merged = quarantined_rows.merge(
        stream.lanes[["sku_id", "warehouse_id", "unit_cost_usd"]],
        on=["sku_id", "warehouse_id"],
        how="left",
    )
    quarantined_usd = round(
        float((q_merged["qty_delta"].abs() * q_merged["unit_cost_usd"]).sum()), 2
    )

    # Reprocessing cost proxy: rows scanned per day under bounded lookback window
    horizon = max(1, config.stream.horizon_days)
    reprocess_multiplier = (
        round(float(min(horizon, sql_lb + 1)), 2) if sql_lb >= 0 else float(horizon)
    )

    summary = {
        "bronze_rows_total": int(len(stream.events)),
        "silver_unique_events": int(len(silver)),
        "quarantined_conflict_events": int(len(quarantined_rows)),
        "quarantined_conflict_usd": quarantined_usd,
        "escaped_beyond_lookback_events": int(len(escaped_rows)),
        "lookback_window_days": sql_lb,
        "reprocess_multiplier": reprocess_multiplier,
        "total_lanes": total_lanes,
        "watermark_diverged_lanes": int(len(wm_diverged)),
        "bounded_diverged_lanes": int(len(bd_diverged)),
        "silent_negative_lanes": silent_negative_lanes,
        "watermark_freshness_lag_days": 0.0,
        "phantom_inventory_usd": phantom_val,
        "understated_inventory_usd": understated_val,
        "watermark_abs_error_usd": wm_abs_err,
        "bounded_abs_error_usd": bd_abs_err,
        "bounded_phantom_usd": bd_phantom,
        "bounded_understated_usd": bd_understated,
    }
    return ReconciliationResult(silver=silver, gold=gold, summary=summary)
