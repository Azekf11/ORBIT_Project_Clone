# The quantitative pipeline

The part of the system that decides the weights. **No language model runs
anywhere in this document's subject matter** — the AI produces opinions
upstream, mathematics allocates.

Core: [`backend/noyau/`](../backend/noyau/) (ten modules — read its
`__init__.py` first). `backend/black_litterman.py` is a 205-line façade that
re-exports it, so that no caller changed when the original 3 000-line module
was split.

> ⚠️ **Nothing in `backend/noyau/` should be modified without a proven
> correctness bug.** The published figures depend on it, and
> `tests/test_resultats_publies.py` will say so.

## 1. From market data to euros

```mermaid
flowchart TB
    subgraph IN["Inputs"]
        P["Prices, 181-day window"]
        C["Market capitalisations"]
        V["AI views + measured consistency"]
    end

    subgraph PRIOR["Equilibrium prior — reverse optimisation"]
        SIG["Sigma = Ledoit-Wolf shrinkage<br/>frequency = horizon (30 d)"]
        W["w_market = caps / total caps"]
        PI["Pi = delta · Sigma · w_market<br/>delta = 2.5"]
        SIG --> PI
        W --> PI
    end

    subgraph BL["Black-Litterman"]
        OM["Omega by Idzorek<br/>alpha = (1-c)/c, c capped at 0.95"]
        POST["Posterior returns<br/>tau = 0.05, explicit"]
        OM --> POST
    end

    subgraph OPT["Optimisation"]
        MS["max_sharpe, LONG-ONLY 0..1<br/>risk-free rate 0.0, explicit"]
        FB["fallback min_volatility<br/>when max_sharpe does not converge"]
        UC["USDT capped at 30%"]
        MS --> FB --> UC
    end

    subgraph GUARD["Deterministic risk guard"]
        INT["profile ∩ user constraints<br/>the STRICTER wins"]
        FIX["caps, stablecoin floor,<br/>volatility ceiling, effective N"]
        LOG["every correction logged with its reason"]
        INT --> FIX --> LOG
    end

    OUTP["Weights → euros<br/>largest-remainder rounding<br/>sum = capital, to the cent"]

    P --> SIG
    C --> W
    PI --> POST
    V --> OM
    POST --> MS
    UC --> INT
    LOG --> OUTP

    classDef det fill:#0d2b3e,stroke:#3d9bff,color:#fff
    class PRIOR,BL,OPT,GUARD,SIG,W,PI,OM,POST,MS,FB,UC,INT,FIX,LOG,OUTP det
```

## 2. Black-Litterman, scaled to the view horizon

The starting point is the return vector the market already implies:

```
Π = δ · Σ · w_market
```

- **Π** — equilibrium expected returns
- **δ** — risk aversion, `RISK_AVERSION_DELTA = 2.5`
- **Σ** — covariance, Ledoit-Wolf shrinkage over a **180-day** window
- **w_market** — market-capitalisation weights

Agent views are then blended into this prior with **Idzorek's confidence
treatment**: the measured consistency sets how far the posterior moves from
the prior toward each view.

**Everything lives on the 30-day view horizon.** Mixing a 30-day view with an
annualised covariance was this project's most expensive bug; fixing that one
scale error moved the strategy's gross return from +21.55% to +36.06% on
identical data. The correction is
`CovarianceShrinkage(prices, frequency=horizon_days)`, and `prior_de_marche`
is now the **single place** where the model's time scale is decided — shared
by the backtest and by the live route, with a test pinning the identity to
the float. Do **not** annualise the views instead: compounding +26% over 30
days gives +1646% per year.

Four parameter facts a reviewer will ask about:

- **τ = 0.05, explicit** (`TAU_BLACK_LITTERMAN`) — and almost inert. With
  Idzorek's Ω, both `(τΣ)⁻¹` and `Ω⁻¹` scale as 1/τ, so **τ cancels in the
  posterior mean**: returns are identical from τ = 0.01 to τ = 1.0. It
  survives only in `bl_cov()`. **Consequence for the write-up: the
  prior ↔ view trade-off is not steered by τ here, it is steered by the
  confidence.**
- **Ω by Idzorek** — the closed form from Walters (2014), not a naive linear
  inversion. Since α = (1−c)/c is **0 at c = 1**, Ω = 0 and the market prior
  would be wiped out entirely; `CONFIANCE_MAX = 0.95` caps that. The switch
  was pre-registered, and its measured effect was +0.38 points on the net
  return — far below the design's detection threshold. **A correction of
  principle, never of performance.**
- **Covariance is always regularised** — `CovarianceShrinkage(...).ledoit_wolf()`,
  never the raw empirical matrix.
- **Risk-free rate 0.0, explicit** and identical everywhere (implied prior,
  `max_sharpe`, Sharpe, Sortino). The caveat to write down: FEDFUNDS was 4–5%
  over the period, so a zero rate flatters *every* strategy's Sharpe by the
  same amount — the ranking holds, but "0.46" is not a Sharpe at a real rate.

## 3. Constraints, and the refusal to silently relax

`backend/contraintes.py` intersects two sources of bounds:

- the **profile** (`prudent` / `modere` / `offensif`), whose numbers are
  served by `GET /api/profiles` **from their source** — copying them into a
  UI would guarantee divergence at the first adjustment;
- the **user's own** exclusions and min/max weights.

The stricter bound always wins: you may constrain yourself more than your
profile, never less.

If the intersection is **unsatisfiable**, the API answers **409 and produces
no portfolio**, listing the conflicts one by one. Silently relaxing a bound
would hand back an allocation the user never asked for, under a label
claiming otherwise.

## 4. The risk guard

`backend/risk_guard.py`, applied **after** the optimiser, deterministic, and
not bypassable — not even by extreme views that would push the optimiser to
90% in one asset.

| Profile | Max per risky asset | Stablecoin share | Also bounded |
|---|---|---|---|
| `prudent` | 35% | 20–50% | annualised volatility, effective number of holdings, worst-scenario loss |
| `modere` | 45% | 0–30% | idem |
| `offensif` | 60% | 0–20% | idem |

Every correction is logged with its reason, and the API exposes before/after
weights: a weight is always attributable **either to the model or to a named
rule**, never to an untraceable blend.

⚠️ **A fact that must be stated, not hidden:** on the research side the guard
is deliberately *not* applied — the backtest reports the optimiser's **raw**
output. The `modere` profile would in fact have intervened in **27 of the 31
published periods**. The two numbers describe different things (the backtest
measures the model; the guard protects the user), and confusing them is a
reading error. It is also a strength: one can say the guard **would bite on
87% of periods**, instead of asserting that it "protects".

## 5. The backtest

- **31 contiguous periods** (2024-01-01 → 2026-07-01), rebalancing every 30
  days, estimation window re-estimated at each date (rolling origin).
- **Nine strategies** on the identical price path
  (`backend/noyau/benchmarks.py`): AI (BL + LLM), AI partial (λ = 0.5),
  equal-weight, Markowitz, risk parity, 60/40, 30-day momentum, BTC and ETH
  buy-and-hold.
- **Costs**: 0.10% per trade + 0.05% slippage, weight drift accounted for.
  ⚠️ The published turnover is the **sum of absolute weight changes, not
  halved** — a 30% transfer from one asset to another counts as 60%. Cite the
  convention with the number.
- The curves the UI draws are **replayed in Python** against
  `cumulative_return` to 1e-9: the frontend cannot drift from the published
  figures without a test failing.

Net of costs:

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

**The sentence that summarises the project:** the AI strategy posts the best
**gross** return of the nine and finishes **third net**. The entire gap is
transaction cost, and every attempt to reduce turnover cost more gross return
than it saved in fees.

**Never cite that alone.** The gross edge over BTC is **+0.20 points over 31
periods**, and 0.008% of all-in fees is enough to reverse the ranking.

## 6. Robustness — all offline, all replayable

| Analysis | Module | Verdict |
|---|---|---|
| Bootstrap + jackknife | `robustness_analysis` | the AI/BTC gap is indistinguishable from chance (P = 50.6%) |
| Design power | `power_analysis` | **none of the 36 pairwise duels is decidable** with 31 periods |
| Confidence calibration | `confidence_calibration` | **refuted** — consistency measures timidity, not reliability |
| Fee sensitivity | `fee_sensitivity` | the window where the AI ranks first is 0.8 basis points wide |
| Market-cap sensitivity | `market_cap_sensitivity` | benign in the observed confidence regime |
| Hyperparameter sensitivity | `hyperparam_sensitivity` | `USDT_MAX_WEIGHT` dominates (26.7 pts), then `LLM_CONFIDENCE_SCALE` (12.7) |
| Guard-rail bounds | `garde_fou_sensitivity` | what the guard would have changed, period by period |

Two statements look alike and do not have the same status:

| Phrasing | Status |
|---|---|
| "The design could not detect an effect of this size." | **defensible** — describes the plan |
| "No effect was found." | **not defensible** — claims to describe the world |

The jackknife says the same thing more legibly than a p-value: removing
periods one at a time, **12 of 31 flip the sign on their own**. The published
gap is the residue of a few large periods that cancel out — fragile in both
directions.

The only lead that survives: the AI ranks **3rd of 9 in sideways markets**
versus 6th in trending ones, stable across regime-threshold choices from 5%
to 20%. With 7–16 periods per regime that is a lead, not a publishable
result.

## 7. Reproducing the numbers

```bash
python3 -m backend.robustness_analysis      # bootstrap and regimes
python3 -m backend.power_analysis           # what 31 periods can detect
python3 -m backend.confidence_calibration   # the refuted calibration
python3 -m backend.fee_sensitivity          # ranking against the fee schedule
python3 -m backend.market_cap_sensitivity   # prior sensitivity
python3 -m backend.ablation_agents          # the arms of the ablation

python3 -m backend.comparer_analyses power_analysis.json   # quantify any drift
```

All of them run **offline**, from the frozen files. `comparer_analyses`
ignores the timestamp and *quantifies* the difference from the versioned
version, because `git status` does not measure reproducibility — every report
carries a `genere_le` field, so a perfectly identical replay still shows up as
"modified".
