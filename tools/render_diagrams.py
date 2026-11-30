"""Generate SVG banner, architecture diagram, 1280x640 social card, and reconciliation chart."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
ASSETS_DIR = REPO_ROOT / "assets"
SHOTS_DIR = DOCS_DIR / "screenshots"
TMPL_DIR = REPO_ROOT / "tools" / "templates"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _fonts() -> tuple:
    base = "/usr/share/fonts/truetype/dejavu"
    try:
        return (
            ImageFont.truetype(f"{base}/DejaVuSans-Bold.ttf", 50),
            ImageFont.truetype(f"{base}/DejaVuSans.ttf", 24),
            ImageFont.truetype(f"{base}/DejaVuSans.ttf", 20),
            ImageFont.truetype(f"{base}/DejaVuSans-Bold.ttf", 30),
            ImageFont.truetype(f"{base}/DejaVuSans-Bold.ttf", 14),
        )
    except OSError:
        d = ImageFont.load_default()
        return (d, d, d, d, d)


def write_social_preview(m: dict) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1280, 640), color=(9, 13, 22))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 1280, 12], fill=(96, 165, 250))
    draw.rounded_rectangle([40, 44, 1240, 596], radius=18, outline=(42, 58, 84), width=2)

    f_title, f_sub, f_body, f_stat, f_lbl = _fonts()
    draw.text(
        (84, 86),
        "jayanthkodamachili / supply-ledger-reconciler",
        fill=(148, 163, 184),
        font=f_lbl,
    )
    draw.text((84, 124), "supply-ledger-reconciler", fill=(96, 165, 250), font=f_title)
    draw.text(
        (84, 204),
        "A high-water-mark snapshot cannot detect late PO receipts or backdated",
        fill=(226, 232, 240),
        font=f_sub,
    )
    draw.text(
        (84, 238),
        "adjustments, so freshness lag reads 0.0d while balances are wrong.",
        fill=(226, 232, 240),
        font=f_sub,
    )

    cards = [
        ("WATERMARK ERROR (0d LAG)", f"${m['watermark_abs_error_usd']:,.0f}", (248, 113, 113)),
        ("3D LOOKBACK ESCAPED", f"${m['lb3_escaped_error_usd']:,.0f}", (251, 191, 36)),
        (
            "QUARANTINED CONFLICTS",
            f"{m['quarantined_conflict_events']} (${m['quarantined_conflict_usd']:,.0f})",
            (192, 132, 252),
        ),
        (
            "VERIFIED SUITE",
            f"{m['tests_total']} tests | {m['coverage_line_pct']:.1f}%",
            (45, 212, 191),
        ),
    ]
    card_w, gap, start_x, y0 = 262, 20, 84, 330
    for idx, (lbl, val, accent) in enumerate(cards):
        x0 = start_x + idx * (card_w + gap)
        draw.rounded_rectangle(
            [x0, y0, x0 + card_w, y0 + 148],
            radius=12,
            fill=(23, 32, 51),
            outline=accent,
            width=2,
        )
        draw.text((x0 + 16, y0 + 22), lbl, fill=(148, 163, 184), font=f_lbl)
        draw.text((x0 + 16, y0 + 70), val, fill=accent, font=f_stat)

    draw.text(
        (84, 526),
        "53,400 Bronze events | Bitemporal Bronze-Silver-Gold SQL + PySparkAdapter",
        fill=(148, 163, 184),
        font=f_body,
    )
    img.save(ASSETS_DIR / "social-preview.png")


def write_chart(m: dict, e2: dict, e3: dict) -> None:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8), dpi=140)
    fig.patch.set_facecolor("#ffffff")

    ax1 = axes[0]
    sweep = e2["sweep"]
    xs = [r["lookback_days"] for r in sweep]
    ys = [r["escaped_val_error_usd"] / 1_000_000.0 for r in sweep]
    ax1.plot(xs, ys, marker="o", color="#2563eb", linewidth=2.2)
    ax1.axvline(e2["min_zero_error_lookback_days"], color="#059669", linestyle="--", linewidth=1.2)
    ax1.set_title("Escaped Inventory Error vs. Lookback Window", fontsize=10.5)
    ax1.set_xlabel("Restatement Lookback Window (Days)", fontsize=10)
    ax1.set_ylabel("Escaped Valuation Error ($ Millions)", fontsize=10)
    ax1.grid(True, linestyle=":", alpha=0.5)

    ax2 = axes[1]
    modes = [r["mode"].replace("_", "\n") for r in e3["modes"]]
    ph = [r["phantom_inventory_usd"] / 1_000_000.0 for r in e3["modes"]]
    un = [r["understated_inventory_usd"] / 1_000_000.0 for r in e3["modes"]]
    x = list(range(len(modes)))
    ax2.bar(x, ph, label="Phantom Overstated ($M)", color="#f59e0b", width=0.52)
    ax2.bar(x, un, bottom=ph, label="Understated ($M)", color="#dc2626", width=0.52)
    ax2.set_xticks(x)
    ax2.set_xticklabels(modes, fontsize=8.5)
    ax2.set_title("Phantom vs. Understated Error by Corruption Mode", fontsize=10.5)
    ax2.set_ylabel("Valuation Error ($ Millions)", fontsize=10)
    ax2.legend(fontsize=8.5)
    ax2.grid(True, axis="y", linestyle=":", alpha=0.5)

    fig.suptitle(
        f"supply-ledger-reconciler: ${m['watermark_abs_error_usd']:,.2f} error at 0.0d lag "
        f"| ${m['lb3_escaped_error_usd']:,.2f} escapes at 3d lookback",
        fontsize=11.0,
        fontweight="bold",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(SHOTS_DIR / "reconciler_overview.png")
    plt.close(fig)

    manifest = {
        "screenshots": [
            {
                "file": "docs/screenshots/reconciler_overview.png",
                "source_data": [
                    "docs/metrics.json",
                    "docs/experiments/exp2_lookback_window_tradeoff.json",
                    "docs/experiments/exp3_corruption_mode_attribution.json",
                ],
                "legible_light_background": True,
            }
        ]
    }
    (SHOTS_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main() -> int:
    shutil.copyfile(TMPL_DIR / "banner.svg", DOCS_DIR / "banner.svg")
    shutil.copyfile(TMPL_DIR / "architecture.svg", DOCS_DIR / "architecture.svg")
    m = _load(DOCS_DIR / "metrics.json")["metrics"]
    e2 = _load(DOCS_DIR / "experiments" / "exp2_lookback_window_tradeoff.json")
    e3 = _load(DOCS_DIR / "experiments" / "exp3_corruption_mode_attribution.json")
    write_social_preview(m)
    write_chart(m, e2, e3)
    print("[render_diagrams] Generated banner, architecture, social-preview, and reconciler chart")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
