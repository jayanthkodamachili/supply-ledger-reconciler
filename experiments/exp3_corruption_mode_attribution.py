"""Experiment 3: Isolate valuation error by corruption mode (late PO, backdated, duplicates)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from supply_ledger_reconciler.config import load_policy
from supply_ledger_reconciler.reconciler import run_reconciliation
from supply_ledger_reconciler.stream_gen import generate_bronze_stream

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = REPO_ROOT / "docs" / "experiments" / "exp3_corruption_mode_attribution.json"


def run_experiment(policy_path: Path | None = None) -> dict[str, object]:
    policy = policy_path or (REPO_ROOT / "config" / "default_policy.yaml")
    base = load_policy(policy)

    scenarios = [
        (
            "late_po_receipt_only",
            replace(
                base.anomalies,
                backdated_adjustment_rate=0.0,
                duplicate_replay_rate=0.0,
                mutated_payload_conflict_rate=0.0,
            ),
        ),
        (
            "backdated_adjustment_only",
            replace(
                base.anomalies,
                late_receipt_rate=0.0,
                duplicate_replay_rate=0.0,
                mutated_payload_conflict_rate=0.0,
            ),
        ),
        (
            "duplicate_replay_only",
            replace(
                base.anomalies,
                late_receipt_rate=0.0,
                backdated_adjustment_rate=0.0,
            ),
        ),
        ("all_combined", base.anomalies),
    ]

    rows: list[dict[str, object]] = []
    for name, anom in scenarios:
        cfg = replace(base, anomalies=anom)
        stream = generate_bronze_stream(cfg, anomaly_scale=1.0)
        res = run_reconciliation(stream, cfg, lookback_override=14)
        s = res.summary
        rows.append(
            {
                "mode": name,
                "watermark_diverged_lanes": s["watermark_diverged_lanes"],
                "watermark_abs_error_usd": s["watermark_abs_error_usd"],
                "phantom_inventory_usd": s["phantom_inventory_usd"],
                "understated_inventory_usd": s["understated_inventory_usd"],
                "quarantined_conflict_events": s["quarantined_conflict_events"],
                "quarantined_conflict_usd": s["quarantined_conflict_usd"],
            }
        )

    payload = {
        "experiment": "exp3_corruption_mode_attribution",
        "modes": rows,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    print(json.dumps(run_experiment(), indent=2))
