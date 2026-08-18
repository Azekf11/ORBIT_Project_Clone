# The research record

These notes are the scientific log of the project: what was measured, how,
and what it refuted. **They are in French**, the language they were written
in — translating them would have meant rewriting reasoning that is cited by
the report, with no gain in accuracy. The engineering documentation one level
up is in English.

Each note is self-contained and dated by its content, not by a session. The
figures they carry are the ones frozen in the repository's JSON files, and
`tests/test_analyses.py` fails if a replay moves a published conclusion.

## The results

| Note | What it establishes |
|---|---|
| [`backtest-31-31-resultat-final.md`](backtest-31-31-resultat-final.md) | the published campaign: 31 periods, nine strategies, net and gross |
| [`benchmarks-metriques-backtest.md`](benchmarks-metriques-backtest.md) | how each benchmark and each metric is computed |
| [`correction-horizon-black-litterman.md`](correction-horizon-black-litterman.md) | **the project's worst bug**: a 30-day view against an annualised prior, and what fixing it moved |
| [`ablation-multi-agents.md`](ablation-multi-agents.md) | the ten-agent arm against the single analyst — nine arms, 36 duels, **none decidable** |
| [`agent-mere-formalisation.md`](agent-mere-formalisation.md) | the code/LLM boundary: λ is not a parameter, it is a behavioural statistic |

## The refutations — the results that did not go the hoped-for way

| Note | Verdict |
|---|---|
| [`calibration-confiance.md`](calibration-confiance.md) | the measured confidence does **not** predict accuracy once view magnitude is partialled out (ρ = −0.046, p = 0.61) |
| [`robustesse-statistique.md`](robustesse-statistique.md) | bootstrap and jackknife: the AI/BTC gap is indistinguishable from chance (P = 50.6%); 12 of 31 periods flip the sign alone |
| [`puissance-du-plan.md`](puissance-du-plan.md) | pre-registered power analysis: **none of the 36 pairwise duels is decidable** with 31 periods |
| [`sensibilite-frais.md`](sensibilite-frais.md) | the window where the AI ranks first is 0.8 basis points wide |

## The audits

| Note | Subject |
|---|---|
| [`quantitative-hypothesis-audit.md`](quantitative-hypothesis-audit.md) | **226 parameters** classified A/B/C, 30 without a written justification — including the audit's own methodological flaw |
| [`audit-des-parametres.md`](audit-des-parametres.md) | the parameters pinned to their audited values |
| [`audit-des-sources.md`](audit-des-sources.md) | provenance: can a stored weight be traced back to the data that produced it? |
| [`provenance-des-decisions.md`](provenance-des-decisions.md) | where the provenance chain breaks, and why it breaks **upstream** |
| [`sensibilite-hyperparametres.md`](sensibilite-hyperparametres.md) | which hyperparameter actually moves the result (`USDT_MAX_WEIGHT`, by a wide margin) |
| [`sensibilite-market-cap.md`](sensibilite-market-cap.md) | the market-cap approximation, measured — and the regime in which it stays benign |

## The engineering decisions

| Note | Subject |
|---|---|
| [`moteur-de-risque.md`](moteur-de-risque.md) | VaR, CVaR, correlations, concentration, stress scenarios |
| [`bornes-du-garde-fou.md`](bornes-du-garde-fou.md) | why 45% and not another number — and what the guard would have changed |
| [`couche-produit.md`](couche-produit.md) | user profile, traceable recommendation, paper portfolio |
| [`systeme-multi-agents.md`](systeme-multi-agents.md) | the ten agents, their roles and their prompts |
| [`ce-que-le-backtest-teste-vraiment.md`](ce-que-le-backtest-teste-vraiment.md) | **the scope clarification**: what the published campaign does and does not measure |

## The rule these notes exist to serve

Two statements look alike and do not have the same status:

| Phrasing | Status |
|---|---|
| "The design could not detect an effect of this size." | **defensible** — it describes the plan |
| "No effect was found." | **not defensible** — it claims to describe the world |

`tests/test_vocabulaire_scientifique.py` sweeps the whole repository for the
phrasings this project forbids itself, and the notes above are allowed to
quote them only where they exist to forbid them.
