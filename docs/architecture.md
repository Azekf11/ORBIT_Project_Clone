# Architecture

Everything on this page exists in the repository. Where a claim is a number —
a count of routes, tables or nodes — a test reads it back from the source
(`tests/test_documentation_a_jour.py`), so it cannot quietly go stale.

## 1. The system at a glance

```mermaid
flowchart TB
    U["User<br/>anonymous or signed-in"]

    subgraph FE["frontend/ — Next.js 16"]
        direction TB
        NEXT["11 routes<br/>React 19, Tailwind v4"]
        RW["Rewrite /backend/*<br/>BACKEND_URL, resolved at BUILD"]
        NEXT --> RW
    end

    subgraph BE["backend/ — FastAPI, Python 3.13"]
        direction TB
        MW["Middleware<br/>CORS, hardening headers,<br/>rate limit, 64 KB body cap"]
        API["21 routes"]
        AUTH["JWT ES256<br/>algorithm PINNED"]
        MW --> API --> AUTH
    end

    subgraph QUANT["Quantitative engine — NO model call"]
        direction TB
        BL["Black-Litterman<br/>Ledoit-Wolf, Idzorek"]
        OPT["max_sharpe, long-only<br/>fallback min_volatility"]
        GUARD["risk guard<br/>profile ∩ user constraints"]
        BL --> OPT --> GUARD
    end

    subgraph AI["AI layer — LangGraph, 8 nodes"]
        direction TB
        AG["1 macro + 5 asset specialists<br/>+ 1 arbiter + 3 reviewers"]
        LLM["Gemini live<br/>Llama 3.1 8B in backtest"]
        AG --> LLM
    end

    subgraph EXT["Market data — external"]
        direction TB
        PRICES["Binance, Kraken<br/>closing prices"]
        CAPS["CoinGecko caps<br/>FRED, Fear and Greed"]
        RSS["2 RSS feeds<br/>TITLES only"]
    end

    subgraph DB["Supabase — PostgreSQL, eu-central-1"]
        direction TB
        GT["GoTrue<br/>passwords, TOTP"]
        PG[("6 tables<br/>RLS on every one")]
    end

    subgraph FILES["Files on disk"]
        direction TB
        FROZEN["Frozen research JSON<br/>versioned in git"]
        LIVE["agents_report.json<br/>ephemeral"]
    end

    U --> NEXT
    RW -->|"same origin"| MW
    NEXT <-->|"publishable key"| GT
    NEXT <-->|"PostgREST + user JWT"| PG

    API --> BL
    API --> FROZEN
    AUTH -->|"service key, server only"| PG

    LLM -.->|"asynchronous"| LIVE
    LIVE -->|"read per request"| BL
    EXT --> AG
    EXT --> BL

    classDef ia fill:#2d1b4e,stroke:#8b5cf6,color:#fff
    classDef det fill:#0d2b3e,stroke:#3d9bff,color:#fff
    classDef ext fill:#1a1a1a,stroke:#666,color:#ddd
    class AI,AG,LLM ia
    class QUANT,BL,OPT,GUARD det
    class EXT,PRICES,CAPS,RSS ext
```

Purple is everything that passes through a language model; blue is
deterministic mathematics. **The boundary is verifiable, not declared:**
`backend/noyau/optimiseur.py` imports nothing from `backend/agents/`, and
`tests/test_perimetre_backtest.py` pins that absence.

## 2. Layer by layer

| Layer | What it is, exactly |
|---|---|
| Frontend | Next.js **16.3** pinned, React 19.2, Tailwind v4, **11 routes**, 8 production dependencies |
| Rewrite | `/backend/:path*` → `${BACKEND_URL}/api/:path*`; `BACKEND_URL` is a **build** variable, frozen at `next build` |
| Backend | **FastAPI** on uvicorn, Python 3.13, **21 routes**, interactive docs on `/docs` |
| Middleware | CORS origin pinned (never reflected), five hardening headers, sliding-window rate limit on the 7 compute routes, 413 above 64 KB |
| Auth | JWT **ES256**, algorithm **pinned** (never read from the token header), public JWKS key, cached 3600 s |
| Engine | Black-Litterman (PyPortfolioOpt), Ledoit-Wolf covariance scaled to the view horizon, Idzorek Ω, `max_sharpe` long-only, `min_volatility` fallback |
| Risk guard | `backend/risk_guard.py` — 3 profiles, intersected with the user's own constraints; **the stricter bound always wins** |
| AI | **LangGraph**, 8 nodes; Gemini live, Groq/Llama 3.1 8B in backtest (knowledge-cutoff rule) |
| Database | Supabase **PostgreSQL 17**, `eu-central-1`; 6 tables, RLS on all of them |
| Files | Frozen research JSON in git; `agents_report.json` written by each live run |

## 3. Why the frontend talks to two different back ends

This is the single most surprising thing about the architecture, and it is
deliberate.

```mermaid
flowchart LR
    B["Browser"]
    N["Next.js server"]
    F["FastAPI"]
    S["Supabase<br/>GoTrue + PostgREST"]

    B -->|"/backend/* — same origin"| N
    N -->|"server-to-server"| F
    B -->|"user's own JWT, RLS arbitrates"| S

    F -->|"service key: shared budgets ONLY"| S
```

- **Computation** goes through the rewrite: the browser calls `/backend/...`
  on its own origin, Next proxies to FastAPI. No CORS preflight, no cookie
  surprises, and the backend address is declared in exactly one place.
- **User data** does *not* go through FastAPI. The browser reads and writes
  its own rows with its own token, and row-level security decides what it may
  touch. Routing those writes through FastAPI would have required the
  **service key** — which bypasses RLS — and would have meant
  re-implementing, by hand and on every route, what the database already does.
- The service key stays server-side and does exactly one thing RLS cannot do:
  count shared budgets across *all* users (public agent demo, assistant).

See [`security.md`](security.md) for the full authorisation model.

## 4. Repository layout

```
ORBIT_Project/
├── backend/            FastAPI service, AI agents, quantitative engine
│   ├── service/          HTTP layer: routes, input models, error envelope
│   ├── agents/           the LangGraph pipeline (10 agents, 8 nodes)
│   ├── noyau/            the quantitative core — Black-Litterman, backtest
│   ├── risk.py           VaR, CVaR, correlations, concentration, stress
│   ├── risk_guard.py     deterministic bounds applied AFTER the optimiser
│   ├── contraintes.py    profile ∩ user constraints, conflict detection
│   └── recommendation.py profile → dated, traceable allocation in euros
├── frontend/           Next.js application (the product UI)
├── supabase/           SQL migrations + isolation proofs
├── tests/              offline test suite (no network, no model calls)
├── docs/               this documentation, plus the research record
├── experiments/        pre-registered experiments and their verdicts
└── *.json              frozen research outputs, cited by the report
```

Two naming conventions worth knowing before reading the code:

- **The code is commented in French, the product is in English.** This is an
  internship project written in a French-speaking context; the reasoning
  embedded in comments is part of the work and was kept in its original
  language. Everything a user reads — UI strings, API error bodies — is
  English, and a test enforces that split.
- **`noyau` means "core".** `backend/noyau/` is the quantitative core;
  `backend/black_litterman.py` is a thin façade that re-exports it so that no
  caller had to change when the 3 000-line module was split.

## 5. Request lifecycle: `POST /api/recommend`

The route that turns everything above into an amount in euros.

```mermaid
flowchart LR
    IN["POST /api/recommend<br/>capital, profile,<br/>horizon, constraints"]

    subgraph V["1 — Validation, BEFORE any computation"]
        direction TB
        PYD["Pydantic, allow_inf_nan=False<br/>NaN and infinity rejected → 400"]
        SIZE["Body over 64 KB → 413<br/>BEFORE the parser runs"]
        CONF{"Constraints<br/>satisfiable?"}
        PYD --> SIZE --> CONF
    end

    subgraph D["2 — Market data — no model call"]
        direction TB
        SNAP["market snapshot<br/>Binance + Kraken, CoinGecko"]
        COV["Ledoit-Wolf covariance<br/>frequency = horizon"]
        PRIOR["Equilibrium prior<br/>pi = delta · Sigma · w_market"]
        SNAP --> COV --> PRIOR
    end

    subgraph A["3 — AI views: READ, not computed"]
        direction TB
        REP["agents_report.json<br/>from an EARLIER run"]
        VUES["5 numeric views<br/>+ measured consistency"]
        REP --> VUES
    end

    subgraph M["4 — Black-Litterman"]
        direction TB
        BLM["Posterior = prior blended<br/>with views, Omega by Idzorek"]
        OPTI["max_sharpe, long-only 0..1<br/>USDT capped, fallback min_vol"]
        BLM --> OPTI
    end

    subgraph G["5 — Deterministic risk guard"]
        direction TB
        INTER["Profile ∩ user bounds<br/>the STRICTER wins"]
        CAP["Per-asset cap<br/>pro-rata redistribution"]
        VOL["Volatility ceiling<br/>stablecoin floor"]
        JOURNAL["Every correction logged<br/>with its reason"]
        INTER --> CAP --> VOL --> JOURNAL
    end

    subgraph O["6 — Output"]
        direction TB
        EUR["Euro split, largest remainder<br/>sum = capital, to the cent"]
        RISK["VaR / CVaR on rolling windows"]
        HYP["Assumptions: market date,<br/>view age, engine version"]
        EUR --> RISK --> HYP
    end

    subgraph P["7 — Persistence: from the BROWSER"]
        direction TB
        SAVE["PostgREST with the USER's JWT<br/>RLS arbitrates"]
        VER[("portfolio_versions<br/>APPEND-ONLY")]
        SAVE --> VER
    end

    IN --> PYD
    CONF -->|"no → 409"| STOP["No portfolio at all.<br/>Conflicts listed one by one,<br/>nothing silently relaxed."]
    CONF -->|yes| SNAP
    PRIOR --> BLM
    VUES --> BLM
    OPTI --> INTER
    JOURNAL --> EUR
    HYP -.->|"user clicks Save"| SAVE

    classDef ia fill:#2d1b4e,stroke:#8b5cf6,color:#fff
    classDef det fill:#0d2b3e,stroke:#3d9bff,color:#fff
    classDef stop fill:#3b1219,stroke:#ff453a,color:#fff
    class A,REP,VUES ia
    class D,M,G,SNAP,COV,PRIOR,BLM,OPTI,INTER,CAP,VOL det
    class STOP stop
```

Four things this diagram exists to show:

1. **No model is called during a recommendation.** Step 3 is a file read. A
   recommendation costs zero model calls and takes a few seconds, most of it
   collecting prices. Views only change when someone runs the agent chain.
2. **An unsatisfiable constraint produces no portfolio at all.** The 409 is a
   choice: silently relaxing a bound would return an allocation the user did
   not ask for, under a label claiming otherwise. Conflicts come back one by
   one so they know which to drop.
3. **The intersection profile ∩ user always keeps the stricter bound.** You
   may constrain yourself more than your profile, never less.
4. **Persistence starts in the browser**, not in the backend. See §3.

## 6. The three clocks

Confusing them is the only way to mislead without writing a wrong number, so
the product displays all three, permanently.

| Clock | Cadence | Cost | Routes |
|---|---|---|---|
| **Market** | recomputed on every call, system date | 0 model calls | `/api/today`, `/api/history`, `/api/risk`, `/api/recompute` |
| **Views** | dated, frozen until the next agent run | ~20 model calls | `/api/agents`, `/api/agents/run` |
| **Research** | the 31 published periods, **frozen** | — | `/api/results`, `/api/robustness`, … |

The **age of the views is data**, not a detail. A view is not wrong because
it is three days old; it becomes indefensible once its age exceeds the
horizon it announced — a 30-day forecast read on day 45 describes a window
that has already closed. The API computes that age, the UI shows it, and it
raises an alert past the horizon.

## 7. What does not exist, and might be assumed to

| Component | Status |
|---|---|
| Vector database, embeddings, pgvector, RAG | **absent** — reasoned in [`vector-database-decision.md`](vector-database-decision.md) |
| Crawler, scraper, HTML parser | **absent** — two RSS feeds, titles only |
| Tools given to the model (function calling, web search) | **absent** — the call layer passes no `tools` |
| Self-hosted model, training, fine-tuning | **absent** — two third-party APIs |
| Order execution at a broker | **absent** — there is no code path to any exchange |
| Cookies | **absent** — a test proves it |

## 8. Deployment topology

The repository is **locally reproducible first**: `docker compose up --build`
is the supported way to run it, and nothing in the repo depends on a
particular hosting provider. The reference deployment behind the internship
demo is a container host for the API and a Next.js host for the frontend, and
the code carries the two properties such hosts require:

- **the listening port comes from the environment** — `argv` > `API_PORT` >
  `PORT` > 8787. `PORT` is the hosting convention; `API_PORT` is the project's
  own variable and wins when both are set. It is deliberately *not* baked into
  the image, so a host that assigns the port still gets obeyed;
- **`GET /health` is a probe that touches nothing** — no network, no file
  read. A probe that depended on Binance would restart a perfectly healthy
  instance during someone else's incident. It does not replace `/api/power`,
  which identifies a *version*; two questions, two routes.

Deployment-time variables, and which side they belong to:

| Variable | Where | Why |
|---|---|---|
| `BACKEND_URL` | frontend **build** | resolved at `next build`; changing it needs a rebuild |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | frontend build, **public by construction** | they ship in the JavaScript bundle; RLS is what protects data, not their obscurity |
| `SUPABASE_SERVICE_KEY` | backend **only** | bypasses RLS — never in a `NEXT_PUBLIC_*`, never in a Docker layer |
| `JETON_AGENTS_RUN` | backend | bearer token on the one route that spends the owner's model quota |
| `CORS_ORIGINE`, `LIMITE_REQUETES_PAR_MINUTE`, `API_HOST` | backend | service posture, set by the runtime — never by `.env`, which travels between machines |

⚠️ Deploy the frontend with `BACKEND_URL` alone and the site still builds,
renders and computes portfolios — but **every account feature disappears
without a word**: sign-in, saved portfolios, preferences, assistant. The code
hides those entry points on purpose when the variables are missing, a door
leading nowhere being worse than no door. The failure is therefore silent by
design, and only documentation can warn you.

## 9. Where to read next

| Question | Document |
|---|---|
| What is stored, and what protects it? | [`database.md`](database.md) |
| What do the agents actually see and produce? | [`ai-agents.md`](ai-agents.md) |
| Where do prices and market caps come from? | [`market-data.md`](market-data.md) |
| How is a portfolio computed? | [`quantitative-pipeline.md`](quantitative-pipeline.md) |
| Who can do what, and how is it proven? | [`security.md`](security.md) |
| Why is there no vector database? | [`vector-database-decision.md`](vector-database-decision.md) |
| How do I run and test this? | [`local-development.md`](local-development.md) |
| What did the research actually measure? | [`research/`](research/) |
