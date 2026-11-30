"""Deterministic test runner generating junit.xml and coverage.json offline."""

from __future__ import annotations

import ast
import json
import sys
import time
import trace
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src" / "supply_ledger_reconciler"


def _executable_lines(py_path: Path) -> set[int]:
    source = py_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_path))
    lines: set[int] = set()
    docstring_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                end_ln = node.body[0].end_lineno or node.body[0].lineno
                for ln in range(node.body[0].lineno, end_ln + 1):
                    docstring_lines.add(ln)
    raw_lines = source.splitlines()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and not isinstance(node, (ast.Pass,)):
            ln = getattr(node, "lineno", None)
            if ln is not None and ln not in docstring_lines:
                if "pragma: no cover" not in raw_lines[ln - 1]:
                    lines.add(ln)
    return lines


def _write_junit(result: unittest.TestResult, elapsed: float, total: int, path: Path) -> None:
    suite = ET.Element(
        "testsuite",
        name="supply-ledger-reconciler",
        tests=str(total),
        failures=str(len(result.failures)),
        errors=str(len(result.errors)),
        skipped=str(len(result.skipped)),
        time=f"{elapsed:.3f}",
    )
    for test, msg in result.failures:
        ET.SubElement(ET.SubElement(suite, "testcase", name=str(test)), "failure").text = msg
    for test, msg in result.errors:
        ET.SubElement(ET.SubElement(suite, "testcase", name=str(test)), "error").text = msg
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def _discover_and_run() -> tuple[unittest.TestResult, int]:
    suite = unittest.TestLoader().discover(str(REPO_ROOT / "tests"), pattern="test_*.py")
    total = suite.countTestCases()
    return unittest.TextTestRunner(verbosity=1).run(suite), total


def main() -> int:
    sys.path.insert(0, str(REPO_ROOT / "src"))
    sys.path.insert(0, str(REPO_ROOT))
    tracer = trace.Trace(count=True, trace=False)
    t0 = time.monotonic()
    result, total_tests = tracer.runfunc(_discover_and_run)
    elapsed = time.monotonic() - t0

    executed: dict[Path, set[int]] = {}
    for (filename, lineno), cnt in tracer.results().counts.items():
        if cnt > 0:
            executed.setdefault(Path(filename).resolve(), set()).add(lineno)

    file_stats: dict[str, dict[str, object]] = {}
    tot_exec = tot_hit = 0
    for py_file in sorted(SRC_DIR.glob("*.py")):
        res_p = py_file.resolve()
        ex = _executable_lines(res_p)
        hit = ex & executed.get(res_p, set())
        pct = round(100.0 * len(hit) / len(ex), 2) if ex else 100.0
        file_stats[str(py_file.relative_to(REPO_ROOT))] = {
            "executed_lines": len(hit),
            "num_statements": len(ex),
            "percent_covered": pct,
            "missing_lines": sorted(ex - hit),
        }
        tot_exec += len(ex)
        tot_hit += len(hit)

    overall = round(100.0 * tot_hit / tot_exec, 2) if tot_exec else 100.0
    (REPO_ROOT / "coverage.json").write_text(
        json.dumps(
            {
                "totals": {
                    "covered_lines": tot_hit,
                    "num_statements": tot_exec,
                    "percent_covered": overall,
                },
                "files": file_stats,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    _write_junit(result, elapsed, total_tests, REPO_ROOT / "junit.xml")
    print(
        f"\n[run_tests] {total_tests} tests executed | "
        f"failures={len(result.failures)} errors={len(result.errors)} | "
        f"line_coverage={overall:.2f}% ({tot_hit}/{tot_exec})"
    )
    return 0 if (result.wasSuccessful() and overall >= 90.0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
