# Changelog

All notable engineering milestones, measured benchmarks, and bugs caught
during the build of `supply-ledger-reconciler`.

## [1.0.0] - 2026-12-01
### Added
- Committed SVG hero banner (`docs/banner.svg`), light-background architecture
  diagram (`docs/architecture.svg`), 1280x640 social preview
  (`assets/social-preview.png`), lookback/corruption overview chart, terminal
  replay GIF/MP4 (`docs/video/demo.gif`, `docs/video/demo.mp4`), and zero-CDN
  interactive GitHub Pages explorer (`docs/index.html`).
- Five Architectural Decision Records (`docs/adr/ADR-001` through `ADR-005`).

### Verified
- Full offline verification (`make verify`) passing with 75 tests, 96.53% line
  coverage, and 16/16 anchored README metrics verified against `docs/metrics.json`.

## [0.3.0] - 2026-12-01
### Added
- README-strict receipts verification (`tools/collect_metrics.py`,
  `tools/check_numbers.py`, `tools/check_repo_hygiene.py`) and JVM-free
  multi-Python CI workflow (`.github/workflows/ci.yml`).

## [0.2.0] - 2026-12-01
### Added
- 75 property tests (including CI Trap 1 pre-import PySpark validation tests)
  achieving 96.53% line coverage.
- Four deterministic medallion experiments measuring $1,995,594.69 watermark
  valuation error at 0.0d lag, $1,657,082.04 escaped error under 3d lookback,
  253 quarantined mutated event_id conflicts ($116,029.73), and 0.0 Silver
  drift under 3,000 crash-retry rows.

### Fixed
- **Row-alignment bug in crash-replay drift calculation:** Subtracting
  `r1.gold["bounded_on_hand_qty"] - r_crash.gold["bounded_on_hand_qty"]`
  positionally produced a false `98,262` unit drift because `gold` is sorted
  by `ABS(watermark_val_error_usd) DESC`, which changed row order after crash
  retries. Joining explicitly on `(sku_id, warehouse_id)` restored the true
  `0.0` unit Silver drift.

## [0.1.0] - 2026-12-01
### Added
- Initial scaffold, `config/default_policy.yaml`, Bronze-Silver-Gold ANSI SQL
  queries, 53,400-event Bronze generator, optional `PySpark` adapter, and CLI.

### Fixed
- **Bounded phantom/understated CLI display:** Initial CLI output printed
  `$0.00` for bounded Silver phantom/understated lines even under narrow
  lookback windows (`3d`). Computed `bounded_phantom_usd` and
  `bounded_understated_usd` directly in `reconciler.py`, pinned by
  `test_bounded_phantom_plus_understated_equals_bounded_abs_error_at_3d_lookback`.
