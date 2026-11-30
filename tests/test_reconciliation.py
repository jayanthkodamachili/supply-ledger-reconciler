"""Property tests for bitemporal reconciliation, lookback windows, and crash replay."""

from __future__ import annotations

import unittest

import pandas as pd

from supply_ledger_reconciler.config import parse_policy_dict
from supply_ledger_reconciler.reconciler import run_reconciliation
from supply_ledger_reconciler.stream_gen import BronzeStream, generate_bronze_stream
from tests.test_config import _valid_raw


class TestReconciliationProperties(unittest.TestCase):
    def setUp(self) -> None:
        raw = _valid_raw()
        raw["stream"]["base_events"] = 4000
        self.cfg = parse_policy_dict(raw)
        self.stream = generate_bronze_stream(self.cfg, anomaly_scale=1.0)

    def test_unbounded_bitemporal_reconciliation_achieves_zero_gold_error(self) -> None:
        res = run_reconciliation(self.stream, self.cfg, lookback_override=-1)
        self.assertEqual(res.summary["bounded_diverged_lanes"], 0)
        self.assertEqual(res.summary["bounded_abs_error_usd"], 0.0)
        self.assertEqual(res.summary["escaped_beyond_lookback_events"], 0)

    def test_lookback_at_max_late_days_eliminates_all_late_arrival_error(self) -> None:
        res = run_reconciliation(
            self.stream, self.cfg, lookback_override=self.cfg.anomalies.max_late_days
        )
        self.assertEqual(res.summary["bounded_diverged_lanes"], 0)
        self.assertEqual(res.summary["bounded_abs_error_usd"], 0.0)

    def test_wider_lookback_window_monotonically_reduces_escaped_events(self) -> None:
        escaped = []
        for lb in (0, 2, 5, 8, 10):
            res = run_reconciliation(self.stream, self.cfg, lookback_override=lb)
            escaped.append(int(res.summary["escaped_beyond_lookback_events"]))
        self.assertTrue(all(a >= b for a, b in zip(escaped, escaped[1:])))
        self.assertEqual(escaped[-1], 0)

    def test_naive_watermark_reports_zero_freshness_lag_while_lanes_diverge(self) -> None:
        res = run_reconciliation(self.stream, self.cfg)
        self.assertEqual(res.summary["watermark_freshness_lag_days"], 0.0)
        self.assertGreater(int(res.summary["watermark_diverged_lanes"]), 0)
        self.assertGreater(float(res.summary["watermark_abs_error_usd"]), 0.0)

    def test_phantom_plus_understated_equals_total_watermark_abs_error(self) -> None:
        res = run_reconciliation(self.stream, self.cfg)
        s = res.summary
        self.assertAlmostEqual(
            float(s["phantom_inventory_usd"]) + float(s["understated_inventory_usd"]),
            float(s["watermark_abs_error_usd"]),
            places=2,
        )

    def test_bounded_phantom_plus_understated_equals_bounded_abs_error_at_3d_lookback(self) -> None:
        """Pins the Phase 3 bug where bounded phantom/understated printed 0.00 under 3d lookback."""
        res = run_reconciliation(self.stream, self.cfg, lookback_override=3)
        s = res.summary
        self.assertGreater(float(s["bounded_abs_error_usd"]), 0.0)
        self.assertAlmostEqual(
            float(s["bounded_phantom_usd"]) + float(s["bounded_understated_usd"]),
            float(s["bounded_abs_error_usd"]),
            places=2,
        )

    def test_mutated_event_id_conflicts_are_quarantined_rather_than_silently_applied(self) -> None:
        res = run_reconciliation(self.stream, self.cfg)
        q_cnt = int(res.summary["quarantined_conflict_events"])
        self.assertGreater(q_cnt, 0)
        q_rows = res.silver.loc[res.silver["silver_status"] == "quarantined_conflict"]
        self.assertTrue((q_rows["distinct_deltas"] > 1).all())

    def test_replaying_entire_bronze_stream_three_times_is_bit_for_bit_idempotent_in_silver(
        self,
    ) -> None:
        r1 = run_reconciliation(self.stream, self.cfg, lookback_override=14)
        replayed = BronzeStream(
            lanes=self.stream.lanes,
            events=pd.concat([self.stream.events] * 3, ignore_index=True),
        )
        r3 = run_reconciliation(replayed, self.cfg, lookback_override=14)
        pd.testing.assert_series_equal(
            r1.gold["bounded_on_hand_qty"], r3.gold["bounded_on_hand_qty"]
        )
        self.assertEqual(
            r1.summary["quarantined_conflict_events"], r3.summary["quarantined_conflict_events"]
        )

    def test_clean_bronze_stream_reconciles_identically_for_watermark_and_bitemporal(self) -> None:
        clean = generate_bronze_stream(self.cfg, anomaly_scale=0.0)
        res = run_reconciliation(clean, self.cfg)
        self.assertEqual(res.summary["watermark_diverged_lanes"], 0)
        self.assertEqual(res.summary["watermark_abs_error_usd"], 0.0)
        self.assertEqual(res.summary["quarantined_conflict_events"], 0)

    def test_silver_unique_events_matches_distinct_bronze_event_ids(self) -> None:
        res = run_reconciliation(self.stream, self.cfg)
        self.assertEqual(
            res.summary["silver_unique_events"], self.stream.events["event_id"].nunique()
        )

    def test_reprocess_multiplier_increases_with_lookback_window(self) -> None:
        r1 = run_reconciliation(self.stream, self.cfg, lookback_override=1)
        r7 = run_reconciliation(self.stream, self.cfg, lookback_override=7)
        self.assertGreater(
            float(r7.summary["reprocess_multiplier"]), float(r1.summary["reprocess_multiplier"])
        )

    def test_gold_table_contains_one_row_per_sku_warehouse_lane(self) -> None:
        res = run_reconciliation(self.stream, self.cfg)
        self.assertEqual(len(res.gold), len(self.stream.lanes))

    def test_watermark_error_sign_matches_qty_error_times_unit_cost(self) -> None:
        res = run_reconciliation(self.stream, self.cfg)
        calc = (res.gold["watermark_qty_error"] * res.gold["unit_cost_usd"]).round(2)
        pd.testing.assert_series_equal(
            res.gold["watermark_val_error_usd"], calc, check_names=False
        )

    def test_bounded_error_sign_matches_qty_error_times_unit_cost(self) -> None:
        res = run_reconciliation(self.stream, self.cfg, lookback_override=3)
        calc = (res.gold["bounded_qty_error"] * res.gold["unit_cost_usd"]).round(2)
        pd.testing.assert_series_equal(
            res.gold["bounded_val_error_usd"], calc, check_names=False
        )

    def test_exact_duplicate_replay_does_not_create_quarantine_conflict(self) -> None:
        clean = generate_bronze_stream(self.cfg, anomaly_scale=0.0)
        dup_stream = BronzeStream(
            lanes=clean.lanes,
            events=pd.concat([clean.events, clean.events.head(50)], ignore_index=True),
        )
        res = run_reconciliation(dup_stream, self.cfg)
        self.assertEqual(res.summary["quarantined_conflict_events"], 0)
        self.assertEqual(res.summary["bounded_abs_error_usd"], 0.0)

    def test_injected_single_mutated_event_id_is_quarantined_with_exact_dollar_exposure(
        self,
    ) -> None:
        lanes = pd.DataFrame(
            [{"sku_id": "S1", "warehouse_id": "W1", "unit_cost_usd": 25.0, "opening_qty": 100}]
        )
        events = pd.DataFrame(
            [
                {
                    "event_id": "E1",
                    "sku_id": "S1",
                    "warehouse_id": "W1",
                    "event_type": "po_receipt",
                    "event_day": 1,
                    "ingest_day": 1,
                    "qty_delta": 10,
                    "corruption_tag": "on_time",
                },
                {
                    "event_id": "E1",
                    "sku_id": "S1",
                    "warehouse_id": "W1",
                    "event_type": "po_receipt",
                    "event_day": 1,
                    "ingest_day": 2,
                    "qty_delta": 15,
                    "corruption_tag": "mutated_payload_conflict",
                },
            ]
        )
        res = run_reconciliation(BronzeStream(lanes, events), self.cfg)
        self.assertEqual(res.summary["quarantined_conflict_events"], 1)
        self.assertAlmostEqual(float(res.summary["quarantined_conflict_usd"]), 250.0, places=2)

    def test_silent_negative_stock_lane_is_counted_when_watermark_drops_late_receipt(self) -> None:
        lanes = pd.DataFrame(
            [{"sku_id": "S1", "warehouse_id": "W1", "unit_cost_usd": 10.0, "opening_qty": 5}]
        )
        events = pd.DataFrame(
            [
                {
                    "event_id": "E1",
                    "sku_id": "S1",
                    "warehouse_id": "W1",
                    "event_type": "po_receipt",
                    "event_day": 1,
                    "ingest_day": 4,
                    "qty_delta": 50,
                    "corruption_tag": "late_po_receipt",
                },
                {
                    "event_id": "E2",
                    "sku_id": "S1",
                    "warehouse_id": "W1",
                    "event_type": "pos_sale",
                    "event_day": 2,
                    "ingest_day": 2,
                    "qty_delta": -20,
                    "corruption_tag": "on_time",
                },
            ]
        )
        res = run_reconciliation(BronzeStream(lanes, events), self.cfg)
        self.assertEqual(res.summary["silent_negative_lanes"], 1)
        self.assertEqual(int(res.gold.iloc[0]["watermark_on_hand_qty"]), -15)
        self.assertEqual(int(res.gold.iloc[0]["true_on_hand_qty"]), 35)

    def test_null_policy_lookback_runs_as_unbounded_in_reconciler(self) -> None:
        raw = _valid_raw()
        raw["reconciliation"]["lookback_window_days"] = None
        cfg = parse_policy_dict(raw)
        res = run_reconciliation(self.stream, cfg)
        self.assertEqual(res.summary["lookback_window_days"], -1)
        self.assertEqual(res.summary["bounded_abs_error_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()
