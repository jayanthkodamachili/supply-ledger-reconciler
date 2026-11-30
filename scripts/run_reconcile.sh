#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="${REPO_ROOT}/src"

POLICY="${1:-${REPO_ROOT}/config/default_policy.yaml}"

echo "[supply-ledger-reconciler] Auditing watermark vs. bitemporal Bronze-Silver-Gold reconciliation..."
python3 -m supply_ledger_reconciler.cli audit --policy "${POLICY}"
