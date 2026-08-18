# `data/` — the local price archive

This directory holds one file, and it is **not versioned**:

    usdt_usd_daily_archive.csv

## Why it is not in the repository

It is large, it is regenerable in one command, and it is derived data — the
repository's rule is that derived data lives in git only when regenerating it
would cost something irreplaceable (model quota, in the case of the frozen
campaigns). This costs one HTTP round-trip.

## Why it exists at all

Kraken's public API returns roughly **700 days** of history. The backtest
covers 2024-01 → 2026-07, so **25 of the 31 periods** need USDT prices older
than that limit. The archive fills the gap from Coinbase Exchange, and is
**cross-validated against Kraken on the overlapping range before being
written** — a source that disagrees with the other raises rather than being
silently preferred.

## Rebuilding it

```bash
python3 -m backend.download_usdt_archive
```

The script creates this directory itself.

⚠️ **This is a silent prerequisite of any campaign collection.** Without it, a
collection starts, spends model quota, and only then fails. It is *not*
needed to run the product, the test suite, or any of the frozen analyses —
those read the JSON files at the repository root.

In Docker the directory is mounted read-only (`./data:/app/data:ro`): nothing
in the API has any reason to write here, and downloading it once serves every
rebuild.
