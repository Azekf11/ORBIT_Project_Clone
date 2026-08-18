# ORBIT

An AI-assisted crypto portfolio platform. Language-model agents read market
data and produce **numeric market views**; Black-Litterman — mathematics, no
AI — turns those views into portfolio weights; a deterministic risk guard
clips the result; the weights become exact euro amounts.

**The AI never computes an allocation.** That boundary is the whole design,
and it is verifiable rather than declared: the optimiser imports nothing from
the agent package, and a test pins that absence.

No order is ever executed. There is no code path to any exchange or broker in
this repository — a property of the code, not a display policy.

---

## What problem it solves

Someone holding a small crypto portfolio faces three questions no exchange UI
answers: *how much of each asset*, *why that split*, and *what happens if I
am wrong*. ORBIT answers all three from one request:

- **how much** — an allocation in euros, summing exactly to the capital;
- **why** — every weight is attributable either to the model or to a named
  rule, with the risk guard's corrections logged with their reasons;
- **what if** — VaR and CVaR measured on rolling windows, the constraints
  that were applied, and the age of the views the recommendation rests on.

And the honest part, which the product shows rather than hides: **on 31
backtested periods the strategy's edge over simply holding Bitcoin is
statistically indistinguishable from chance.** That result is on the site,
not in a footnote.

## Architecture

```mermaid
flowchart LR
    subgraph DATA["Market data"]
        D["Binance · Kraken · CoinGecko<br/>FRED · Fear and Greed"]
    end
    subgraph AI["AI layer — LangGraph"]
        A["1 macro + 5 asset specialists<br/>+ 1 arbiter + 3 reviewers"]
        C["consistency measured<br/>from repeated sampling"]
        A --> C
    end
    subgraph QUANT["Deterministic engine"]
        BL["Black-Litterman<br/>Ledoit-Wolf · Idzorek"]
        O["max_sharpe, long-only"]
        G["risk guard<br/>profile ∩ user constraints"]
        BL --> O --> G
    end
    subgraph OUT["Product"]
        E["Allocation in euros"]
        P[("portfolio_versions<br/>append-only")]
        E --> P
    end

    D --> A
    D --> BL
    C --> BL
    G --> E

    classDef ia fill:#2d1b4e,stroke:#8b5cf6,color:#fff
    classDef det fill:#0d2b3e,stroke:#3d9bff,color:#fff
    class AI,A,C ia
    class QUANT,BL,O,G det
```

| Layer | Technology |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind v4 — **11 routes** |
| Backend | FastAPI, Python 3.13, uvicorn — **21 routes**, docs on `/docs` |
| AI | LangGraph, Gemini (live) and Llama 3.1 8B via Groq (backtest) |
| Quantitative | NumPy, pandas, SciPy, PyPortfolioOpt, cvxpy |
| Data & auth | Supabase — PostgreSQL 17, GoTrue, row-level security, TOTP |
| Packaging | Docker Compose — one command, no host toolchain |

Full detail, with diagrams that match the code:
[`docs/architecture.md`](docs/architecture.md).

## Quick start

```bash
cp .env.example .env
docker compose up --build
```

- site → <http://localhost:3000>
- API → <http://localhost:8787>, interactive docs on `/docs`

Nothing else to install. **The research half of the product runs with an
empty `.env`** — the 31-period campaign, the nine strategies and every
robustness analysis are served from JSON files committed to the repository.
Live market data needs a CoinGecko key; accounts need Supabase; the agent
chain needs a Gemini key. Missing credentials never crash anything: the
affected entry points are hidden or return a stated error.

Development, testing and the native (non-Docker) path:
[`docs/local-development.md`](docs/local-development.md).

## How it works

### Market data in

Daily closes from Binance (BTC, ETH, SOL, XRP) and Kraken (USDT, plus
cross-validation), market capitalisations from CoinGecko, the Fed funds rate
from FRED, and a local Coinbase archive for USDT history beyond Kraken's
~700-day API limit.

**No synthetic data, anywhere.** `strict_mode=True`: a source that is
unavailable raises an exception, it is never replaced by an invented fallback
value. Retries cover transient failures only — an HTTP status is never
retried. → [`docs/market-data.md`](docs/market-data.md)

### The AI layer

Ten agents across eight LangGraph nodes: one macro agent (the only one that
sees text — about 12 headlines and 2 locally-built sentences per run), five
asset specialists that see only numeric indicators computed in Python, one
arbiter, and three reviewers.

Each specialist answers the same question three times, and confidence is
**measured**, never asked for:

```
consistency = 1 / (1 + 5 × dispersion)
```

The arbiter is bounded by code, not by prompt: it can scale a specialist's
view by λ ∈ [0, 1] — attenuate it — but can never flip a sign, exceed a
specialist on its own asset, or raise a confidence. In the published
campaign, **the code refused 17 overreaches out of 155 pairs**. That is the
principle made empirical: it is not the prompt that bounds the model, it is
the code. → [`docs/ai-agents.md`](docs/ai-agents.md)

### The quantitative engine

Reverse optimisation gives the equilibrium prior `Π = δ · Σ · w_market`
(δ = 2.5, Σ = Ledoit-Wolf shrinkage over a 180-day window). Views are blended
in with Idzorek's confidence treatment, everything scaled to the 30-day view
horizon. The posterior feeds a long-only max-Sharpe optimiser; the risk guard
clips the result against the intersection of the user's profile and their own
constraints — **the stricter bound always wins** — and every correction is
logged with its reason.

Mixing a 30-day view with an annualised covariance was this project's most
expensive bug: fixing that one scale error moved the gross return from
+21.55% to +36.06% on identical data.
→ [`docs/quantitative-pipeline.md`](docs/quantitative-pipeline.md)

### Where the data lives

Six PostgreSQL tables behind Supabase, row-level security on every one.
`profiles` holds preferences; `portfolios` is a named container;
**`portfolio_versions` is append-only** — changing a constraint creates a new
version rather than rewriting a past result, and two database triggers
enforce that, including under the service key. `market_daily` archives one
row per `(date, asset)` with its source. `demo_runs` and `assistant_calls`
hold shared budgets and never store an IP address, only an HMAC fingerprint.
→ [`docs/database.md`](docs/database.md)

### Who can do what

Passwords never touch this project's code — GoTrue hashes and stores them,
and the application schema has no password column at all. JWTs are ES256 with
the **algorithm pinned**, never read from the token header, so reading the
backend's entire configuration lets you forge nothing. The browser reads and
writes its own rows with its own token; the service key stays server-side and
does only what RLS cannot — count budgets shared across all users.
→ [`docs/security.md`](docs/security.md)

### Why there is no vector database

Because there is no corpus. The text sent to the model is ~250 tokens per run
against a ~1 000 000-token context window — 0.025% of the window, entirely
consumed. There is nothing to select.

And keeping more data strengthens that conclusion rather than weakening it:
retention produces numeric series answered **exactly, by key** (`date`,
`asset`), which is a B-tree question, not a similarity question. The
threshold that would flip the decision is quantified, and so is what it would
take to reach it. → [`docs/vector-database-decision.md`](docs/vector-database-decision.md)

## What the research measured

31 real periods (January 2024 → July 2026, 30-day steps), nine strategies on
an identical price path, costs modelled at 0.10% + 0.05% slippage. Backtest
views must come from a model whose knowledge cutoff **precedes** the tested
period (Llama 3.1 8B, late 2023) — a rule enforced in code, not by
convention.

| # | Strategy | Net | Gross | Sharpe | Max DD | Turnover |
|---|---|---|---|---|---|---|
| 1 | BTC buy-and-hold | +35.65% | +35.86% | 0.47 | −49.3% | 3.2% |
| 2 | Risk Parity (ERC) | +34.30% | +35.14% | 0.46 | −43.7% | 13.4% |
| 3 | **AI (Black-Litterman + LLM)** | **+32.37%** | **+36.06%** | 0.46 | −45.6% | 58.8% |
| 4 | AI — partial rebalancing | +30.26% | +31.91% | 0.44 | −44.4% | 26.9% |
| 5 | Equal-weight | +29.56% | +30.31% | 0.44 | −51.4% | 12.1% |
| 6 | 60/40 crypto-stable | +11.36% | +11.89% | 0.29 | −38.6% | 10.2% |
| 7 | Markowitz mean-variance | +4.49% | +7.57% | 0.33 | −63.4% | 64.6% |
| 8 | ETH buy-and-hold | −31.67% | −31.57% | 0.15 | −66.3% | 3.2% |
| 9 | Momentum 30d | −36.26% | −31.58% | −0.04 | −53.9% | 150.0% |

The AI strategy has the **best gross return** of the nine and finishes
**third net**, behind plain BTC holding: its 58.8% per-rebalance turnover
costs 2.73% cumulatively and eats the entire advantage.

**Three qualifications that must travel with those numbers:**

- the gross edge over BTC is **+0.20 points over 31 periods**, and bootstrap
  resampling puts the probability that it is real at **50.6%** — a coin flip;
- a pre-registered power analysis shows the deeper problem: with 31 periods,
  **none of the 36 pairwise comparisons is statistically decidable**. "The
  design could not detect an effect of this size" is defensible; "there is no
  effect" is not;
- directional accuracy is **47.1%** — the views are not right more often than
  chance, so whatever the strategy adds does not come from calling direction.

The full ten-agent chain was backtested on the same 31 dates and nets +38.13%
versus +32.37% for the published single-analyst arm — but the same power
ceiling applies, and the phrasing that would turn that gap into a conclusion
is forbidden by a test in this repository.

→ [`docs/research/`](docs/research/) for the complete record, including the
226-parameter hypothesis audit and the two refuted hypotheses.

## Validation

**1439 offline tests** (standard-library `unittest`, no network, no model
calls, ~15 s), validated by mutation testing: deliberately breaking the
turnover maths, the fee schedule or the no-future-leak rule makes specific
tests fail. A dedicated test freezes every published figure — if the campaign
data changes, the suite fails on purpose.

| Layer | How it is checked |
|---|---|
| Backend | offline suite, plus a real server exercised end to end |
| Frontend | `tsc --noEmit`, production build, contract tests confronting each TypeScript interface with the Python that produces it |
| Database | 13 isolation checks on a throwaway Postgres **plus** 6 mutations that must be caught, and 14 more against the real stack |
| Docker | image build, healthchecks, cross-container wiring |
| Research | the five offline analyses replayed against the frozen JSON |

Two properties of that suite worth naming, because they were paid for:

- **contract tests target silent failures.** A key renamed on the Python side
  breaks no compilation — the field is `undefined` and the screen looks fine.
  Those are the defects the suite exists to catch.
- **a guard only protects what it looks at.** Every sweep carries a witness
  asserting it actually read something; without it, a renamed directory turns
  the check green while verifying nothing.

## Repository layout

| Path | Contents |
|---|---|
| [`backend/`](backend/) | FastAPI service, AI agents, quantitative engine |
| [`backend/noyau/`](backend/noyau/) | the quantitative core: Black-Litterman, backtest, benchmarks, metrics |
| [`backend/agents/`](backend/agents/) | the LangGraph agent pipeline |
| [`backend/service/`](backend/service/) | HTTP layer: routes, input models, error envelope |
| [`frontend/`](frontend/) | the Next.js product |
| [`supabase/`](supabase/) | SQL migrations and the isolation proofs |
| [`tests/`](tests/) | the offline test suite |
| [`docs/`](docs/) | this documentation |
| [`experiments/`](experiments/) | pre-registered experiments and their verdicts |
| `*.json` (repo root) | frozen research outputs, cited by the report |

**Two conventions to know before reading the code.** The code is commented in
**French** — this is an internship project written in a French-speaking
context, and the reasoning in those comments is part of the work; everything
a *user* reads is in English, and a test enforces the split. And `noyau`
means "core".

## Limitations

- LLM views carry no correctness guarantee — measured directional accuracy is
  47.1%, chance level.
- The measured confidence was tested against outcomes and did **not** predict
  accuracy once view magnitude is controlled (ρ = −0.046, p = 0.61).
- 31 periods is a small sample: no pairwise strategy comparison reaches
  statistical decidability, and single influential periods flip the gross
  AI-vs-BTC sign.
- The ranking is materially sensitive to transaction costs; the AI strategy
  leads only under implausibly cheap execution.
- One historical window (2024–2026). A second, independent window would
  require an LLM with an older knowledge cutoff.
- The backtest reports the optimiser's **raw** output; the balanced profile's
  guard would have intervened in 27 of the 31 published periods. The two
  numbers describe different things.
- Byte-exact reproducibility is a property of the code **plus** pinned
  dependency versions; across numpy/scipy versions, results agree to ~1e-15.
- Results are historical and imply nothing about future performance. This is
  a research and decision-support tool, not investment advice.

## Deployment

The repository is locally reproducible first, and nothing in it depends on a
particular hosting provider. The reference deployment behind the internship
demo is a **container host for the API** (built from the repository's
`Dockerfile`) and a **Next.js host for the frontend** (root directory
`frontend/`).

### API host

`GET /health` is the liveness probe — it touches no network and reads no
file, so a third-party incident cannot restart a healthy instance. The
listening port is read from the environment (`API_PORT`, then `PORT`) and is
deliberately not baked into the image, so a host that assigns the port is
obeyed. Secrets are injected by the platform, never committed.

`JETON_AGENTS_RUN` puts a bearer token on the one route that spends the
owner's model quota. Two further routes — the assistant and account deletion
— require a signed-in user instead, via Supabase JWTs verified against the
project's public JWKS.

### Frontend host

Three variables:

- `BACKEND_URL=https://<your-api-host>` — resolved at **build** time, so
  changing it requires a redeploy;
- `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` — required
  by the account layer.

⚠️ Deploy with `BACKEND_URL` alone and the site still builds, renders and
computes portfolios — but **every account feature disappears without a
word**: sign-in, saved portfolios, preferences, the assistant. The code hides
those entry points on purpose when the variables are absent, a door leading
nowhere being worse than no door, so the failure is silent by design and only
this line warns you.

The two `NEXT_PUBLIC_*` values are public by construction: the publishable
key is meant for browsers and is powerless on its own, since row-level
security decides what it may read. The service key is server-only and must
never be given to the frontend host.

`.env` is local-only and gitignored; [`.env.example`](.env.example) contains
placeholders only.
