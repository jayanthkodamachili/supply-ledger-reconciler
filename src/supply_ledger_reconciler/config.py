"""YAML policy loader and boundary validator for supply-ledger-reconciler.

Exists so every Bronze anomaly rate, restatement lookback window, and dollar
divergence alert threshold is configured explicitly in YAML rather than hidden
in SQL or pipeline scripts.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class ReconcilerValidationError(ValueError):
    """Raised when policy configuration or Bronze stream invariants fail."""


@dataclass(frozen=True)
class StreamConfig:
    num_skus: int
    num_warehouses: int
    horizon_days: int
    base_events: int
    start_date: str


@dataclass(frozen=True)
class AnomalyConfig:
    late_receipt_rate: float
    max_late_days: int
    backdated_adjustment_rate: float
    duplicate_replay_rate: float
    mutated_payload_conflict_rate: float


@dataclass(frozen=True)
class ReconciliationPolicy:
    lookback_window_days: int | None
    divergence_alert_usd: float


@dataclass(frozen=True)
class ReconcilerConfig:
    seed: int
    stream: StreamConfig
    anomalies: AnomalyConfig
    reconciliation: ReconciliationPolicy


def _pos(name: str, val: float) -> None:
    if val <= 0.0:
        raise ReconcilerValidationError(f"{name} must be strictly positive, got {val}")


def _prob(name: str, val: float) -> None:
    if not (0.0 <= val <= 1.0):
        raise ReconcilerValidationError(f"{name} must be in [0.0, 1.0], got {val}")


def parse_policy_dict(raw: dict[str, Any]) -> ReconcilerConfig:
    """Validate raw policy mapping and construct an immutable ReconcilerConfig."""
    if not isinstance(raw, dict):
        raise ReconcilerValidationError("Policy root must be a YAML mapping")
    for sec in ("seed", "stream", "anomalies", "reconciliation"):
        if sec not in raw:
            raise ReconcilerValidationError(f"Missing required policy section: '{sec}'")

    st = raw["stream"]
    n_skus = int(st["num_skus"])
    n_wh = int(st["num_warehouses"])
    h_days = int(st["horizon_days"])
    b_ev = int(st["base_events"])
    _pos("stream.num_skus", n_skus)
    _pos("stream.num_warehouses", n_wh)
    _pos("stream.horizon_days", h_days)
    _pos("stream.base_events", b_ev)

    an = raw["anomalies"]
    late_r = float(an["late_receipt_rate"])
    max_ld = int(an["max_late_days"])
    back_r = float(an["backdated_adjustment_rate"])
    dup_r = float(an["duplicate_replay_rate"])
    mut_r = float(an["mutated_payload_conflict_rate"])
    _prob("anomalies.late_receipt_rate", late_r)
    _pos("anomalies.max_late_days", max_ld)
    _prob("anomalies.backdated_adjustment_rate", back_r)
    _prob("anomalies.duplicate_replay_rate", dup_r)
    _prob("anomalies.mutated_payload_conflict_rate", mut_r)

    rec = raw["reconciliation"]
    raw_lb = rec.get("lookback_window_days")
    lb = None if raw_lb is None else int(raw_lb)
    if lb is not None and lb < 0:
        raise ReconcilerValidationError(
            f"reconciliation.lookback_window_days must be >= 0, got {lb}"
        )
    alert_usd = float(rec["divergence_alert_usd"])
    if alert_usd < 0.0:
        raise ReconcilerValidationError(
            f"reconciliation.divergence_alert_usd must be >= 0, got {alert_usd}"
        )

    return ReconcilerConfig(
        seed=int(raw["seed"]),
        stream=StreamConfig(
            num_skus=n_skus,
            num_warehouses=n_wh,
            horizon_days=h_days,
            base_events=b_ev,
            start_date=str(st["start_date"]),
        ),
        anomalies=AnomalyConfig(
            late_receipt_rate=late_r,
            max_late_days=max_ld,
            backdated_adjustment_rate=back_r,
            duplicate_replay_rate=dup_r,
            mutated_payload_conflict_rate=mut_r,
        ),
        reconciliation=ReconciliationPolicy(
            lookback_window_days=lb,
            divergence_alert_usd=alert_usd,
        ),
    )


def load_policy(path: str | Path) -> ReconcilerConfig:
    """Load and validate ReconcilerConfig from a YAML file."""
    p = Path(path)
    if not p.exists():
        raise ReconcilerValidationError(f"Policy file not found: {p}")
    return parse_policy_dict(yaml.safe_load(p.read_text(encoding="utf-8")))
