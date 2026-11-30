"""Verify every anchored metric in README.md directly against docs/metrics.json."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
METRICS_PATH = REPO_ROOT / "docs" / "metrics.json"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _candidates(pattern: str, value: object) -> list[str]:
    out = [pattern.format(value)]
    if isinstance(value, float) and "{}" in pattern:
        out.append(pattern.replace("{}", "{:.2f}").format(value))
    return out


def main() -> int:
    if not METRICS_PATH.exists():
        print(f"[check_numbers] FAIL: missing {METRICS_PATH}", file=sys.stderr)
        return 1

    payload = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    metrics: dict[str, object] = payload["metrics"]
    anchors: dict[str, list[str]] = payload["anchors"]
    checked_docs: list[str] = payload["checked_documents"]

    missing = [d for d in checked_docs if not (REPO_ROOT / d).exists()]
    if missing:
        print(f"[check_numbers] FAIL: missing checked documents: {missing}", file=sys.stderr)
        return 1

    readme_text = _norm((REPO_ROOT / "README.md").read_text(encoding="utf-8"))
    failures: list[str] = []
    matched = 0

    for key, patterns in anchors.items():
        if key not in metrics:
            failures.append(f"Unknown metric key '{key}'")
            continue
        val = metrics[key]
        found = False
        tried: list[str] = []
        for pat in patterns:
            for rendered in _candidates(pat, val):
                tried.append(rendered)
                if rendered in readme_text:
                    found = True
                    break
            if found:
                break
        if found:
            matched += 1
        else:
            failures.append(f"Metric '{key}' ({val}) not found in README.md via {tried}")

    if failures:
        for item in failures:
            print(f"[check_numbers] FAIL: {item}", file=sys.stderr)
        return 1

    print(
        f"[check_numbers] OK: {matched}/{len(anchors)} anchored metrics verified in README.md "
        f"(plus {len(checked_docs) - 1} supporting docs present)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
