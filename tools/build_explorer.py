"""Build zero-CDN GitHub Pages explorer docs/index.html from measured JSON receipts."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
EXP_DIR = DOCS_DIR / "experiments"
TEMPLATE = REPO_ROOT / "tools" / "templates" / "explorer.html"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    payload = {
        "metrics": _load(DOCS_DIR / "metrics.json")["metrics"],
        "e1": _load(EXP_DIR / "exp1_watermark_vs_bitemporal.json"),
        "e2": _load(EXP_DIR / "exp2_lookback_window_tradeoff.json"),
        "e3": _load(EXP_DIR / "exp3_corruption_mode_attribution.json"),
        "e4": _load(EXP_DIR / "exp4_idempotency_crash_replay.json"),
    }
    html = TEMPLATE.read_text(encoding="utf-8").replace("__EMBEDDED_JSON__", json.dumps(payload))
    (DOCS_DIR / "index.html").write_text(html, encoding="utf-8")
    print("[build_explorer] Wrote interactive GitHub Pages explorer to docs/index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
