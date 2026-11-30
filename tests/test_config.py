"""Property tests for YAML reconciliation policy validation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml

from supply_ledger_reconciler.config import (
    ReconcilerValidationError,
    load_policy,
    parse_policy_dict,
)

DEFAULT_POLICY = Path(__file__).resolve().parents[1] / "config" / "default_policy.yaml"


def _valid_raw() -> dict:
    return {
        "seed": 303,
        "stream": {
            "num_skus": 10,
            "num_warehouses": 3,
            "horizon_days": 30,
            "base_events": 1200,
            "start_date": "2025-07-01",
        },
        "anomalies": {
            "late_receipt_rate": 0.14,
            "max_late_days": 10,
            "backdated_adjustment_rate": 0.06,
            "duplicate_replay_rate": 0.07,
            "mutated_payload_conflict_rate": 0.08,
        },
        "reconciliation": {
            "lookback_window_days": 14,
            "divergence_alert_usd": 1000.0,
        },
    }


class TestConfigValidation(unittest.TestCase):
    def test_default_policy_loads_with_240_lanes_and_50000_base_events(self) -> None:
        cfg = load_policy(DEFAULT_POLICY)
        self.assertEqual(cfg.stream.num_skus * cfg.stream.num_warehouses, 240)
        self.assertEqual(cfg.stream.base_events, 50000)

    def test_missing_policy_file_raises_validation_error(self) -> None:
        with self.assertRaises(ReconcilerValidationError):
            load_policy("/nonexistent/policy.yaml")

    def test_non_mapping_root_raises_validation_error(self) -> None:
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(["not", "a", "dict"])  # type: ignore[arg-type]

    def test_missing_required_section_raises_validation_error(self) -> None:
        raw = _valid_raw()
        del raw["anomalies"]
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_zero_skus_is_rejected(self) -> None:
        raw = _valid_raw()
        raw["stream"]["num_skus"] = 0
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_zero_warehouses_is_rejected(self) -> None:
        raw = _valid_raw()
        raw["stream"]["num_warehouses"] = 0
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_zero_horizon_days_is_rejected(self) -> None:
        raw = _valid_raw()
        raw["stream"]["horizon_days"] = 0
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_probability_above_one_is_rejected(self) -> None:
        raw = _valid_raw()
        raw["anomalies"]["late_receipt_rate"] = 1.2
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_negative_probability_is_rejected(self) -> None:
        raw = _valid_raw()
        raw["anomalies"]["duplicate_replay_rate"] = -0.05
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_zero_max_late_days_is_rejected(self) -> None:
        raw = _valid_raw()
        raw["anomalies"]["max_late_days"] = 0
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_negative_lookback_window_is_rejected(self) -> None:
        raw = _valid_raw()
        raw["reconciliation"]["lookback_window_days"] = -2
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_null_lookback_window_parses_as_unbounded(self) -> None:
        raw = _valid_raw()
        raw["reconciliation"]["lookback_window_days"] = None
        cfg = parse_policy_dict(raw)
        self.assertIsNone(cfg.reconciliation.lookback_window_days)

    def test_negative_divergence_alert_usd_is_rejected(self) -> None:
        raw = _valid_raw()
        raw["reconciliation"]["divergence_alert_usd"] = -1.0
        with self.assertRaises(ReconcilerValidationError):
            parse_policy_dict(raw)

    def test_load_policy_from_temp_file_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "p.yaml"
            p.write_text(yaml.safe_dump(_valid_raw()), encoding="utf-8")
            cfg = load_policy(p)
            self.assertEqual(cfg.seed, 303)

    def test_zero_lookback_window_is_accepted(self) -> None:
        raw = _valid_raw()
        raw["reconciliation"]["lookback_window_days"] = 0
        cfg = parse_policy_dict(raw)
        self.assertEqual(cfg.reconciliation.lookback_window_days, 0)


if __name__ == "__main__":
    unittest.main()
