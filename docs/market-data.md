# Market data

Where numbers enter the system, how they are normalised, and the one rule
that governs all of it: **no synthetic data, ever.** A source that is
unavailable raises an exception; it is never replaced by an invented fallback.

Source: [`backend/noyau/sources.py`](../backend/noyau/sources.py),
[`backend/service/etat.py`](../backend/service/etat.py),
[`backend/service/archive_marche.py`](../backend/service/archive_marche.py).

## 1. The flow

```mermaid
flowchart TB
    subgraph EXT["External providers"]
        direction TB
        BIN["Binance<br/>daily OHLC, 4 assets"]
        KRK["Kraken<br/>USDT — no direct Binance pair"]
        ARC["Local Coinbase archive<br/>USDT beyond Kraken's ~700 days"]
        CG["CoinGecko<br/>market capitalisations"]
        FRED["FRED<br/>FEDFUNDS"]
        FNG["Fear and Greed index"]
        RSS["2 RSS feeds — titles only"]
    end

    subgraph NORM["Normalisation — backend/noyau/sources.py"]
        direction TB
        STRICT["strict_mode=True<br/>a missing source RAISES"]
        RETRY["3 attempts, full jitter<br/>TRANSIENT failures only —<br/>an HTTP status is never retried"]
        ALIGN["Aligned on a common date index<br/>one close per (date, asset)"]
        STRICT --> RETRY --> ALIGN
    end

    subgraph USE["Two destinations, never mixed"]
        direction TB
        CALC["THE CALCULATION<br/>covariance, equilibrium prior,<br/>optimiser, risk engine"]
        CTX["THE AI CONTEXT<br/>indicators computed in Python<br/>+ 12 headlines + 2 sentences"]
    end

    subgraph KEEP["Persistence"]
        direction TB
        MD[("market_daily<br/>(quote_date, ticker) + source<br/>written in the background")]
        FROZEN["Frozen research JSON<br/>the 31 published periods"]
    end

    BIN --> STRICT
    KRK --> STRICT
    ARC --> STRICT
    CG --> STRICT
    FRED --> CTX
    FNG --> CTX
    RSS --> CTX

    ALIGN --> CALC
    ALIGN --> CTX
    ALIGN -.->|"last quote only"| MD

    classDef det fill:#0d2b3e,stroke:#3d9bff,color:#fff
    classDef ia fill:#2d1b4e,stroke:#8b5cf6,color:#fff
    classDef store fill:#1f1a0d,stroke:#d4a72c,color:#fff
    class NORM,STRICT,RETRY,ALIGN,CALC det
    class CTX ia
    class KEEP,MD,FROZEN store
```

## 2. The providers, and their known quirks

| Source | Provides | Quirk worth knowing |
|---|---|---|
| **Binance** | daily prices for BTC, ETH, SOL, XRP | **refuses US IP addresses (HTTP 451)** — the reference deployment is in Frankfurt for this reason |
| **Kraken** | USDT prices, and a cross-check on the others | **~700 days of history maximum** through the API |
| **Coinbase archive** (local CSV) | USDT beyond Kraken's limit | built by `python3 -m backend.download_usdt_archive`, cross-validated against Kraken before being written. **A silent prerequisite of any collection** — `data/` is not versioned, so it is absent from a fresh clone |
| **CoinGecko** | market capitalisations — the input to the equilibrium prior | fragile free tier: key required, spacing enforced, timeouts common; retries are bounded and jittered |
| **FRED** | Fed funds rate for the macro agent | optional — without the key the source is simply omitted, never replaced by an invented value |
| **Fear & Greed** | one sentiment index | one number, turned into one locally-built sentence |
| **2 RSS feeds** | Cointelegraph, BBC World — `<title>` only, ≤ 6 each | **disabled in backtest**: there is no dated news archive, so the 31 published periods saw none |

## 3. Cross-cutting rules

- **`strict_mode=True` everywhere.** A source that fails raises. This is the
  project's first principle, and it is why the numbers can be defended.
- **Retries are for transient failures only** — 3 attempts, full jitter. An
  HTTP status is never retried: a 401 will still be a 401 in two seconds, and
  retrying it just burns the rate limit.
- **Exact-key memoisation** in the service layer: 40 alternating requests
  cost 2 network round-trips, measured. The cache is keyed by date and keeps
  one day.
- **`GET /api/today` is free of model calls.** The equilibrium prior is
  mathematics over public data; paying model quota for it would make it
  unrefreshable.

## 4. Live data vs historical data

The distinction that shapes the whole design:

| | Live / current | Historical |
|---|---|---|
| Where it comes from | the providers above, per request | `market_daily` in PostgreSQL, and the frozen research JSON |
| How it is addressed | "the last 181 days, ending today" | by **key**: `(quote_date, ticker)` |
| Who consumes it | the recommendation pipeline, the risk engine, the agents | queries by date and asset; the report cites the frozen files |
| Retrieval | recomputed | exact index lookup — `O(log n)`, and *exact* |

This is also the answer to "why no vector database": these are numbers
addressed by a key, not documents retrieved by resemblance. Reasoned in full
in [`vector-database-decision.md`](vector-database-decision.md).

## 5. The archive: `market_daily`

Migration `0007` adds one row per `(date, asset)` with `close`, `market_cap`
and — mandatory — `source`.

| Decision | Reason |
|---|---|
| A **relational table**, not a vector index | these are numbers queried by date and asset |
| **Columns**, not JSONB | every field is filtered or aggregated individually |
| Primary key `(quote_date, ticker)` + upsert | two collections on the same day do not create two truths; archiving is replayable |
| A **mandatory** `source` field | without it, "where does this price come from" has no answer the moment a provider changes |
| **Writes closed to everyone**, including authenticated accounts | a reference dataset that could be rewritten would make every allocation crossing it false, without any isolation being violated. Proven: `anon` gets **401** and **no row is created** — verified at the victim, not from the attacker's status code |
| Written **in the background** | archiving is a side effect; it must not make a visitor wait |
| **Read by nothing, for now** | wiring an archive into reads on the day it starts being written would change the source of displayed numbers with no measurement covering it |

⚠️ **This table is not authoritative for the published figures.**
`backtest_progress.json` and `backtest_results.json` stay frozen in the
repository and remain the reference. The archive describes the **live** flow,
starting from today. Confusing the two would reopen the project's worst class
of defect: two plausible numbers and no way to know which one counts.

## 6. The frozen research data

| File | Contents |
|---|---|
| `backtest_progress.json` | the 31 periods of the published arm: views, confidences, weights |
| `backtest_results.json` | metrics for the 9 strategies, plus `period_details` |
| `agents_campaign_progress.json` | the ten-agent arm: 31 periods **with the model inputs**, exact covariance included |
| `ablation_agents.json` | the 9 arms compared, 36 duels |
| `confidence_calibration.json`, `fee_sensitivity.json`, `market_cap_sensitivity.json`, `robustness_analysis.json`, `power_analysis.json`, `hyperparam_sensitivity.json`, `garde_fou_sensitivity.json` | the offline analyses — all replayable |
| `agents_report.json` | the latest live views served by the API |

**The freeze rule:** the published strategy does not move. Any variation is a
dated, **pre-registered** experiment in [`../experiments/`](../experiments/).
`tests/test_resultats_publies.py` fails on purpose if the published campaign
changes — the historical danger in this project was never a wrong
calculation, it was a stale number still in circulation.

**Reproducibility** was measured on two independent environments (macOS /
Python 3.13, Linux / Python 3.11). It is a property of the **pair** code +
pinned versions: on newer numpy/scipy builds the drift is floating-point
noise (max 9.77e-15), and `python3 -m backend.comparer_analyses <file>`
quantifies it rather than declaring it — timestamps ignored, booleans handled
separately, because a `depasse_le_seuil` that flips is a reversed verdict, not
a rounding difference.

## 7. One approximation, measured rather than hidden

The equilibrium prior uses the *current* circulating supply × the historical
price. Quantified: even with 40% supply error the allocation moves by less
than 0.5%, because market weights are **ratios** — a uniform error cancels
exactly. **But only in the observed confidence regime (0.90–0.98)**: at
confidence 0.10 the gap rises to 12%. The number must never be cited without
its regime. Detail in
[`research/sensibilite-market-cap.md`](research/sensibilite-market-cap.md).
