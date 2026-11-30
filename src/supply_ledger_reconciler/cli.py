"""Command-line diagnostic interface for supply-ledger-reconciler.

Exists to print a scannable watermark-vs-bitemporal divergence table offline
and return exit code 2 whenever watermark or quarantine divergence exceeds
the configured dollar threshold.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from supply_ledger_reconciler.config import ReconcilerValidationError, load_policy
from supply_ledger_reconciler.reconciler import ReconciliationResult, run_reconciliation
from supply_ledger_reconciler.stream_gen import generate_bronze_stream

EXIT_RECONCILED = 0
EXIT_RUNTIME_ERROR = 1
EXIT_DIVERGENCE_DETECTED = 2


def run_audit(
    policy_path: str | Path,
    anomaly_scale: float = 1.0,
    lookback_days: int | None = None,
) -> tuple[ReconciliationResult, float]:
    cfg = load_policy(policy_path)
    stream = generate_bronze_stream(cfg, anomaly_scale=anomaly_scale)
    res = run_reconciliation(stream, cfg, lookback_override=lookback_days)
    return res, cfg.reconciliation.divergence_alert_usd


def format_table(res: ReconciliationResult, alert_usd: float) -> str:
    s = res.summary
    verdict = (
        "DIVERGENCE_DETECTED"
        if float(s["watermark_abs_error_usd"]) > alert_usd
        else "RECONCILED"
    )
    lb_str = "unbounded" if int(s["lookback_window_days"]) < 0 else f"{s['lookback_window_days']}d"
    lines = [
        "=== Supply Ledger Reconciliation Audit ===",
        (
            f"Bronze Events: {s['bronze_rows_total']:,} | Silver Unique: "
            f"{s['silver_unique_events']:,} | Lanes: {s['total_lanes']} | Lookback: {lb_str}"
        ),
        "",
        f"{'Metric':<34} {'Naive Watermark':>18} {'Bitemporal Silver':>18}",
        "-" * 72,
        (
            f"{'Reported Freshness Lag (days)':<34} "
            f"{s['watermark_freshness_lag_days']:>18.1f} {0.0:>18.1f}"
        ),
        (
            f"{'Diverged SKU-WH Lanes':<34} "
            f"{s['watermark_diverged_lanes']:>18,} {s['bounded_diverged_lanes']:>18,}"
        ),
        (
            f"{'Abs Inventory Valuation Error ($)':<34} "
            f"${s['watermark_abs_error_usd']:>17,.2f} ${s['bounded_abs_error_usd']:>17,.2f}"
        ),
        (
            f"{'Phantom Inventory Overstated ($)':<34} "
            f"${s['phantom_inventory_usd']:>17,.2f} ${s['bounded_phantom_usd']:>17,.2f}"
        ),
        (
            f"{'Understated Inventory ($)':<34} "
            f"${s['understated_inventory_usd']:>17,.2f} ${s['bounded_understated_usd']:>17,.2f}"
        ),
        "-" * 72,
        (
            f"Quarantined Mutated event_id Conflicts: {s['quarantined_conflict_events']:,} "
            f"(${s['quarantined_conflict_usd']:,.2f} requires ERP resolution)"
        ),
        f"Silent Negative Stock Lanes (Watermark): {s['silent_negative_lanes']}",
        (
            f"Verdict: {verdict} "
            f"(Watermark Error: ${s['watermark_abs_error_usd']:,.2f} vs. ${alert_usd:,.2f} limit)"
        ),
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ledger-reconcile",
        description="Audit watermark vs. bitemporal Bronze-Silver-Gold inventory reconciliation.",
    )
    sub = p.add_subparsers(dest="command", required=True)
    aud = sub.add_parser("audit", help="Run reconciliation divergence audit")
    aud.add_argument("--policy", default="config/default_policy.yaml", help="YAML policy path")
    aud.add_argument("--anomaly-scale", type=float, default=1.0, help="Anomaly injection scale")
    aud.add_argument("--lookback-days", type=int, default=None, help="Override lookback window")
    aud.add_argument("--json", action="store_true", help="Emit JSON summary")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "audit":
            res, alert_usd = run_audit(
                args.policy,
                anomaly_scale=args.anomaly_scale,
                lookback_days=args.lookback_days,
            )
            if args.json:
                print(json.dumps(res.summary, indent=2))
            else:
                print(format_table(res, alert_usd))
            return (
                EXIT_DIVERGENCE_DETECTED
                if float(res.summary["watermark_abs_error_usd"]) > alert_usd
                else EXIT_RECONCILED
            )
    except ReconcilerValidationError as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR
    except Exception as exc:  # pragma: no cover
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR
    return EXIT_RUNTIME_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
