# Security model

Who can do what, where the boundary is, and how it is proven rather than
declared. Source: [`backend/service/auth.py`](../backend/service/auth.py),
[`frontend/src/lib/supabase.ts`](../frontend/src/lib/supabase.ts),
[`supabase/migrations/0002_rls.sql`](../supabase/migrations/0002_rls.sql).

## 1. Sign-in, and where the password goes

```mermaid
sequenceDiagram
    actor U as User
    participant F as Frontend
    participant G as Supabase GoTrue
    participant P as PostgREST + RLS
    participant A as FastAPI
    participant J as JWKS endpoint

    Note over U,J: 1 — Sign-in. No password ever reaches ORBIT code.
    U->>F: email + password
    F->>G: signInWithPassword
    G-->>F: JWT ES256, session AAL1
    Note over G: GoTrue hashes and stores.<br/>Our schema has NO password column.

    alt Account has a TOTP factor
        F->>G: getAuthenticatorAssuranceLevel
        G-->>F: nextLevel aal2, currentLevel aal1
        F->>U: challenge screen INSTEAD of content
        U->>F: 6-digit code
        F->>G: mfa.verify — the code goes ONLY to GoTrue
        G-->>F: session elevated to AAL2
    end

    Note over U,J: 2 — Reading and writing user data: the BROWSER talks to the database.
    F->>P: select / insert with the USER's JWT
    P->>P: RLS: auth.uid() = user_id
    P-->>F: only this user's rows
    Note over P: An attack usually ends in EMPTY,<br/>not in a refusal: PostgREST filters<br/>rows BEFORE writing, and answers 204.

    Note over U,J: 3 — The authenticated API route.
    F->>A: POST /api/assistant, Authorization Bearer
    A->>J: fetch public keys, cached 3600 s
    J-->>A: JWKS
    A->>A: verify ES256 — algorithm PINNED,<br/>never read from the token header
    A->>P: shared budget, SERVICE KEY<br/>server-side only, never in the browser
    A-->>F: answer, or 401 with a single<br/>message for every rejection cause
```

## 2. Four decisions that carry the security

### No password touches our database

GoTrue hashes and stores. **The application schema has no password column at
all**, and a test verifies that against the migrations. Same for TOTP
secrets: a test pins, at the source, that the 6-digit code only ever goes to
GoTrue and never to an ORBIT route.

### The JWT algorithm is PINNED, never read from the header

This is *the* classic failure in this family. Reading `alg` from the token
enables two attacks, both exercised for real in `tests/test_auth.py`:

- `alg: none` — the signature disappears;
- `alg: HS256` — you sign with the **public** key, which is public.

The project signs with **asymmetric ES256**: the private key never leaves
Supabase, and verification uses the public JWKS key. The concrete
consequence: **reading the backend's entire configuration lets you forge
nothing.**

### Two doors, and confusing them either breaks the product or leaks it

| Door | Behaviour |
|---|---|
| `utilisateur_optionnel` | ORBIT stays explorable **without an account** — that is the shop window |
| `utilisateur_requis` | 401 without a valid token |

⚠️ A token that is **present but invalid** raises in **both** cases. Treating
it as an anonymous visitor would mask an expired session. And a **missing
configuration** returns **503, not 401**: that is the server not being ready,
which is a different fact.

### The service key does only what RLS cannot

The browser writes the user's data through PostgREST with the user's token;
RLS arbitrates. The service key stays **server-side only**, for the one thing
RLS cannot express — shared budgets (public demo, assistant), which count
calls **across all users**. The alternative, "everything through the backend
with the service key", was rejected: it **bypasses** RLS and would force a
hand-written re-implementation, on every request, of what the database
already does.

`demo_runs` and `assistant_calls` are additionally **revoked** for `anon` and
`authenticated`: PostgREST answers 403 rather than advertising a table with
an empty array.

## 3. Two invariants held by the database, not by application code

On `portfolio_versions`:

1. a version's `user_id` is **forced from the portfolio's owner** — what the
   client sends has no authority;
2. any rewrite **raises**, including under the service key, where RLS no
   longer applies.

Append-only is not a convenience. Changing a constraint creates a **version**;
it rewrites nothing. Otherwise "this portfolio was generated with these
preferences" would become false retroactively the moment the user changes
their mind.

## 4. What protects the model quota

`POST /api/agents/run` is the only route that spends the owner's LLM quota,
and the API has no general authentication. Locally that is a sound default;
exposed on the internet it is quota offered to the first scanning script —
and CORS changes nothing, since `curl` performs no origin check.

Hence `JETON_AGENTS_RUN`: when set, the route requires
`Authorization: Bearer <token>`, compared in **constant time**
(`secrets.compare_digest` — `==` lets an attacker measure the correct prefix
by timing). When absent (local), nothing changes. The 401 never distinguishes
"token missing" from "token wrong", and never reflects the expected value.

On top of that, the public demo is bounded server-side: at most 2 launches
per visitor per 24 h, a 5-minute cooldown between launches from the same
address, and only one run at a time for anyone. The assistant has its own
per-user and global budget, shared across instances through the database.

## 5. Transport and request hardening

Both surfaces — API and site — set the same five headers: `nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, HSTS, and a
`Permissions-Policy` that denies camera, microphone, geolocation and payment.
Content-Security-Policy is written for what each surface **actually does**,
measured before being written.

Two request-level bounds on the API:

- **64 KB body cap → 413**, refused on the `Content-Length` header *before*
  the JSON parser runs. No route in this project needs more than a few
  hundred bytes.
- **Sliding-window rate limit** on the 7 compute routes, per address. Read
  routes are never limited: serving a file costs less than keeping the
  accounting.

## 6. How isolation is proven

| Proof | What it establishes |
|---|---|
| `./supabase/verifier.sh --mutations` | throwaway Postgres, 13 checks, then **each defence is broken** to verify the proof turns red — 6 of 6 mutations caught |
| `supabase/tests/isolation_reelle.py` | 14 checks through the **real stack**: GoTrue → ES256 JWT → PostgREST → RLS |
| `tests/test_auth.py`, `tests/test_securite.py` | algorithm pinning, forged tokens, the two doors, error shapes |

⚠️ **The verdict rule for any authorisation test:** under RLS an attack
usually ends in **empty**, not in a refusal. An `UPDATE` touching no row
returns 204 with no body — indistinguishable from success if you only look at
the attacker's response. Every attack is therefore verified **at the
victim**: did their data actually move?

## 7. Limits, stated rather than glossed over

- **The TOTP challenge protects the screen.** RLS policies do not require
  `aal2` — an AAL1 token still talks to PostgREST. Hardening that is the
  first thing to do before real users.
- **`mailer_autoconfirm` is on**: signing up opens a session without an email
  round-trip. Fine for an internship demo, not for production.
- **No order is ever executed, and none can be.** There is no code path to
  any exchange or broker in this repository — a property of the code, not a
  display policy.
