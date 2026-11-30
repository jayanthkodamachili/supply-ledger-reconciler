"""Property tests pinning CI Trap 1: PySpark adapter validates before importing pyspark."""

from __future__ import annotations

import builtins
import unittest

from supply_ledger_reconciler.config import ReconcilerValidationError
from supply_ledger_reconciler.spark_adapter import (
    REQUIRED_BRONZE_COLUMNS,
    reconcile_bronze_spark_df,
    validate_spark_contract,
)


class _DummyFrame:
    def __init__(self, cols: list[str]) -> None:
        self.columns = cols


class TestSparkAdapterContract(unittest.TestCase):
    def test_valid_bronze_columns_and_lookback_pass_contract_validation(self) -> None:
        validate_spark_contract(list(REQUIRED_BRONZE_COLUMNS), lookback_days=14)
        validate_spark_contract(list(REQUIRED_BRONZE_COLUMNS), lookback_days=-1)

    def test_missing_required_column_raises_validation_error(self) -> None:
        cols = [c for c in REQUIRED_BRONZE_COLUMNS if c != "ingest_day"]
        with self.assertRaises(ReconcilerValidationError):
            validate_spark_contract(cols, lookback_days=7)

    def test_lookback_below_minus_one_raises_validation_error(self) -> None:
        with self.assertRaises(ReconcilerValidationError):
            validate_spark_contract(list(REQUIRED_BRONZE_COLUMNS), lookback_days=-2)

    def test_object_without_columns_attribute_is_rejected_before_pyspark_import(self) -> None:
        """Pins CI Trap 1: contract validation must execute before importing pyspark."""
        real_import = builtins.__import__

        def refuse_pyspark(name: str, *args, **kwargs):
            if name.startswith("pyspark"):
                raise ModuleNotFoundError("No module named 'pyspark'")
            return real_import(name, *args, **kwargs)

        builtins.__import__ = refuse_pyspark  # type: ignore[assignment]
        try:
            with self.assertRaises(ReconcilerValidationError):
                reconcile_bronze_spark_df(object(), lookback_days=7)
        finally:
            builtins.__import__ = real_import

    def test_missing_columns_fail_with_validation_error_when_pyspark_unimportable(self) -> None:
        real_import = builtins.__import__

        def refuse_pyspark(name: str, *args, **kwargs):
            if name.startswith("pyspark"):
                raise ModuleNotFoundError("No module named 'pyspark'")
            return real_import(name, *args, **kwargs)

        builtins.__import__ = refuse_pyspark  # type: ignore[assignment]
        try:
            with self.assertRaises(ReconcilerValidationError):
                reconcile_bronze_spark_df(_DummyFrame(["event_id"]), lookback_days=7)
        finally:
            builtins.__import__ = real_import

    def test_invalid_lookback_fails_before_pyspark_import(self) -> None:
        real_import = builtins.__import__

        def refuse_pyspark(name: str, *args, **kwargs):
            if name.startswith("pyspark"):
                raise ModuleNotFoundError("No module named 'pyspark'")
            return real_import(name, *args, **kwargs)

        builtins.__import__ = refuse_pyspark  # type: ignore[assignment]
        try:
            with self.assertRaises(ReconcilerValidationError):
                reconcile_bronze_spark_df(
                    _DummyFrame(list(REQUIRED_BRONZE_COLUMNS)), lookback_days=-5
                )
        finally:
            builtins.__import__ = real_import

    def test_valid_input_reaches_pyspark_import_and_raises_module_not_found_without_extra(
        self,
    ) -> None:
        real_import = builtins.__import__

        def refuse_pyspark(name: str, *args, **kwargs):
            if name.startswith("pyspark"):
                raise ModuleNotFoundError("No module named 'pyspark'")
            return real_import(name, *args, **kwargs)

        builtins.__import__ = refuse_pyspark  # type: ignore[assignment]
        try:
            with self.assertRaises(ModuleNotFoundError):
                reconcile_bronze_spark_df(
                    _DummyFrame(list(REQUIRED_BRONZE_COLUMNS)), lookback_days=7
                )
        finally:
            builtins.__import__ = real_import


if __name__ == "__main__":
    unittest.main()
