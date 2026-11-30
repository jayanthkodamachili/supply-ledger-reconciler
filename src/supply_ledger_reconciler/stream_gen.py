"""Seeded deterministic Bronze supply-chain event stream generator.

Exists to produce a realistic 50,000+ event Bronze stream across SKU-warehouse
lanes containing late-arriving PO receipts, backdated cycle-count adjustments,
at-least-once duplicate replays, and mutated-payload event_id conflicts.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from supply_ledger_reconciler.config import ReconcilerConfig, ReconcilerValidationError


@dataclass(frozen=True)
class BronzeStream:
    lanes: pd.DataFrame
    events: pd.DataFrame


def generate_bronze_stream(
    config: ReconcilerConfig,
    anomaly_scale: float = 1.0,
) -> BronzeStream:
    """Generate deterministic SKU-warehouse lanes and Bronze inventory events."""
    if anomaly_scale < 0.0:
        raise ReconcilerValidationError(f"anomaly_scale must be >= 0.0, got {anomaly_scale}")

    rng = np.random.default_rng(config.seed)
    n_skus = config.stream.num_skus
    n_wh = config.stream.num_warehouses
    h_days = config.stream.horizon_days
    base_n = config.stream.base_events

    lane_rows = []
    for s in range(n_skus):
        cost = round(float(rng.uniform(8.0, 65.0)), 2)
        for w in range(n_wh):
            lane_rows.append(
                {
                    "sku_id": f"SKU-{s + 1:03d}",
                    "warehouse_id": f"WH-{w + 1:02d}",
                    "unit_cost_usd": cost,
                    "opening_qty": int(rng.integers(180, 520)),
                }
            )
    lanes_df = pd.DataFrame(lane_rows)
    n_lanes = len(lanes_df)

    lane_idx = rng.integers(0, n_lanes, size=base_n)
    sku_ids = lanes_df["sku_id"].to_numpy()[lane_idx]
    wh_ids = lanes_df["warehouse_id"].to_numpy()[lane_idx]

    # Event types: 68% pos_sale, 22% po_receipt, 10% backdated_adjustment
    u_type = rng.random(base_n)
    ev_types = np.where(
        u_type < 0.68,
        "pos_sale",
        np.where(u_type < 0.90, "po_receipt", "backdated_adjustment"),
    )

    event_days = rng.integers(0, h_days, size=base_n)
    ingest_days = event_days.copy()
    tags = np.full(base_n, "on_time", dtype=object)

    # Inject late-arriving PO receipts (1 to max_late_days after event_day)
    late_prob = min(1.0, config.anomalies.late_receipt_rate * anomaly_scale)
    is_late_po = (ev_types == "po_receipt") & (rng.random(base_n) < late_prob)
    late_lag = rng.integers(1, config.anomalies.max_late_days + 1, size=base_n)
    ingest_days = np.where(is_late_po, event_days + late_lag, ingest_days)
    tags = np.where(is_late_po, "late_po_receipt", tags)

    # Inject backdated adjustments arriving 1 to max_late_days after event_day
    back_prob = min(1.0, config.anomalies.backdated_adjustment_rate * anomaly_scale)
    is_backdated = (ev_types == "backdated_adjustment") & (rng.random(base_n) < back_prob)
    back_lag = rng.integers(1, config.anomalies.max_late_days + 1, size=base_n)
    ingest_days = np.where(is_backdated, event_days + back_lag, ingest_days)
    tags = np.where(is_backdated, "backdated_adjustment", tags)

    # Quantities: POS sales negative, PO receipts positive, adjustments mostly negative shrink/return
    pos_qty = -rng.integers(1, 14, size=base_n)
    po_qty = rng.integers(15, 75, size=base_n)
    adj_sign = np.where(rng.random(base_n) < 0.75, -1, 1)
    adj_qty = adj_sign * rng.integers(3, 28, size=base_n)

    qty_delta = np.where(
        ev_types == "pos_sale",
        pos_qty,
        np.where(ev_types == "po_receipt", po_qty, adj_qty),
    )

    event_ids = [f"EVT-{i + 1:07d}" for i in range(base_n)]
    base_df = pd.DataFrame(
        {
            "event_id": event_ids,
            "sku_id": sku_ids,
            "warehouse_id": wh_ids,
            "event_type": ev_types,
            "event_day": event_days,
            "ingest_day": ingest_days,
            "qty_delta": qty_delta,
            "corruption_tag": tags,
        }
    )

    # Inject at-least-once duplicate replays (exact retries + mutated payload conflicts)
    dup_prob = min(1.0, config.anomalies.duplicate_replay_rate * anomaly_scale)
    dup_mask = (base_df["event_day"] == base_df["ingest_day"]) & (rng.random(base_n) < dup_prob)
    dups = base_df.loc[dup_mask].copy()
    if not dups.empty:
        # Cross-day retry arrives on ingest_day + 1
        # Keep event_day == ingest_day on retries that re-hit the watermark micro-batch
        dups["corruption_tag"] = "duplicate_replay"
        mut_prob = min(1.0, config.anomalies.mutated_payload_conflict_rate * anomaly_scale)
        is_mut = rng.random(len(dups)) < mut_prob
        shift = rng.choice([-7, -4, 5, 9], size=len(dups))
        dups.loc[is_mut, "qty_delta"] = dups.loc[is_mut, "qty_delta"] + shift[is_mut]
        dups.loc[is_mut, "corruption_tag"] = "mutated_payload_conflict"
        # Advance ingest_day by 1 so naive per-batch dedup double-applies cross-day retries
        cross_day = ~is_mut
        dups.loc[cross_day, "event_day"] = dups.loc[cross_day, "event_day"] + 1
        dups.loc[cross_day, "ingest_day"] = dups.loc[cross_day, "ingest_day"] + 1

    all_events = pd.concat([base_df, dups], ignore_index=True)
    return BronzeStream(lanes=lanes_df, events=all_events)
