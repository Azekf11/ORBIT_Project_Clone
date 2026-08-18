# The AI layer

Ten agents, eight LangGraph nodes, one job: **produce numbers, never
weights.** Source: [`backend/agents/`](../backend/agents/).

## 1. The pipeline

```mermaid
flowchart LR
    subgraph SRC["External sources"]
        direction TB
        NUM["NUMERIC<br/>Binance, Kraken, CoinGecko<br/>→ CLOSING PRICE ONLY"]
        TXT["TEXTUAL<br/>2 RSS feeds, TITLES only, max 6 each<br/>FRED, Fear and Greed<br/>→ 2 locally-built sentences"]
    end

    subgraph DET["Deterministic preprocessing"]
        direction TB
        CLEAN["strict_mode: a missing source RAISES.<br/>No fallback is ever invented."]
        IND["indicators.py, computed in Python<br/>7/30/90-day performance, volatility, drawdown"]
    end

    subgraph GRAPH["LangGraph — 8 nodes"]
        direction TB
        N1["collecte_donnees<br/>NO model call"]
        N2["agent_macro — 1 call<br/>sees 12 headlines + 2 sentences"]
        N3["agent_actif ×5 — fan-out<br/>sees ITS OWN numeric indicators<br/>3 samples, temperature 0.7"]
        N4["agent_mere — may ATTENUATE,<br/>never amplify"]
        N5["optimiseur — NO model call"]
        N6["3 reviewers — non-blocking"]
        N1 --> N2 --> N3 --> N4 --> N5 --> N6
    end

    subgraph OUT["What the model outputs"]
        direction TB
        SCHEMA["Pydantic-validated structure<br/>vue_pct: a NUMBER, in points"]
        CONF["consistency = 1 / (1 + 5·dispersion)<br/>MEASURED, never self-declared"]
        SCHEMA --> CONF
    end

    subgraph STORE["Stored in FILES, not in the database"]
        direction TB
        REPORT[("agents_report.json<br/>ONE dated report, overwritten")]
        PROG[("agents_run_progress.json<br/>live journal, atomic writes")]
        CAMP[("agents_campaign_progress.json<br/>31 frozen periods, in git")]
    end

    subgraph CONSUME["How /api/recommend consumes it"]
        direction TB
        READ["Reads the FILE — 0 model calls<br/>and exposes the views' AGE"]
        BLC["Black-Litterman"]
        READ --> BLC
    end

    NUM --> CLEAN
    CLEAN --> IND --> N3
    TXT --> N2
    N4 --> SCHEMA
    CONF --> REPORT
    GRAPH -.-> PROG
    N4 --> CAMP
    REPORT --> READ
    NUM --> BLC

    classDef ia fill:#2d1b4e,stroke:#8b5cf6,color:#fff
    classDef det fill:#0d2b3e,stroke:#3d9bff,color:#fff
    classDef store fill:#1f1a0d,stroke:#d4a72c,color:#fff
    class GRAPH,N2,N3,N4,SCHEMA,CONF ia
    class DET,CLEAN,IND,N1,N5,N6,BLC det
    class STORE,REPORT,PROG,CAMP store
```

## 2. The ten agents, and what each is for

| Node | Agents | Model call? | Role |
|---|---|:--:|---|
| `collecte_donnees` | — | no | fetches prices, caps, macro indicators; computes the technical indicators in Python |
| `agent_macro` | 1 | 1 call | reads the only textual context in the system and writes a short macro note |
| `agent_actif` | 5 | 3 calls each | one specialist **per asset** — BTC, ETH, SOL, XRP, USDT. Sees its own asset's numbers plus the macro note, and returns one number |
| `agent_mere` | 1 | 1 call | the arbiter. Reconciles the five views into the set that goes to the optimiser |
| `optimiseur` | — | no | Black-Litterman + optimiser. **Deterministic** |
| `auditeur_donnees` | 1 | 1 call | reviews the data the run used |
| `auditeur_calculs` | 1 | 1 call | reviews the computation; its verdict is **bounded by code** (below) |
| `analyste_resultats` | 1 | 1 call | writes the human-readable summary |

A run costs roughly 20 model calls and 2–3 minutes. Each agent has its own
assigned model (`MODEL_BY_AGENT`) with a fallback chain, because free-tier
quota is counted **per model per day**: one agent exhausting one model must
not take the whole chain down.

**There is exactly one specialist per asset**, not five opinions to average.
This matters when reading the ablation: removing the arbiter is
*short-circuiting* it, not "taking the arithmetic mean of the agents".

## 3. What the model actually sees

Only the macro agent sees text, and that text is capped:

| Textual input | Volume | Cap in code |
|---|---|---|
| Cointelegraph headlines | ≤ 6 titles | `NEWS_HEADLINE_COUNT = 6` |
| BBC World headlines | ≤ 6 titles | same |
| Fed funds rate | **1 sentence**, built locally from FEDFUNDS | — |
| Fear & Greed index | **1 sentence**, built locally | — |

**Total: about 12 headlines and 2 sentences per run.** No article body is
ever downloaded — the code extracts `<title>` tags and follows no links.

The five asset specialists see **no news text at all**: they receive
numeric indicators computed in Python (7/30/90-day performance, annualised
volatility, drawdown, position in the window) plus the previous agent's macro
note.

⚠️ In **backtest** mode the RSS feeds are **entirely disabled**: an RSS feed
shows only recent news and there is no dated archive of it. The 31 published
periods therefore **never saw a single piece of news text**.

## 4. What the model produces

A **Pydantic-validated structure**, not free text to be parsed. The field
that matters is `vue_pct`: **a number**, an expected 30-day return in
percentage points. A short piece of reasoning comes with it — displayed on
screen, and entering **no calculation**.

Confidence is not declared by the model. It is **measured**:

```
consistency = 1 / (1 + 5 × dispersion)
```

where dispersion is the sample standard deviation of N answers to the same
question (N = 3 per asset in the live chain). Tight answers score near 1,
scattered ones near 0. Asking a language model how confident it is would just
produce another generated number.

⚠️ **And this measure was tested against outcomes, and refuted.** On 155
view/outcome pairs it does *not* predict accuracy once view magnitude is
partialled out (ρ = −0.046, p = 0.61). It measures how *timid* a view is, not
how likely it is to be right — on this corpus. The negative result is
published as-is; see [`research/calibration-confiance.md`](research/calibration-confiance.md).

## 5. The boundary: what code forbids the model to do

This is the heart of the design. The arbiter (`agent_mere`) can only
**attenuate**:

```
view = λ × specialist_view,   λ ∈ [0, 1]
```

Enforced in `backend/agents/chief_agent.py`, so it can never flip a sign,
exceed a specialist on that specialist's own asset, or raise a confidence. A
specialist view below 0.5 points is untouchable — which is what keeps USDT at
zero without depending on a prompt instruction.

In the published arm-C campaign, **the code refused 17 overreaches out of 155
pairs** (16 amplifications, 1 sign inversion). That is the empirical
demonstration of the principle: *it is not the prompt that bounds the model,
it is the code.*

The same idea applies to the reviewer. `auditeur_calculs` once returned
`non_conforme` on eleven consecutive periods while the deterministic checks
produced only `info` findings — the model was deciding what the code could
decide. Its verdict is now **computed** from the worst observed severity, and
the bound works **in both directions**: a model answering "compliant" in
front of a critical finding would hide exactly what the audit exists to show.
The model keeps the synthesis and the ranking, which need language. Any
disagreement is **displayed** rather than swallowed — it is a measurement of
the reviewing model's reliability.

⚠️ **One honest nuance**, because a careful reader will find it: the arbiter's
confidence is `min(confidence it declares, measured dispersion)`. Only the
**ceiling** comes from a measurement; below it, the value is the model's own.
The defensible sentence is *"bounded above by a measured dispersion, freely
lowered by the arbiter"*, never "confidence never comes from a
self-assessment".

## 6. The no-future-leak rule

`ProviderPolicy` (`backend/agents/config.py`) selects the provider in three
lines:

| Situation | Provider |
|---|---|
| agent emits no view (reviewers) | Gemini |
| agent emits a view, **backtest** mode | **Groq / Llama 3.1 8B** — knowledge cutoff late 2023 |
| agent emits a view, **live** mode | Gemini |

Gemini knows 2024–2026: letting it produce backtest views would let the model
read the future. The rule is applied by **selection in code**, not by a prompt
instruction — `FutureLeakError` is raised, and `tests/test_anti_fuite_futur.py`
verifies it still is.

## 7. Where the output goes

**Into JSON files, never into Supabase.** That is an explicit choice: the
agent report is a *global* state of the system, not one user's data. Putting
it in the database would require deciding who owns it, and the answer is "no
one".

| File | Nature | Lifetime |
|---|---|---|
| `agents_report.json` | the live report, **overwritten** by each run | until the next run |
| `agents_run_progress.json` | live journal, atomic writes, feeds the `/ai` screen | ephemeral |
| `agents_campaign_progress.json` | the 31 periods of the ten-agent backtest arm | **frozen, versioned in git** |

Three rules govern the progress journal, and the second overrides everything:

1. **atomic writes** — a reader arriving mid-write must never find truncated
   JSON;
2. **no journal failure may kill a run.** Reporting progress is a comfort;
   producing the views costs quota and three minutes. Disk full, read-only
   directory: the journal is abandoned silently;
3. **off by default.** A multi-hour backtest collection has no reason to
   rewrite a UI file after every period.

## 8. Running the chain

`POST /api/agents/run` starts it in the background and returns immediately —
answering at the end would time the request out. **One run at a time, for
anyone**: two concurrent chains would fight over the same quota and write to
the same journal. The cost is announced **before** the click (~20 calls, 2–3
minutes): a button that spends quota without saying so is a trap, even when
the quota is your own.

The mode stays `live`. Producing backtest views from a web page would
circumvent the no-leak rule, and there is no reason to offer that path.

## 9. Was the multi-agent architecture worth it?

Measured, on the same 31 dates, pre-registered before collection:

| Arm | Net | Gross | Turnover |
|---|---|---|---|
| **C — 10 agents with arbiter** | **+38.13%** | +42.07% | 62.6% |
| B′ — same views as B, other arms' code path | +32.38% | +36.07% | 58.8% |
| B — single analyst **[PUBLISHED]** | +32.37% | +36.06% | 58.8% |
| **D — specialists without the arbiter** | +17.05% | +20.85% | 68.7% |

**None of the 36 duels is statistically decidable.** The distinction that
decides how this is written up: the instrument's **noise floor** (B vs B′,
identical views) is 0.01 cumulated points, and the C − B′ gap is 5.75 points
— **575× the noise floor**, so it is not a replay artefact. But it remains
**24× below the detection threshold** of a 31-period design.

The defensible sentence: *"the instrument is precise enough that this gap is
not an artefact, and the sample is too small for it to be distinguishable
from noise."* Never "the multi-agent chain beats the single analyst by 5.8
points" — a test in this repository forbids that phrasing outright.

What the arbiter measurably *does*: median attenuation 0.75, **82% of its
views rounded to the half-point versus 31% for its specialists**, zero
confidences raised. It is a **shrinkage operator**, not a referee — and that
reading is conditional on a prompt instruction that explicitly asks it to
attenuate. Full record in
[`research/ablation-multi-agents.md`](research/ablation-multi-agents.md).
