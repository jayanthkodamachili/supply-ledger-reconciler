"""Property tests for diagnostic CLI exit codes, JSON output, and lookback overrides."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import yaml

from supply_ledger_reconciler.cli import (
    EXIT_DIVERGENCE_DETECTED,
    EXIT_RECONCILED,
    EXIT_RUNTIME_ERROR,
    main,
)
from tests.test_config import _valid_raw


class TestCli(unittest.TestCase):
    def _write_policy(self, tmp: str) -> Path:
        p = Path(tmp) / "p.yaml"
        p.write_text(yaml.safe_dump(_valid_raw()), encoding="utf-8")
        return p

    def test_cli_returns_exit_code_1_on_missing_policy(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["audit", "--policy", "/missing/file.yaml"])
        self.assertEqual(code, EXIT_RUNTIME_ERROR)
        self.assertIn("Validation error", err.getvalue())

    def test_cli_returns_exit_code_1_on_negative_anomaly_scale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_policy(tmp)
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(["audit", "--policy", str(p), "--anomaly-scale", "-0.5"])
            self.assertEqual(code, EXIT_RUNTIME_ERROR)

    def test_cli_returns_exit_code_1_on_invalid_lookback_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_policy(tmp)
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(["audit", "--policy", str(p), "--lookback-days", "-5"])
            self.assertEqual(code, EXIT_RUNTIME_ERROR)

    def test_cli_returns_exit_code_2_when_watermark_divergence_exceeds_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_policy(tmp)
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["audit", "--policy", str(p)])
            self.assertEqual(code, EXIT_DIVERGENCE_DETECTED)
            self.assertIn("DIVERGENCE_DETECTED", out.getvalue())

    def test_cli_returns_exit_code_0_when_anomaly_scale_is_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_policy(tmp)
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["audit", "--policy", str(p), "--anomaly-scale", "0.0"])
            self.assertEqual(code, EXIT_RECONCILED)
            self.assertIn("Verdict: RECONCILED", out.getvalue())

    def test_cli_json_flag_emits_valid_json_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_policy(tmp)
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["audit", "--policy", str(p), "--json"])
            self.assertEqual(code, EXIT_DIVERGENCE_DETECTED)
            data = json.loads(out.getvalue())
            self.assertIn("watermark_abs_error_usd", data)
            self.assertIn("quarantined_conflict_usd", data)

    def test_cli_table_prints_freshness_lag_and_quarantine_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_policy(tmp)
            out = io.StringIO()
            with redirect_stdout(out):
                main(["audit", "--policy", str(p)])
            txt = out.getvalue()
            self.assertIn("Reported Freshness Lag (days)", txt)
            self.assertIn("Quarantined Mutated event_id Conflicts", txt)

    def test_cli_lookback_override_updates_printed_lookback_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_policy(tmp)
            out = io.StringIO()
            with redirect_stdout(out):
                main(["audit", "--policy", str(p), "--lookback-days", "3"])
            self.assertIn("Lookback: 3d", out.getvalue())

    def test_cli_unbounded_lookback_override_prints_unbounded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_policy(tmp)
            out = io.StringIO()
            with redirect_stdout(out):
                main(["audit", "--policy", str(p), "--lookback-days", "-1"])
            self.assertIn("Lookback: unbounded", out.getvalue())

    def test_cli_default_policy_is_deterministic_json(self) -> None:
        out1, out2 = io.StringIO(), io.StringIO()
        with redirect_stdout(out1):
            main(["audit", "--policy", "config/default_policy.yaml", "--json"])
        with redirect_stdout(out2):
            main(["audit", "--policy", "config/default_policy.yaml", "--json"])
        self.assertEqual(out1.getvalue(), out2.getvalue())


if __name__ == "__main__":
    unittest.main()
