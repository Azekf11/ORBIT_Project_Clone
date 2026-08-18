# Running ORBIT locally

Two supported paths. **Docker is the one to use if you just want to see the
project run**; the native path exists for day-to-day development, where hot
reload matters.

## 1. Docker — nothing to install but Docker

```bash
cp .env.example .env      # fill in what you have; everything is optional
docker compose up --build
```

- site: <http://localhost:3000>
- API: <http://localhost:8787>, interactive docs on
  <http://localhost:8787/docs>

That is the whole procedure. No Python, no Node, no numerical stack on the
host. First build takes a few minutes (numpy, scipy, pandas, cvxpy); later
builds reuse the dependency layer.

### What works without any credentials

**The research half of the product runs with an empty `.env`.** The frozen
31-period campaign, the nine strategies, the bootstrap, the power analysis,
the fee sweep, the calibration study — all of it is served from JSON files
committed to the repository.

| Feature | Without credentials |
|---|---|
| Landing page, research walkthrough, backtest screens | ✅ works |
| Frozen analyses (`/api/results`, `/api/robustness`, …) | ✅ works |
| Live market data, `/api/today`, the recommendation workshop | ⚠️ needs `COINGECKO_API_KEY` |
| Sign-in, saved portfolios, preferences | ⚠️ needs the Supabase variables |
| Running the agent chain, the assistant | ⚠️ needs `GOOGLE_API_KEY` |

Missing credentials never crash the application: the affected entry points
are hidden or return a stated error. **A source that is unavailable raises a
named exception — it is never replaced by an invented value.** That is the
project's first principle, and it is why an empty `.env` degrades honestly
instead of showing plausible nonsense.

### Useful compose commands

```bash
docker compose up --build            # the demo
docker compose logs -f api           # server logs
docker compose down                  # stop everything

# Prove the image rather than trusting it: are the numbers this image
# serves the ones in the report, on the numpy/scipy actually installed?
docker compose run --rm api python -m unittest tests.test_resultats_publies
```

There is a third, **profile-gated** service, `collecte`, which runs the
multi-day agent campaign. It never starts with `docker compose up` — a
button that silently spends model quota in the background is exactly what
this project refuses:

```bash
docker compose --profile recherche run --rm collecte --statut
```

## 2. Native — for development

Requires Python ≥ 3.11 and Node ≥ 20.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
npm --prefix frontend ci

./demarrer.sh          # ordered checks, then API + site with hot reload
./demarrer.sh --verifier   # run only the checks, start nothing
```

`demarrer.sh` exists because six traps sit between a fresh clone and a
running demo, and none of them is guessable from the error it produces:
`next: not found` does not tell you that the frontend's `node_modules` is not
versioned, and `dateutil missing` points at pandas when the real cause is the
interpreter. The script checks Python, Node, frontend dependencies, waits for
an actual `/api/power` **response** rather than a fixed delay, and reads the
URL Next **announces** (it changes port if 3000 is taken).

Individual entry points, if you prefer:

```bash
python3 -m backend.api                    # API on :8787, docs on /docs
npm run dev --prefix frontend             # site on :3000
python3 -m backend.agents.run_agents      # the agent chain (~2–3 min, ~20 model calls)
```

⚠️ **They are modules, not scripts.** `python3 backend/api.py` fails with
"No module named 'backend'": Python would put `backend/` on the import path
instead of the repository root.

⚠️ **Open the site on `http://localhost:3000`, not `127.0.0.1`.** Next blocks
dev assets cross-origin, the JS chunks never load, and the page sits on its
loading screen with no console error at all — the warning only appears in the
dev server's log.

## 3. Credentials

Copy `.env.example` to `.env` and fill in what you need. The file itself
documents which variable does what; the frontier that matters:

| Kind | Variables | Rule |
|---|---|---|
| **Public** (ship in the browser bundle) | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | not secrets by construction — RLS protects the data, not their obscurity |
| **Private** (server only) | `SUPABASE_SERVICE_KEY`, `GROQ_API_KEY`, `GOOGLE_API_KEY`, `COINGECKO_API_KEY`, `FRED_API_KEY` | never in a `NEXT_PUBLIC_*`, never baked into a Docker layer |
| **Service posture** | `API_HOST`, `API_PORT`, `CORS_ORIGINE`, `JETON_AGENTS_RUN`, `LIMITE_REQUETES_PAR_MINUTE` | set by the runtime (compose, the host), **never by `.env`** |

That last row is a real rule, not tidiness: a `.env` gets copied from machine
to machine. Writing `API_HOST=0.0.0.0` in it "for Docker" would also apply it
to a local run, and an API with no general authentication would start
listening on the network.

`.env` is gitignored. `.env.example` contains placeholders only.

### Supabase

The account layer needs a Supabase project. The migrations are plain
PostgreSQL:

```bash
supabase link --project-ref <your-project-ref>
supabase db push
```

Without it, the application still runs — it simply hides the account entry
points, because a sign-in form that cannot work is worse than no form.

## 4. Verification

```bash
# Python: the offline suite — no network, no model calls
python3 -m unittest discover -s tests

# Lint (version pinned; a linter that adds a rule in a minor release would
# turn a repository nobody touched red, which teaches people to ignore it)
pip install ruff==0.15.8 && ruff check .

# Frontend
npm --prefix frontend run build
npx --prefix frontend tsc --noEmit

# Docker
docker compose build
```

The Python suite runs in about 15 seconds and touches no network by
construction. If it ever needs a key, that is a bug.

**Database isolation** has its own proofs, which do need something to run
against:

```bash
./supabase/verifier.sh --mutations       # throwaway Postgres, 13 checks + 6 mutations
python3 supabase/tests/isolation_reelle.py   # the real stack, needs a project
```

## 5. Reproducing the research numbers

Every analysis runs offline, from the frozen JSON:

```bash
python3 -m backend.robustness_analysis
python3 -m backend.power_analysis
python3 -m backend.fee_sensitivity
python3 -m backend.confidence_calibration
python3 -m backend.market_cap_sensitivity
```

Each rewrites its JSON file. To check that a replay changed nothing:

```bash
python3 -m backend.comparer_analyses power_analysis.json
```

⚠️ **`git status` does not measure reproducibility.** Every report carries a
`genere_le` timestamp, so a byte-perfect replay still shows as "modified".
`comparer_analyses` ignores the timestamp and **quantifies** the drift — and
treats booleans separately, because a `depasse_le_seuil` that flips is a
reversed verdict, not a rounding difference.

## 6. One prerequisite that is silent

The USDT price archive (`data/usdt_usd_daily_archive.csv`) is **not
versioned**, so it is absent from a fresh clone. Kraken's API only goes back
about 700 days, so 25 of the 31 backtest periods depend on it. Any campaign
started without it will burn model quota and then fail:

```bash
python3 -m backend.download_usdt_archive
```

It creates `data/` itself and cross-validates against Kraken before writing.
You do not need it to run the product or the test suite — only to re-collect
a campaign.

## 7. Project conventions

- **Code and comments are in French; everything a user reads is in English.**
  The comments explain *why*, not *what*, and carry most of the project's
  reasoning; they were kept in their original language. A test enforces that
  no French string reaches a screen or an HTTP response body.
- **`noyau` means "core".** `backend/noyau/` is the quantitative core.
- **No mocked data anywhere.** `strict_mode=True`: an unavailable source
  raises.
- **The published campaign is frozen.** Any variation is a dated,
  pre-registered experiment in [`../experiments/`](../experiments/), never an
  edit to the reference.
