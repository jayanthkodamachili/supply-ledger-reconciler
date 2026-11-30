"""Capture live CLI stdout and encode terminal replay demo.gif and demo.mp4 via ffmpeg."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
VIDEO_DIR = REPO_ROOT / "docs" / "video"

COMMANDS: list[tuple[str, list[str]]] = [
    (
        "Default 53.4k events (14d lookback): $1.99M watermark error at 0.0d lag (exit 2)",
        [
            sys.executable,
            "-m",
            "supply_ledger_reconciler.cli",
            "audit",
            "--policy",
            "config/default_policy.yaml",
        ],
    ),
    (
        "3-day lookback window: $1.66M still escapes across 239/240 lanes (exit 2)",
        [
            sys.executable,
            "-m",
            "supply_ledger_reconciler.cli",
            "audit",
            "--policy",
            "config/default_policy.yaml",
            "--lookback-days",
            "3",
        ],
    ),
]


def _render_frame(title: str, cmd_str: str, lines: list[str], code: int | None) -> Image.Image:
    img = Image.new("RGB", (980, 500), color=(9, 13, 22))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 980, 36], fill=(23, 32, 51))
    draw.ellipse([16, 12, 28, 24], fill=(239, 68, 68))
    draw.ellipse([36, 12, 48, 24], fill=(245, 158, 11))
    draw.ellipse([56, 12, 68, 24], fill=(34, 197, 94))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 14)
        font_b = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 14)
    except OSError:
        font = font_b = ImageFont.load_default()

    draw.text((88, 10), f"supply-ledger-reconciler | {title}", fill=(203, 213, 225), font=font_b)
    draw.text((22, 52), f"$ {cmd_str}", fill=(96, 165, 250), font=font_b)

    y = 84
    for line in lines[:20]:
        col = (226, 232, 240)
        if "DIVERGENCE_DETECTED" in line or "Abs Inventory" in line:
            col = (248, 113, 113)
        elif "Quarantined" in line:
            col = (251, 191, 36)
        elif "RECONCILED" in line:
            col = (45, 212, 191)
        draw.text((22, y), line[:108], fill=col, font=font)
        y += 19
    if code is not None:
        c = (45, 212, 191) if code == 0 else (248, 113, 113)
        draw.text((22, 466), f"[exit code: {code}]", fill=c, font=font_b)
    return img


def main() -> int:
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    subprocess.run(
        [sys.executable, "-c", "import supply_ledger_reconciler"],
        cwd=REPO_ROOT,
        env=env,
        check=True,
    )

    manifest: list[dict[str, object]] = []
    frames: list[Image.Image] = []
    for title, cmd in COMMANDS:
        t0 = time.monotonic()
        proc = subprocess.run(cmd, cwd=REPO_ROOT, env=env, capture_output=True, text=True)
        elapsed = round(time.monotonic() - t0, 3)
        disp = "python3 " + " ".join(cmd[1:])
        out_lines = proc.stdout.strip().splitlines()
        manifest.append(
            {
                "title": title,
                "command": disp,
                "exit_code": proc.returncode,
                "wall_time_sec": elapsed,
            }
        )
        frames.append(_render_frame(title, disp, [], None))
        for step in range(4, len(out_lines) + 1, 3):
            frames.append(_render_frame(title, disp, out_lines[:step], None))
        end_frame = _render_frame(title, disp, out_lines, proc.returncode)
        for _ in range(10):
            frames.append(end_frame)

    (VIDEO_DIR / "manifest.json").write_text(
        json.dumps({"segments": manifest}, indent=2), encoding="utf-8"
    )

    with tempfile.TemporaryDirectory() as tmp:
        tp = Path(tmp)
        for idx, fr in enumerate(frames):
            fr.save(tp / f"f_{idx:04d}.png")
        mp4, gif, pal = VIDEO_DIR / "demo.mp4", VIDEO_DIR / "demo.gif", tp / "pal.png"
        subprocess.run(
            [
                "ffmpeg", "-y", "-framerate", "4", "-i", str(tp / "f_%04d.png"),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4),
            ],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(mp4),
                "-vf", "fps=4,scale=840:-1:flags=lanczos,palettegen", str(pal),
            ],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(mp4), "-i", str(pal),
                "-lavfi", "fps=4,scale=840:-1:flags=lanczos[x];[x][1:v]paletteuse", str(gif),
            ],
            check=True,
            capture_output=True,
        )

    print(f"[record_demo] Wrote demo.gif ({gif.stat().st_size // 1024} KB) and demo.mp4")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
