# Data model

Source of truth: [`supabase/migrations/`](../supabase/migrations/) — nine
plain-PostgreSQL files, applied in order. Nothing in this page is designed on
paper; it is read back from those migrations by
`tests/test_documentation_a_jour.py`.

## 1. The schema

```mermaid
erDiagram
    AUTH_USERS ||--o| PROFILES : "1-1, cascade delete"
    AUTH_USERS ||--o{ PORTFOLIOS : owns
    PORTFOLIOS ||--o{ PORTFOLIO_VERSIONS : "append-only history"

    AUTH_USERS {
        uuid id PK "managed by Supabase Auth (GoTrue)"
        text email
    }
    PROFILES {
        uuid id PK "same id as auth.users"
        text display_name "NULL until chosen, max 60 chars"
        text default_risk_profile "prudent | modere | offensif"
        integer default_horizon_days "CHECK 1..365"
        jsonb default_constraints "object only, max 4 KB"
    }
    PORTFOLIOS {
        uuid id PK
        uuid user_id FK
        text name "unique per user, case-insensitive, among non-archived"
        timestamptz archived_at "soft archive"
    }
    PORTFOLIO_VERSIONS {
        uuid id PK
        uuid portfolio_id FK
        uuid user_id "FORCED by trigger — the client has no authority here"
        integer version "1, 2, 3 ... per portfolio"
        integer capital_cents "integer cents, never a float"
        text risk_profile
        integer horizon_days
        date market_date "which market this was computed on"
        text engine_version
        jsonb allocation "the weights"
        jsonb constraints "frozen WITH the version, not read from the profile"
        jsonb guard_log "what the risk guard corrected, and why"
        jsonb ai_views "the model INPUTS — without them a version cannot replay"
    }
    MARKET_DAILY {
        date quote_date PK
        text ticker PK
        numeric close
        numeric market_cap
        text source "mandatory: 'where does this price come from'"
    }
    DEMO_RUNS {
        text client_hash "HMAC, never a raw IP"
        timestamptz started_at
    }
    ASSISTANT_CALLS {
        text client_hash "HMAC"
        timestamptz called_at
    }
```

Six tables. `auth.users` belongs to Supabase Auth and is never duplicated.

## 2. Table by table

| Table | Why it exists | Mutable | Lifecycle |
|---|---|---|---|
| `profiles` | what the **product** knows about a user — `auth.users` belongs to GoTrue and must not carry business fields | yes | cascades from `auth.users` |
| `portfolios` | a container the user names and renames | yes (name, archive) | soft archive, then cascade |
| `portfolio_versions` | **the result — immutable** | **no, append-only** | deletable, never rewritten |
| `market_daily` | the historical market archive: one row per `(date, asset)` | upsert | kept indefinitely |
| `demo_runs` | the public-demo budget, shared across instances | insert / purge | purged past 24 h |
| `assistant_calls` | the assistant budget, per user and global | insert / purge | purged past 24 h |

## 3. The relational / JSONB rule

> **A column is what you filter, sort or aggregate on. JSONB is what you read
> back whole.**

`risk_profile` and `market_date` are columns: "my balanced portfolios",
"those computed before 1 August" are real queries. `allocation` and
`guard_log` are JSONB: they are displayed entirely or not at all. Exploding
an allocation into rows would only add joins over a five-asset universe;
putting everything into one blob would make the database unqueryable.

`market_daily` goes the other way and gets **columns**, not JSONB, precisely
because every one of its fields is filtered or aggregated individually.

## 4. Design decisions, with their reasons

**Why `portfolio_versions` and not an `UPDATE`.** Changing a constraint does
not correct a past result, it produces a new one. Overwriting would destroy
the only thing that makes an allocation defensible — its reproducibility —
and would make "this portfolio was generated with these preferences"
retroactively false the moment the user changes their mind.

**Why `constraints` is copied into each version** instead of being read from
the profile at display time: same reason. A user who changes their
preferences must not see their old portfolios rewritten under their eyes.

**Why `ai_views` is stored with the result.** The most expensive lesson of
this project, paid twice: *never store an output without the inputs that
produced it*. A version without its views is beautiful and mute — any
question asked two months later requires re-collecting everything.

**Why `capital_cents` is an integer.** A floating-point amount eventually
displays `4999.999999` in a total, on the one screen that shows euros.

**Why no `user_preferences` table.** A preference is an attribute of the
profile, not an entity. One more table would force a join on every screen for
no gain.

**Tables considered and rejected**, with the reason: `portfolio_assets`
(fixed universe), `market_snapshots` (recomputable at zero model cost —
persisting the recomputable is storage without a question),
`agent_runs`/`agent_views` (the chain is not in a request path; its views are
copied into the version that used them), `backtest_runs` (the backtest is
frozen), `audit_logs` (`portfolio_versions` *is* the audit log: append-only,
timestamped, attributed), `chat_*` and `orders`/`positions` (out of scope —
but the schema does not make them impossible: an execution would reference
*the* version it applies).

## 5. Indexes, and the query that justifies each

| Index | Query it serves |
|---|---|
| `portfolios_par_utilisateur (user_id, updated_at DESC) WHERE archived_at IS NULL` | the "my portfolios" screen |
| `portfolios_nom_unique_par_utilisateur (user_id, lower(btrim(name))) WHERE archived_at IS NULL` | two portfolios cannot share a name; partial, so a name is reusable after archiving; case-insensitive because "Balanced" and "balanced" are the same name to whoever reads them |
| `versions_par_portefeuille (portfolio_id, version DESC)` | "the latest version", and the history |
| `market_daily_serie (ticker, quote_date DESC)` | "the price series of one asset by date" |
| `demo_runs_fenetre`, `demo_runs_par_client`, `assistant_calls_*` | sliding-window budget counting |

## 6. What the database guarantees by itself

Two invariants are held by **triggers**, not by application code — because a
route can be rewritten and an RLS policy stops applying under a service key:

1. a version's `user_id` is **forced** from the portfolio's owner. What the
   client sends has no authority whatsoever;
2. any rewrite of a version **raises**, including under the service key.

There is a matching architectural finding, worth knowing before "simplifying"
either layer: removing the `EXISTS` clause from the insert policy produces
**no breach at all** while the trigger works — but breaking both opens the
hole for real ("A wrote into B's portfolio", observed). The two layers cover
each other; neither may be removed on the grounds that tests stay green
without it.

## 7. Size bounds RLS cannot express

Row-level security answers *whose row is this*. It cannot answer *how big may
it be* — a user writing megabytes into their own JSONB columns violates
nothing. Migration `0009` therefore adds four `CHECK` constraints on
`pg_column_size(...)`: 8 KB for `allocation`, `constraints` and `ai_views`,
32 KB for `guard_log`. `pg_column_size` and not `length`, because it measures
the stored size, TOAST included.

## 8. Personal data and deletion

`capital_cents` and `allocation` are the only personal data the product
holds. Account deletion **cascades for real** (`ON DELETE CASCADE` from
`auth.users`) — a soft archive would not satisfy GDPR.

`demo_runs` and `assistant_calls` never carry an IP address, only an HMAC
fingerprint: the project logs no client IP, and these tables do not become
the exception.

## 9. How isolation is proven, not declared

Two proofs, and both matter:

| Proof | What it establishes |
|---|---|
| `./supabase/verifier.sh --mutations` | applies the migrations to a throwaway Postgres, runs 13 checks, then **breaks each defence** to verify the proof turns red — 6 mutations out of 6 caught |
| `supabase/tests/isolation_reelle.py` | 14 checks through the **real stack**: GoTrue → ES256 JWT → PostgREST → RLS |

The first is a hand-written replica; only the second says what the real
`auth.uid()` does.

⚠️ **The verdict rule that applies to every authorisation test:** under RLS an
attack usually ends in **empty**, not in a refusal. An `UPDATE` that touches
no row returns **204 with no body** — indistinguishable from success if you
judge the attacker's response. Every attack is therefore verified **at the
victim**: did their data move?

Three lessons paid while writing those checks, kept here because they
generalise:

1. `auth.uid()` cast `''` to `jsonb`, so an **anonymous** visitor got a SQL
   error instead of an empty set. Found by the check, not by review.
2. Two checks were **vacuous**: one looked for the absence of a row it had
   never tried to create; the other read a column from a query that could
   return **zero rows** — so neither "OK" nor "FAIL". The absence of a verdict
   is not a verdict.
3. The mutation harness itself swallowed `stderr`: **six mutations that were
   never applied** were reported as survivors. Verify the measurement before
   drawing a conclusion from it.

## 10. Applying the migrations

They are plain PostgreSQL and apply as-is:

```bash
supabase link --project-ref <your-project-ref>
supabase db push
```

The application does not create or alter tables at runtime; the migrations
are the only writer of schema.
