"""Run all four medallion reconciliation experiments and print a compact summary."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from experiments import (  # noqa: E402
    exp1_watermark_vs_bitemporal,
    exp2_lookback_window_tradeoff,
    exp3_corruption_mode_attribution,
    exp4_idempotency_crash_replay,
)


def main() -> int:
    e1 = exp1_watermark_vs_bitemporal.run_experiment()
    e2 = exp2_lookback_window_tradeoff.run_experiment()
    e3 = exp3_corruption_mode_attribution.run_experiment()
    e4 = exp4_idempotency_crash_replay.run_experiment()
    print(
        f"Exp1: Watermark Error=${e1['watermark_abs_error_usd']:,.2f} "
        f"({e1['watermark_diverged_lanes']}/{e1['total_lanes']} lanes) | "
        f"Quarantine={e1['quarantined_conflict_events']} (${e1['quarantined_conflict_usd']:,.2f})"
    )
    print(
        f"Exp2: 3d Lookback Escaped=${e2['lb3_escaped_error_usd']:,.2f} "
        f"({e2['lb3_diverged_lanes']} lanes) | "
        f"Zero-Error Window={e2['min_zero_error_lookback_days']}d"
    )
    print(f"Exp3: Modes audited={len(e3['modes'])}")
    print(
        f"Exp4: Silver Drift={e4['silver_qty_drift_after_crash_replay']} | "
        f"Watermark Extra Drift=${e4['watermark_additional_drift_usd']:,.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
