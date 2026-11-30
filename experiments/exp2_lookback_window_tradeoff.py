"""Experiment 2: Lookback restatement window sweep (reprocessing cost vs. escaped dollars)."""

from __future__ import annotations

import json
from pathlib import Path

from supply_ledger_reconciler.config import load_policy
from supply_ledger_reconciler.reconciler import run_reconciliation
from supply_ledger_reconciler.stream_gen import generate_bronze_stream

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = REPO_ROOT / "docs" / "experiments" / "exp2_lookback_window_tradeoff.json"
LOOKBACK_GRID = (0, 1, 3, 5, 7, 10, 14)


def run_experiment(policy_path: Path | None = None) -> dict[str, object]:
    policy = policy_path or (REPO_ROOT / "config" / "default_policy.yaml")
    cfg = load_policy(policy)
    stream = generate_bronze_stream(cfg, anomaly_scale=1.0)

    rows: list[dict[str, object]] = []
    for lb in LOOKBACK_GRID:
        res = run_reconciliation(stream, cfg, lookback_override=lb)
        s = res.summary
        rows.append(
            {
                "lookback_days": lb,
                "reprocess_multiplier": s["reprocess_multiplier"],
                "escaped_events": s["escaped_beyond_lookback_events"],
                "diverged_lanes": s["bounded_diverged_lanes"],
                "escaped_val_error_usd": s["bounded_abs_error_usd"],
            }
        )

    lb3 = next(r for r in rows if r["lookback_days"] == 3)
    first_zero = next((r for r in rows if float(r["escaped_val_error_usd"]) == 0.0), None)
    payload = {
        "experiment": "exp2_lookback_window_tradeoff",
        "lb3_escaped_error_usd": lb3["escaped_val_error_usd"],
        "lb3_diverged_lanes": lb3["diverged_lanes"],
        "lb3_reprocess_multiplier": lb3["reprocess_multiplier"],
        "min_zero_error_lookback_days": first_zero["lookback_days"] if first_zero else None,
        "sweep": rows,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    print(json.dumps(run_experiment(), indent=2))
