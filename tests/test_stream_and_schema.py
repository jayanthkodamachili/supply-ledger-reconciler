"""Property tests for Bronze stream determinism and SQL medallion schema constraints."""

from __future__ import annotations

import sqlite3
import unittest

import pandas as pd

from supply_ledger_reconciler.config import ReconcilerValidationError, parse_policy_dict
from supply_ledger_reconciler.reconciler import _connect, _read_sql, run_reconciliation
from supply_ledger_reconciler.stream_gen import BronzeStream, generate_bronze_stream
from tests.test_config import _valid_raw


class TestStreamAndSchema(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = parse_policy_dict(_valid_raw())

    def test_bronze_stream_generation_is_bit_for_bit_deterministic(self) -> None:
        s1 = generate_bronze_stream(self.cfg)
        s2 = generate_bronze_stream(self.cfg)
        pd.testing.assert_frame_equal(s1.lanes, s2.lanes)
        pd.testing.assert_frame_equal(s1.events, s2.events)

    def test_negative_anomaly_scale_is_rejected(self) -> None:
        with self.assertRaises(ReconcilerValidationError):
            generate_bronze_stream(self.cfg, anomaly_scale=-0.1)

    def test_ingest_day_is_always_greater_than_or_equal_to_event_day(self) -> None:
        stream = generate_bronze_stream(self.cfg)
        self.assertTrue((stream.events["ingest_day"] >= stream.events["event_day"]).all())

    def test_zero_anomaly_scale_produces_zero_duplicates_and_zero_late_events(self) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=0.0)
        self.assertEqual(len(stream.events), self.cfg.stream.base_events)
        self.assertTrue((stream.events["ingest_day"] == stream.events["event_day"]).all())
        self.assertEqual(stream.events["event_id"].nunique(), self.cfg.stream.base_events)

    def test_lane_count_equals_num_skus_times_num_warehouses(self) -> None:
        stream = generate_bronze_stream(self.cfg)
        expected = self.cfg.stream.num_skus * self.cfg.stream.num_warehouses
        self.assertEqual(len(stream.lanes), expected)

    def test_positive_anomaly_scale_injects_all_four_corruption_tags(self) -> None:
        raw = _valid_raw()
        raw["stream"]["base_events"] = 6000
        stream = generate_bronze_stream(parse_policy_dict(raw), anomaly_scale=1.0)
        tags = set(stream.events["corruption_tag"].unique())
        for expected in (
            "on_time",
            "late_po_receipt",
            "backdated_adjustment",
            "duplicate_replay",
            "mutated_payload_conflict",
        ):
            self.assertIn(expected, tags)

    def test_sql_schema_enforces_foreign_key_between_bronze_and_lanes(self) -> None:
        conn = _connect(":memory:")
        try:
            conn.executescript(_read_sql("schema.sql"))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO bronze_events "
                    "(event_id, sku_id, warehouse_id, event_type, event_day, ingest_day, "
                    "qty_delta, corruption_tag) "
                    "VALUES ('E1', 'BAD-SKU', 'WH-01', 'pos_sale', 1, 1, -2, 'on_time')"
                )
        finally:
            conn.close()

    def test_sql_schema_rejects_ingest_day_before_event_day(self) -> None:
        conn = _connect(":memory:")
        try:
            conn.executescript(_read_sql("schema.sql"))
            conn.execute("INSERT INTO sku_warehouse_lanes VALUES ('S1', 'W1', 10.0, 100)")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO bronze_events "
                    "(event_id, sku_id, warehouse_id, event_type, event_day, ingest_day, "
                    "qty_delta, corruption_tag) "
                    "VALUES ('E1', 'S1', 'W1', 'pos_sale', 5, 3, -2, 'on_time')"
                )
        finally:
            conn.close()

    def test_sql_schema_rejects_unknown_event_type(self) -> None:
        conn = _connect(":memory:")
        try:
            conn.executescript(_read_sql("schema.sql"))
            conn.execute("INSERT INTO sku_warehouse_lanes VALUES ('S1', 'W1', 10.0, 100)")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO bronze_events "
                    "(event_id, sku_id, warehouse_id, event_type, event_day, ingest_day, "
                    "qty_delta, corruption_tag) "
                    "VALUES ('E1', 'S1', 'W1', 'mystery_event', 1, 1, -2, 'on_time')"
                )
        finally:
            conn.close()

    def test_empty_stream_raises_validation_error_in_reconciler(self) -> None:
        empty = BronzeStream(lanes=pd.DataFrame(), events=pd.DataFrame())
        with self.assertRaises(ReconcilerValidationError):
            run_reconciliation(empty, self.cfg)

    def test_missing_sql_file_raises_validation_error(self) -> None:
        with self.assertRaises(ReconcilerValidationError):
            _read_sql("does_not_exist.sql")

    def test_invalid_lookback_override_below_minus_one_is_rejected(self) -> None:
        stream = generate_bronze_stream(self.cfg)
        with self.assertRaises(ReconcilerValidationError):
            run_reconciliation(stream, self.cfg, lookback_override=-2)

    def test_all_unit_costs_are_strictly_positive(self) -> None:
        stream = generate_bronze_stream(self.cfg)
        self.assertTrue((stream.lanes["unit_cost_usd"] > 0.0).all())

    def test_pos_sale_deltas_are_negative_and_po_receipt_deltas_are_positive_on_base_rows(
        self,
    ) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=0.0)
        sales = stream.events.loc[stream.events["event_type"] == "pos_sale"]
        receipts = stream.events.loc[stream.events["event_type"] == "po_receipt"]
        self.assertTrue((sales["qty_delta"] < 0).all())
        self.assertTrue((receipts["qty_delta"] > 0).all())

    def test_unique_event_ids_equal_base_events_even_with_duplicates(self) -> None:
        stream = generate_bronze_stream(self.cfg, anomaly_scale=1.0)
        self.assertEqual(stream.events["event_id"].nunique(), self.cfg.stream.base_events)


if __name__ == "__main__":
    unittest.main()
