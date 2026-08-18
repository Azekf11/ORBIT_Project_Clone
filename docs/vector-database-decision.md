# Why there is no vector database

The question was raised in two parts:

> *« Pourquoi n'a-t-on pas besoin d'une base vectorielle ? Sinon, je ne
> comprends pas comment les données crawlées seraient stockées pour optimiser
> la fenêtre de contexte du LLM. »*

and later:

> *« Je veux que tu gardes les données — les backtests, l'historique sur
> longue durée. »*

They deserve separate answers, because **they are about different things**.
The first is about *retrieving* information; the second about *keeping* it.
This page answers both, with numbers, and describes what was implemented.

**Verdict in one sentence:** *no vector database is justified today — not on
principle, but because there is no corpus; retention, on the other hand, is
justified, and it calls for a relational table, not a similarity index.*

---

## 1. What the system actually consumes

Verified in `backend/noyau/sources.py` and `backend/noyau/config.py`, not
assumed. Seven external sources, and **only one produces text**:

| Source | Nature | Volume per run | Goes to the LLM? |
|---|---|---|---|
| Binance (OHLC) | numbers | ~181 days × 5 assets | no — to the calculation |
| Kraken (USDT) | numbers | ~181 days | no — to the calculation |
| Local Coinbase archive | numbers | beyond ~700 days | no — to the calculation |
| CoinGecko (market caps) | numbers | 5 values | no — to the prior |
| FRED (FEDFUNDS) | 1 number | 1 value | via **one locally-built sentence** |
| Fear & Greed | 1 number | 1 value | via **one locally-built sentence** |
| **2 RSS feeds** (Cointelegraph, BBC World) | **text** | **`<title>` only, ≤ 6 per feed** | **yes** |

`NEWS_HEADLINE_COUNT = 6`. The textual corpus of one run is therefore
**about 12 headlines and 2 sentences**.

⚠️ **And in backtest there is none at all**: the RSS feeds are **disabled**
for lack of a dated archive. The 31 published periods never saw a single news
item.

## 2. Why a vector index would not help here

A vector index solves exactly one problem: *choosing a relevant subset of a
corpus too large for the context window*. It presupposes **corpus ≫ context**.

Here:

| | Value |
|---|---|
| Text sent to the model, per run | ~12 headlines + 2 sentences ≈ **250 tokens** |
| Context window of the model used | **~1 000 000 tokens** |
| Share of the window occupied | **~0.025%** |

**The corpus fits entirely in the context, and is entirely consumed.** There
is nothing to select: a similarity search would pick 12 headlines out of 12.

> The defensible phrasing carries its own validity condition:
> **"no vector database because there is no corpus"**, never "we don't need
> one". The day the corpus grows, the answer changes — and the threshold is
> quantified in §5.

## 3. How the context window is actually controlled

This was the real question behind it, and it does have an answer — it just
is not RAG:

1. **The context is bounded at the source.** `NEWS_HEADLINE_COUNT = 6` per
   feed: the volume does not depend on how much the web produced that day.
2. **Numbers do not enter as text.** Prices, capitalisations and covariance
   go to `prior_de_marche`, not to the model. The LLM sees only
   **pre-aggregated indicators** — 7/30/90-day performance, volatility,
   drawdown — about ten numbers per asset, computed rather than narrated.
3. **One agent per asset.** Each specialist receives only its own asset: the
   context does not grow with the universe, it divides.
4. **The output is a NUMBER**, validated by Pydantic. It is not text
   re-injected somewhere else.

In other words: **the context window is controlled by the shape of the data,
not by semantic selection.** Structured data you can filter by asset and by
date does not need to be found by resemblance.

## 4. The retention request — and why it does not change the answer

This is the counter-intuitive part, and the one worth being able to defend.

Keeping the data produces **numeric time series**: "what was BTC's price on
2024-03-01?", "what allocation on 2025-11-21?". Those questions have an
**exact** answer, addressed by a **key** (date, asset).

- a B-tree index answers in O(log n), **exactly**;
- a vector search answers **approximately**, by resemblance — and has no
  notion of temporal order.

**Accumulating numbers therefore makes SQL *more* appropriate, not less.**
Using a similarity index to look up a price at a date would be a category
error, not a modernisation.

⚠️ **And there is a risk specific to backtesting**: an index built today
contains documents *posterior* to the tested periods. The date filter would
then become the most critical component in the system — the project's
no-future-leak principle would rest on a query parameter. A dated table with
a `(date, asset)` primary key cannot make that mistake.

## 5. What would change the decision

The threshold is not an opinion. A **dedicated** vector store (Qdrant,
Pinecone, Weaviate) starts to earn its keep around **~1 million chunks**;
below that, `pgvector` inside the existing Postgres is plenty — and you do
not add a second store while the first is doing the job.

At the current rate — 12 headlines per run, ~4 runs per day:

| | Chunks accumulated |
|---|---|
| 1 year | ~17 500 |
| 10 years | ~175 000 |
| **Threshold for a dedicated store (~1 M)** | **~57 years** |

**What would really flip the decision is not time, it is a change of
nature:**

1. **crawling ARTICLES instead of headlines.** An article ≈ 800 words against
   ~10 for a title: a factor of ~80. The corpus would exceed the window
   within months, and selection would become necessary;
2. **an assistant answering over the corpus** rather than over the screen the
   user is looking at. Today `backend/service/assistant.py` receives a
   context **built by the server** from what the user already obtained — it
   has nothing to search;
3. **long, heterogeneous documents**: reports, prospectuses, regulatory
   documentation. There, semantic search is the right tool.

The day one of those arrives: **`pgvector` in the existing Supabase**, with a
**mandatory** and tested `WHERE published_at <= :period_date` filter.

## 6. What was implemented instead — which is what was actually asked for

The retention request is legitimate and is **satisfied**. Two independent
needs converged:

- the request is to keep market data over the long run;
- the external review's **priority #1** — provenance — was measured as broken
  *upstream*: the timestamped prices the agents saw were stored **0 times out
  of 155**.

Hence migration **`0007_archive_de_marche.sql`**: a `market_daily` table, one
row per `(date, asset)`, with `close`, `market_cap` and **the source**.

| Decision | Reason |
|---|---|
| A **relational table**, not a vector index | these are numbers queried by date and asset (§4) |
| **Columns**, not JSONB | each field is filtered or aggregated individually |
| Primary key `(quote_date, ticker)` + upsert | two collections on the same day do not create two truths; archiving is replayable |
| A **mandatory** `source` field | without it, "where does this price come from" loses its answer as soon as a provider changes |
| **Writes closed to everyone**, including authenticated accounts | a rewritable reference dataset would make every allocation crossing it false, with no isolation being violated. Proven: `anon` gets **401** and **no row is created** |
| Written **in the background** | archiving is a side effect; it must not make a visitor wait |
| **Read by nothing, so far** | wiring an archive into reads on the day it starts being written would change the source of displayed numbers with no measurement covering it |

⚠️ **This table is not authoritative for the published figures.**
`backtest_progress.json` and `backtest_results.json` stay frozen in the
repository and remain the reference. The archive describes the **live** flow,
from today onward. Confusing them would reopen the project's worst class of
defect — two plausible numbers, and no way to tell which one counts.

## 7. What remains open, honestly

1. **The archive starts today.** It does not reconstruct the past — but the
   source audit shows the past *is* reconstructible and provable (31/31
   periods, max deviation 1.45e-05 against the stored covariance). The two
   complement each other: one proves the history, the other guarantees the
   future.
2. **RSS headlines are still not archived.** That is the only definitively
   lost source, and it has no effect on the 31 published periods (disabled in
   backtest). Archiving them would be the first step toward a corpus — hence
   toward the conversation in §5.
3. **Serving `/api/history` from the archive** would reduce the startup
   dependency on Binance and Kraken. Designed, not implemented: it would
   change the source of displayed numbers, and deserves its own measurement.

---

### What to remember

> A vector database answers *"which of these thousands of documents resembles
> my question?"*. ORBIT never asks that. It asks *"what was this number, on
> this date?"*. The first calls for a similarity index, the second for a
> primary key. Keeping **more** data strengthens that conclusion instead of
> weakening it — which is why the retention request was satisfied with a
> **table**, with its key, its constraints and a closed write policy.
