"""Property tests for crash-replay idempotency, corruption isolation, and scale invariance."""

from __future__ import annotations

import unittest

import pandas as pd

from supply_ledger_reconciler.config import parse_policy_dict
from supply_ledger_reconciler.reconciler import run_reconciliation
from supply_ledger_reconciler.stream_gen import BronzeStream, generate_bronze_stream
from tests.test_config import _valid_raw


class TestInvariantsAndCrashReplay(unittest.TestCase):
    def setUp(self) -> None:
        raw = _valid_raw()
        raw["stream"]["base_events"] = 3000
        self.cfg = parse_policy_dict(raw)

    def test_shuffling_bronze_event_arrival_order_preserves_unbounded_gold_balances(self) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=1.0)
        r_orig = run_reconciliation(stream, self.cfg, lookback_override=-1)
        shuffled = stream.events.sample(frac=1.0, random_state=99).reset_index(drop=True)
        r_shuf = run_reconciliation(
            BronzeStream(stream.lanes, shuffled), self.cfg, lookback_override=-1
        )
        pd.testing.assert_frame_equal(
            r_orig.gold[["sku_id", "warehouse_id", "true_on_hand_qty"]].sort_values(
                ["sku_id", "warehouse_id"]
            ).reset_index(drop=True),
            r_shuf.gold[["sku_id", "warehouse_id", "true_on_hand_qty"]].sort_values(
                ["sku_id", "warehouse_id"]
            ).reset_index(drop=True),
        )

    def test_zero_late_rate_and_zero_backdated_rate_leaves_only_duplicate_drift(self) -> None:
        raw = _valid_raw()
        raw["anomalies"]["late_receipt_rate"] = 0.0
        raw["anomalies"]["backdated_adjustment_rate"] = 0.0
        cfg = parse_policy_dict(raw)
        stream = generate_bronze_stream(cfg)
        res = run_reconciliation(stream, cfg, lookback_override=0)
        self.assertEqual(res.summary["escaped_beyond_lookback_events"], 0)
        self.assertEqual(res.summary["bounded_abs_error_usd"], 0.0)

    def test_zero_duplicate_rate_eliminates_all_quarantined_conflicts(self) -> None:
        raw = _valid_raw()
        raw["anomalies"]["duplicate_replay_rate"] = 0.0
        cfg = parse_policy_dict(raw)
        res = run_reconciliation(generate_bronze_stream(cfg), cfg)
        self.assertEqual(res.summary["quarantined_conflict_events"], 0)
        self.assertEqual(res.summary["quarantined_conflict_usd"], 0.0)

    def test_zero_mutated_conflict_rate_eliminates_quarantine_while_keeping_duplicates(
        self,
    ) -> None:
        raw = _valid_raw()
        raw["anomalies"]["mutated_payload_conflict_rate"] = 0.0
        cfg = parse_policy_dict(raw)
        stream = generate_bronze_stream(cfg)
        res = run_reconciliation(stream, cfg)
        self.assertGreater(len(stream.events), cfg.stream.base_events)
        self.assertEqual(res.summary["quarantined_conflict_events"], 0)

    def test_higher_anomaly_scale_increases_watermark_valuation_error(self) -> None:
        r_low = run_reconciliation(generate_bronze_stream(self.cfg, anomaly_scale=0.2), self.cfg)
        r_high = run_reconciliation(generate_bronze_stream(self.cfg, anomaly_scale=1.5), self.cfg)
        self.assertGreater(
            float(r_high.summary["watermark_abs_error_usd"]),
            float(r_low.summary["watermark_abs_error_usd"]),
        )

    def test_replaying_cross_day_duplicates_twice_compounds_watermark_error_but_not_silver(
        self,
    ) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=1.0)
        r1 = run_reconciliation(stream, self.cfg, lookback_override=14)
        extra = stream.events.loc[stream.events["corruption_tag"] == "on_time"].head(120).copy()
        extra["event_day"] = extra["event_day"] + 2
        extra["ingest_day"] = extra["ingest_day"] + 2
        extra["corruption_tag"] = "duplicate_replay"
        stream2 = BronzeStream(stream.lanes, pd.concat([stream.events, extra], ignore_index=True))
        r2 = run_reconciliation(stream2, self.cfg, lookback_override=14)
        self.assertEqual(r2.summary["bounded_abs_error_usd"], 0.0)
        self.assertNotEqual(
            r1.summary["watermark_abs_error_usd"], r2.summary["watermark_abs_error_usd"]
        )

    def test_silver_status_values_are_strictly_from_known_enum(self) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=1.0)
        res = run_reconciliation(stream, self.cfg, lookback_override=3)
        allowed = {"accepted_silver", "quarantined_conflict", "escaped_beyond_lookback"}
        self.assertTrue(set(res.silver["silver_status"].unique()).issubset(allowed))

    def test_all_silver_rows_have_non_negative_arrival_lag(self) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=1.0)
        res = run_reconciliation(stream, self.cfg, lookback_override=5)
        self.assertTrue((res.silver["arrival_lag_days"] >= 0).all())

    def test_quarantined_conflict_usd_is_non_negative(self) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=1.0)
        res = run_reconciliation(stream, self.cfg)
        self.assertGreaterEqual(float(res.summary["quarantined_conflict_usd"]), 0.0)

    def test_gold_output_is_sorted_descending_by_abs_watermark_valuation_error(self) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=1.0)
        res = run_reconciliation(stream, self.cfg)
        errs = res.gold["watermark_val_error_usd"].abs().to_numpy()
        self.assertTrue(all(a >= b for a, b in zip(errs, errs[1:])))


if __name__ == "__main__":
    unittest.main()
