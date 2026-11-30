"""Enforce zero em dashes, zero AI trailers, zero study files, valid YAML, and badge casing."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_NAME = "supply-ledger-reconciler"
EM_DASH = "\u2014"
FORBIDDEN_NAMES = ("defense", "study", "interview", "cheat-sheet", "cheatsheet")
FORBIDDEN_TRAILERS = (r"co-authored-by:", r"generated-with:", r"\bclaude\b", r"\bchatgpt\b")
TEXT_EXTS = {
    ".py", ".md", ".sql", ".yaml", ".yml", ".toml", ".sh", ".html", ".css", ".js", ".svg", ".json",
}


def main() -> int:
    errors: list[str] = []
    all_files = [
        p
        for p in REPO_ROOT.rglob("*")
        if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
    ]
    for path in all_files:
        rel = str(path.relative_to(REPO_ROOT))
        for tok in FORBIDDEN_NAMES:
            if tok in path.name.lower():
                errors.append(f"Forbidden study/defense file: {rel}")
        if path.suffix.lower() in TEXT_EXTS or path.name in {"Makefile", "Dockerfile"}:
            if path.name == "check_repo_hygiene.py":
                continue
            if EM_DASH in path.read_text(encoding="utf-8", errors="replace"):
                errors.append(f"Em dash found in {rel}")

    log = subprocess.run(
        ["git", "log", "--format=%H%n%an <%ae>%n%B"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    if EM_DASH in log:
        errors.append("Em dash found in git commit history")
    for pat in FORBIDDEN_TRAILERS:
        if re.search(pat, log, flags=re.IGNORECASE):
            errors.append(f"Forbidden AI attribution pattern '{pat}' in git log")

    wf_dir = REPO_ROOT / ".github" / "workflows"
    if wf_dir.exists():
        for wf in sorted(wf_dir.glob("*.yml")):
            try:
                parsed = yaml.safe_load(wf.read_text(encoding="utf-8"))
                if not isinstance(parsed, dict) or "jobs" not in parsed:
                    errors.append(f"Invalid workflow schema in {wf.name}")
            except yaml.YAMLError as exc:
                errors.append(f"YAML parse error in {wf.name}: {exc}")

    readme = REPO_ROOT / "README.md"
    if readme.exists():
        rtext = readme.read_text(encoding="utf-8")
        for ph in ("YOUR_USERNAME", "<username>", "USERNAME/"):
            if ph in rtext:
                errors.append(f"Placeholder handle '{ph}' found in README.md")
        for url in re.findall(r"https://[^\s)\"']+", rtext):
            if "github.com/jayanthkodamachili/" in url.lower() and REPO_NAME not in url:
                errors.append(f"Mismatched badge/repo URL: {url}")

    if errors:
        for err in errors:
            print(f"[check_repo_hygiene] FAIL: {err}", file=sys.stderr)
        return 1

    print(f"[check_repo_hygiene] OK: {len(all_files)} files and git history passed hygiene checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
