"""Experiment 4: Crash-replay idempotency audit (1x vs. 3x Bronze replay)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from supply_ledger_reconciler.config import load_policy
from supply_ledger_reconciler.reconciler import run_reconciliation
from supply_ledger_reconciler.stream_gen import BronzeStream, generate_bronze_stream

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = REPO_ROOT / "docs" / "experiments" / "exp4_idempotency_crash_replay.json"


def run_experiment(policy_path: Path | None = None) -> dict[str, object]:
    policy = policy_path or (REPO_ROOT / "config" / "default_policy.yaml")
    cfg = load_policy(policy)
    stream = generate_bronze_stream(cfg, anomaly_scale=1.0)

    r1 = run_reconciliation(stream, cfg, lookback_override=14)

    # Simulate 2 crash-retry replays landing on subsequent ingestion days
    retries = []
    for offset in (1, 2):
        chunk = stream.events.loc[stream.events["corruption_tag"] == "on_time"].head(1500).copy()
        chunk["event_day"] = chunk["event_day"] + offset
        chunk["ingest_day"] = chunk["ingest_day"] + offset
        chunk["corruption_tag"] = "duplicate_replay"
        retries.append(chunk)

    replayed = BronzeStream(
        lanes=stream.lanes,
        events=pd.concat([stream.events, *retries], ignore_index=True),
    )
    r_crash = run_reconciliation(replayed, cfg, lookback_override=14)

    aligned = r1.gold[["sku_id", "warehouse_id", "bounded_on_hand_qty"]].merge(
        r_crash.gold[["sku_id", "warehouse_id", "bounded_on_hand_qty"]],
        on=["sku_id", "warehouse_id"],
        suffixes=("_before", "_after"),
    )
    silver_drift = round(
        float(
            (aligned["bounded_on_hand_qty_before"] - aligned["bounded_on_hand_qty_after"])
            .abs()
            .sum()
        ),
        2,
    )
    wm_drift_usd = round(
        abs(
            float(r_crash.summary["watermark_abs_error_usd"])
            - float(r1.summary["watermark_abs_error_usd"])
        ),
        2,
    )

    payload = {
        "experiment": "exp4_idempotency_crash_replay",
        "replayed_retry_rows": 3000,
        "silver_qty_drift_after_crash_replay": silver_drift,
        "silver_val_error_after_crash_usd": r_crash.summary["bounded_abs_error_usd"],
        "watermark_error_before_replay_usd": r1.summary["watermark_abs_error_usd"],
        "watermark_error_after_replay_usd": r_crash.summary["watermark_abs_error_usd"],
        "watermark_additional_drift_usd": wm_drift_usd,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    print(json.dumps(run_experiment(), indent=2))
