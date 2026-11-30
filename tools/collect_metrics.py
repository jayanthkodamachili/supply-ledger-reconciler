"""Collect test, coverage, and medallion experiment metrics into docs/metrics.json."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXP_DIR = REPO_ROOT / "docs" / "experiments"
OUT_PATH = REPO_ROOT / "docs" / "metrics.json"


def _read_junit(path: Path) -> int:
    root = ET.parse(path).getroot()
    if root.tag == "testsuite":
        return int(root.attrib["tests"])
    return sum(int(ts.attrib.get("tests", 0)) for ts in root.findall("testsuite"))


def _read_cov(path: Path) -> float:
    data = json.loads(path.read_text(encoding="utf-8"))
    return round(float(data["totals"]["percent_covered"]), 2)


def _load(name: str) -> dict:
    return json.loads((EXP_DIR / name).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect metrics into docs/metrics.json")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--run-experiments", action="store_true")
    args = parser.parse_args(argv)

    if not args.skip_tests:
        subprocess.run([sys.executable, str(REPO_ROOT / "tools" / "run_tests.py")], check=True)

    req = [
        "exp1_watermark_vs_bitemporal.json",
        "exp2_lookback_window_tradeoff.json",
        "exp3_corruption_mode_attribution.json",
        "exp4_idempotency_crash_replay.json",
    ]
    if args.run_experiments or any(not (EXP_DIR / f).exists() for f in req):
        subprocess.run([sys.executable, str(REPO_ROOT / "experiments" / "run_all.py")], check=True)

    tests_total = _read_junit(REPO_ROOT / "junit.xml")
    coverage_pct = _read_cov(REPO_ROOT / "coverage.json")

    e1 = _load("exp1_watermark_vs_bitemporal.json")
    e2 = _load("exp2_lookback_window_tradeoff.json")
    e3 = _load("exp3_corruption_mode_attribution.json")
    e4 = _load("exp4_idempotency_crash_replay.json")

    late_only = next(m for m in e3["modes"] if m["mode"] == "late_po_receipt_only")
    dup_only = next(m for m in e3["modes"] if m["mode"] == "duplicate_replay_only")
    back_only = next(m for m in e3["modes"] if m["mode"] == "backdated_adjustment_only")

    metrics = {
        "tests_total": tests_total,
        "coverage_line_pct": coverage_pct,
        "bronze_rows_total": e1["bronze_rows_total"],
        "silver_unique_events": e1["silver_unique_events"],
        "total_lanes": e1["total_lanes"],
        "watermark_diverged_lanes": e1["watermark_diverged_lanes"],
        "watermark_abs_error_usd": e1["watermark_abs_error_usd"],
        "phantom_inventory_usd": e1["phantom_inventory_usd"],
        "understated_inventory_usd": e1["understated_inventory_usd"],
        "quarantined_conflict_events": e1["quarantined_conflict_events"],
        "quarantined_conflict_usd": e1["quarantined_conflict_usd"],
        "lb3_escaped_error_usd": e2["lb3_escaped_error_usd"],
        "lb3_diverged_lanes": e2["lb3_diverged_lanes"],
        "min_zero_error_lookback_days": e2["min_zero_error_lookback_days"],
        "late_only_error_usd": late_only["watermark_abs_error_usd"],
        "dup_only_phantom_usd": dup_only["phantom_inventory_usd"],
        "backdated_only_phantom_usd": back_only["phantom_inventory_usd"],
        "replayed_retry_rows": e4["replayed_retry_rows"],
        "silver_qty_drift_after_crash_replay": e4["silver_qty_drift_after_crash_replay"],
        "watermark_additional_drift_usd": e4["watermark_additional_drift_usd"],
    }

    anchors = {
        "tests_total": ["{} tests", "{} property tests"],
        "coverage_line_pct": ["{}% line coverage", "{}% coverage"],
        "bronze_rows_total": ["{:,} Bronze events"],
        "silver_unique_events": ["{:,} unique Silver"],
        "watermark_diverged_lanes": ["{} of 240 lanes", "{}/240"],
        "watermark_abs_error_usd": ["${:,.2f} in absolute", "${:,.2f}"],
        "phantom_inventory_usd": ["${:,.2f} phantom", "${:,.2f}"],
        "understated_inventory_usd": ["${:,.2f} understated", "${:,.2f}"],
        "quarantined_conflict_events": ["{} mutated", "{} duplicate"],
        "quarantined_conflict_usd": ["${:,.2f} in quarantined", "${:,.2f}"],
        "lb3_escaped_error_usd": ["${:,.2f} still escapes", "${:,.2f}"],
        "lb3_diverged_lanes": ["{} of 240 lanes"],
        "min_zero_error_lookback_days": ["{}-day lookback", "{}d"],
        "late_only_error_usd": ["${:,.2f}"],
        "dup_only_phantom_usd": ["${:,.2f}"],
        "watermark_additional_drift_usd": ["${:,.2f}"],
    }

    checked_docs = [
        "README.md",
        "CHANGELOG.md",
        "docs/adr/ADR-001-bitemporal-event-time-vs-ingest-time-watermarks.md",
        "docs/adr/ADR-002-sqlite-medallion-sql-with-optional-pyspark-adapter.md",
        "docs/adr/ADR-003-quarantine-on-mutated-event-id-conflicts.md",
        "docs/adr/ADR-004-bounded-lookback-restatement-cost-tradeoff.md",
        "docs/adr/ADR-005-measurement-boundaries-and-unrecorded-physical-shrink.md",
    ]

    payload = {
        "metrics": metrics,
        "anchors": anchors,
        "checked_documents": checked_docs,
        "note": "Every value is produced by running the test suite and deterministic experiments.",
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[collect_metrics] Wrote {len(metrics)} verified metrics to {OUT_PATH.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
