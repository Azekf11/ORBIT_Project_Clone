# Audit des hypothèses quantitatives

**Date : 2026-08-06. Périmètre : audit de l'existant. Aucune valeur n'a été
modifiée, aucun prompt, aucun seuil, aucun protocole.**

Commandé après une revue externe dont l'exigence est reprise telle quelle :

> *« Aucun résultat IA sorti de nulle part. Tout doit être une chaîne logique
> et traçable, et aucun paramètre par défaut de librairie ne doit être utilisé
> sans justification. »*

Règle d'écriture de ce document : **« la valeur par défaut de la librairie »
n'est jamais une justification. « c'est une convention courante » non plus.
« la valeur est raisonnable » non plus.** Un paramètre sans justification
écrite dans le dépôt est marqué **NON SOURCÉ**, quelle que soit sa
plausibilité.

## Couverture

**226 paramètres fichés sur cinq domaines. 30 trous confirmés** après passage
devant un contradicteur chargé de trouver la justification manquée.

| Domaine | Paramètres | Trous confirmés |
|---|---:|---:|
| Optimiseur / PyPortfolioOpt | 36 | 6 |
| Black-Litterman | 39 | 5 |
| Covariance et rendements | 34 | 6 |
| Garde-fou de risque et coûts | 56 | 8 |
| Agents et LLM | 61 | 5 |

## ⚠️ Un défaut de CET audit, à connaître avant de le citer

**Trois réfutations sur dix ont cité ce document lui-même comme la
« justification écrite » du paramètre.** Le rapport a été rédigé pendant que
l'audit tournait ; les agents contradicteurs l'ont lu et ont pris ma propre
classification pour une source.

C'est circulaire, et **ces trois-là n'établissent rien** : `verbose`,
`risk_aversion` de `BlackLittermanModel`, et `block_size` de sklearn restent
NON SOURCÉS. Le défaut est consigné plutôt que corrigé en silence, et la leçon
vaut au-delà de ce projet : **un audit qui écrit dans le dépôt qu'il audite
contamine ses propres preuves.**

Les sept autres réfutations ont été vérifiées à la main, et **cinq sont
fondées** — voir « Réfutations retenues » plus bas.

---

# PARTIE 1 — Les défauts de librairie hérités en silence

C'est le cœur de la demande. Chaque ligne ci-dessous est un argument que le
projet **ne passe pas**, dont la valeur vient donc de la signature de la
librairie installée.

## 1.1 — Ceux qui peuvent changer un chiffre publié

| Paramètre | Valeur héritée | Site d'appel | Effet possible |
|---|---|---|---|
| **`nan_to_num` sur les rendements** | tout rendement NaN → **0,0** avant estimation | `pypfopt/risk_models.py:459`, en aval de `noyau/optimiseur.py:68` | **Un trou de cotation devient un rendement nul.** Biaise la covariance vers le bas et fabrique une observation qui n'a pas eu lieu. Aucune trace, aucun avertissement. |
| **statut `optimal_inaccurate` accepté** | pypfopt accepte `optimal` **et** `optimal_inaccurate` | `pypfopt/base_optimizer.py:314-317` | Un portefeuille issu d'une résolution que le solveur déclare imprécise serait retenu sans distinction. **MESURÉ le 2026-08-06 : 0 période sur 31 du bras C.** Les avertissements observés viennent des fixtures de test, pas des données réelles. Le risque reste ouvert (rien ne le détecte si ça arrive), mais il n'a pas mordu. |
| **`clean_weights(cutoff=1e-4)`** | poids < 0,01 % mis à **zéro** | `noyau/optimiseur.py:220` | Modifie les poids publiés après optimisation. Silencieux. |
| **`clean_weights(rounding=5)`** | arrondi à 1e-5 | `noyau/optimiseur.py:220` | Idem, et interagit avec la convention d'arrondi maison (`_arrondir_a_somme_un`). |
| **`shrinkage_target="constant_variance"`** | 1 cible sur 3 (`constant_variance` / `single_factor` / `constant_correlation`) | `noyau/optimiseur.py:68` | Change la matrice de covariance, donc le posterior, donc les poids. **Choix jamais discuté.** |
| **`log_returns=False`** | rendements **arithmétiques** (`pct_change`) | `noyau/optimiseur.py:66-68`, `benchmarks.py` | Convention de rendement du modèle entier, jamais écrite. |
| **`compounding=True`** de `mean_historical_return` | moyenne **géométrique** (CAGR) | `noyau/benchmarks.py:60` | Les rendements attendus des stratégies de comparaison sont des CAGR, pas des moyennes arithmétiques. |
| **`fix_method="spectral"`** | valeurs propres négatives mises à zéro, systématiquement | `pypfopt/risk_models.py:423` | Toute covariance passe par cette réparation, à chaque période, sans journal. |
| **`solver=None` → OSQP**, `eps_abs=eps_rel=1e-5`, `max_iter=10000` | choisi par cvxpy | `noyau/optimiseur.py:197`, `:218` | Ni le solveur ni ses tolérances ne sont fixés. **MESURÉ sur le chemin réel : CLARABEL s'écarte d'OSQP de 3,4e-10, SCS de 2,1e-7, SCIPY échoue.** L'écart est donc négligeable aujourd'hui — mais `requirements.txt` n'autorise qu'une fourchette (`cvxpy>=1.9.2,<2`), donc le solveur effectif peut changer sans que rien ne le dise. |
| **Repli `min_volatility` non ENREGISTRÉ** | — | `noyau/optimiseur.py:204-219` | Quand max-Sharpe est infaisable, l'optimiseur bascule sur la variance minimale — décision **affichée** (`print`) mais **jamais stockée**. ⚠️ **Correction du 2026-08-06 : une première version de ce rapport écrivait « impossible de savoir a posteriori ». C'était FAUX.** Le repli se RECONSTRUIT en rejouant chaque période et en observant quelles lèvent l'exception. **MESURÉ sur le bras C : 3 périodes sur 31** — 2025-11-21, 2026-03-21, 2026-06-19. Le défaut réel est donc plus étroit : l'information n'est pas *stockée*, mais elle n'est pas *perdue*. |
| **`jac=None`** (Risk Parity) | gradient par différences finies, `eps≈1,49e-8` | `noyau/benchmarks.py:133-140` | Précision de la stratégie ERC, qui est l'une des neuf publiées. |
| **`ddof=1`** sur 31 observations | pandas | `noyau/metriques.py:59` | Convention d'écart-type des métriques publiées (Sharpe…). Jamais écrite. |
| **`corr()` — Pearson, `min_periods=1`** | pandas | `backend/risk.py:268` | Méthode de corrélation du rapport de risque. |

## 1.2 — Ceux qui sont inertes sur le chemin actuel (mais restent non sourcés)

| Paramètre | Valeur héritée | Pourquoi c'est inerte **aujourd'hui** |
|---|---|---|
| `BlackLittermanModel.risk_aversion = 1` | défaut pypfopt | Le projet n'appelle pas `bl_weights()` ; il prend `bl_returns()` et optimise avec son propre delta. **Inerte tant que ce chemin ne change pas.** |
| `BlackLittermanModel.risk_free_rate = 0.0` | défaut pypfopt | Coïncide avec le taux du projet. Inerte **par coïncidence**, pas par choix. |
| `market_neutral` | défaut pypfopt | Non atteignable : le portefeuille est pleinement investi par construction. |
| `returns_data=False` | défaut pypfopt | Correct — on passe bien des prix. Non sourcé quand même. |
| `assume_centered=False`, `block_size=1000` | défauts sklearn | Hérités deux niveaux plus bas, jamais examinés. |
| `verbose=False` | défaut pypfopt | Sans effet numérique. |

## 1.3 — Le couplage silencieux : τ hérité dans deux scripts d'analyse

`TAU_BLACK_LITTERMAN = 0.05` est fixé explicitement dans
`noyau/config.py` et passé dans `noyau/optimiseur.py`. **Mais deux scripts
d'analyse construisent leur propre `BlackLittermanModel` sans passer τ** :

- `backend/confidence_sensitivity.py:118-123`
- `backend/market_cap_sensitivity.py:185-191`

Ils héritent du défaut PyPortfolioOpt, qui vaut **aussi 0,05** — donc **aucun
chiffre publié ne diverge aujourd'hui**. Mais la constante du projet et la
valeur effective de ces deux analyses ne sont **pas reliées** : changer
`TAU_BLACK_LITTERMAN` ferait diverger deux analyses publiées sans qu'aucun
test ne parle. C'est le motif « deux sources de vérité » que le projet
pourchasse ailleurs, présent ici.

---

# PARTIE 2 — Les paramètres du projet

## 2.1 — Justifiés par un raisonnement écrit

| Paramètre | Valeur | Où | Nature de la justification |
|---|---|---|---|
| `frequency=horizon_days` (covariance) | 30 j | `noyau/optimiseur.py:62-68` | **Scientifique.** C'est le défaut n°1 du projet, corrigé et documenté (`correction-horizon-black-litterman.md`) : des vues à 30 j confrontées à un prior annualisé. |
| `CRYPTO_TRADING_DAYS_PER_YEAR = 365` | 365 | `agents/indicators.py:29-32` | **Scientifique.** Les cryptos se négocient tous les jours ; 252 est une convention actions. |
| `risk_free_rate = 0.0` | 0,0 | partout | **Explicite et cohérent**, avec sa réserve écrite : FEDFUNDS vaut 4-5 % sur la période, donc « 0,46 » n'est pas un Sharpe à taux réel. |
| `CONFIANCE_MAX = 0.95` | 0,95 | `noyau/config.py` | **Scientifique et préenregistrée** (expérience 14), avec ses 4 prédictions vérifiées. ⚠️ La fiche dit elle-même que **0,95 reste un choix, pas une grandeur estimée**. |
| `TAU_BLACK_LITTERMAN = 0.05` | 0,05 | `noyau/config.py` | **Partielle.** Explicité et mesuré inerte sous Idzorek (τ s'annule dans la moyenne posterior) — mais la valeur 0,05 elle-même reste celle de la librairie, retenue « pour ne déplacer aucun chiffre publié ». |
| `USDT_MAX_WEIGHT = 0.30` | 30 % | `noyau/config.py` | **Produit.** Choix de conception, appliqué partout et testé. |
| `SEUIL_VUE_NULLE_PTS = 0.5` | 0,5 pt | `agents/chief_agent.py:70` | **Scientifique de conception** : garantit qu'un stablecoin reste à zéro sans dépendre d'une consigne de prompt. La valeur 0,5 elle-même n'est pas sourcée. |
| Bornes de l'agent mère λ ∈ [0,1] | — | `agents/chief_agent.py:212-214` | **Scientifique.** Interdit inversion et amplification. Mesuré : 17 refus sur 155. |
| `LLM_CONFIDENCE_SCALE = 5` | 5 | `noyau/config.py` | **NON SOURCÉE dans sa valeur.** Le principe (dispersion → confiance) est justifié et testé ; le coefficient 5 ne l'est pas. Voir C-4. |
| Frais 0,10 % + glissement 0,05 % | 0,15 % | `noyau/config.py` | **Empirique, et testée** : `fee_sensitivity` balaie 0 → 2 % et montre que le classement tient de 0,05 % à 0,29 %. **C'est le paramètre le mieux traité du projet.** |
| `BACKTEST_LOOKBACK_DAYS = 180` | 180 j | `noyau/config.py` | **Auditée** (`audit-des-parametres.md`) — paramètre épinglé par test. |
| Rebalancement 30 j | 30 j | grille du backtest | **Produit / sujet de stage.** Aucune sensibilité mesurée. Voir B-3. |

## 2.2 — Le garde-fou de risque

Le code **déclare lui-même** que ces valeurs ne sont pas des standards :

> *« Les valeurs par défaut correspondent au profil "modéré". Elles ne sont
> pas des standards de l'industrie — ce sont des choix, et ils doivent être
> présentés comme tels dans le rapport. »* (`risk_guard.py`)

C'est honnête, et **ce n'est pas une justification du nombre**.

| Borne | Valeur | Justification écrite | Verdict |
|---|---|---|---|
| `poids_max_par_actif` (modéré) | **45 %** | Le commentaire justifie **l'existence** du plafond (« sans lui, l'optimiseur se rabat sur un actif unique »), **jamais la valeur 45**. | **NON SOURCÉ** |
| `nombre_effectif_actifs_min` (modéré) | **2,0** | **Aucun commentaire.** | **NON SOURCÉ** |
| `nombre_effectif_actifs_min` (prudent) | 2,5 | Raisonnement écrit (« 2,5 et non 3 : une grosse poche de refuge concentre mécaniquement ») | Justifié en **relatif**, pas en absolu |
| `perte_max_scenario` (prudent) | 35 % | Raisonnement écrit et chiffré | Justifié |
| Toutes les bornes du profil `offensif` | 0,60 / 1,5 / 0,20 / 0,90 / 0,65 | **Aucune** | **NON SOURCÉ** |

### La contradiction mesurée entre le backtest et le produit

**Mesuré sur les 31 périodes :**

| Bras | Périodes violant le profil « modéré » |
|---|---|
| C — chaîne à 10 agents | **28 / 31** |
| **B — la stratégie PUBLIÉE** | **27 / 31** |

Détail : `poids_max_par_actif` franchi 27-28 fois, `nombre_effectif_actifs_min`
19-20 fois.

**Le backtest n'applique PAS le garde-fou ; `POST /api/recommend` l'applique.**
Les chiffres publiés décrivent donc un portefeuille que le profil « modéré »
du produit refuserait dans 27 périodes sur 31.

Ce n'est pas un bug — c'est la séparation recherche / produit. Mais **aucun
document ne l'énonçait avant cet audit**, et un lecteur qui compare les deux
surfaces conclurait à une incohérence.

### Antériorité

`risk_guard.py` existe depuis avant la campagne du bras C : **45 % et 2,0 ont
été choisis avant de voir les résultats C/D**. Ils l'ont en revanche été
**après** la publication du bras B. Rien n'indique qu'ils aient été ajustés
sur ces résultats, et rien ne le prouve non plus — il n'y a pas de
préenregistrement pour ces bornes.

---

# PARTIE 3 — Trace numérique complète d'une période réelle

Période **2025-02-24 → 2025-03-26**, actif **BTC-USD**. Toutes les valeurs
viennent de `agents_campaign_progress.json`, aucune n'est synthétique.

| # | Étape | Valeur | Nature de la transformation |
|---|---|---|---|
| 1 | Échantillons bruts du LLM | `[+3,0 %, −2,0 %, +5,0 %]` | **LLM** (3 appels, Llama 3.1 8B) |
| 2 | Vue du spécialiste | `+2,00 %` = moyenne | **code déterministe** ✅ recalculé |
| 3 | Dispersion | `3,606` = écart-type `ddof=1` | **code déterministe** ✅ recalculé |
| 4 | Consistance | `0,8473 = 1/(1+5×0,03606)` | **code déterministe + constante humaine (le 5)** ✅ recalculé |
| 5 | Vue proposée par l'agent mère | `+1,00 %` | **LLM** |
| 6 | λ déduit | `1,00 / 2,00 = 0,50` | **code déterministe** ✅ recalculé |
| 7 | λ projeté sur [0,1] | `0,50` (inchangé ici) | **code déterministe** |
| 8 | Vue retenue | `+1,00 %` → `0,01` | **code déterministe** |
| 9 | Confiance retenue | `min(0,850 déclarée ; 0,8473 mesurée) = 0,8473` | **code déterministe** |
| 10 | Poids de marché | `66,08 %` = cap / Σcaps | **dérivé des données** (CoinGecko) |
| 11 | Prior d'équilibre Π | `+0,039447 = δ·Σ·w` | **code + librairie** (Σ de Ledoit-Wolf) |
| 12 | Posterior | `+0,007523` | **librairie** (PyPortfolioOpt, Idzorek) |
| 13 | Poids brut | `0,70000000` | **librairie** (cvxpy/OSQP) |
| 14 | `clean_weights` | `0,700000` | **défaut de librairie** (cutoff 1e-4) |
| 15 | Poids stocké | `0,700000` | — |

**Écart entre le rejeu et le poids stocké : `0,00e+00`.**

### Ce que cette trace démontre

✅ **Le portefeuille se reconstruit intégralement sans une ligne de texte du
LLM.** `raisonnement` et `risque_principal` peuvent être supprimés : les
poids sont inchangés. La reproductibilité numérique ne dépend d'aucune prose.

### Où la chaîne se casse quand même

⚠️ **Trois ruptures, toutes en amont de l'étape 1.**

**(a) Les ENTRÉES de l'agent ne sont pas stockées.** `vues_par_specialiste`
contient `vue_pct`, `dispersion_pct`, `confiance`, `echantillons_pct`,
`raisonnement`, `risque_principal` — et **aucun champ portant les indicateurs
montrés au modèle**. La chaîne remonte de la vue aux échantillons, jamais des
échantillons aux données qui les ont provoqués.

**(b) Les affirmations chiffrées du raisonnement ne se vérifient pas — et
l'une d'elles diverge.** Le raisonnement BTC affirme *« volatilité annualisée
de 44,98 % »*. Or la seule volatilité stockée (`bl_diagnostics`) vaut 0,13339
à l'horizon 30 j, soit **46,53 %** annualisée. Cause identifiée :

- l'**agent** voit `returns.std() × √365` — écart-type brut (`indicators.py:52`) ;
- le **modèle** utilise `CovarianceShrinkage(frequency=30).ledoit_wolf()`.

Deux estimateurs de volatilité coexistent dans le même pipeline, l'agent
raisonne sur celui que le modèle n'utilise pas, et **seul celui du modèle est
enregistré**. L'affirmation « 44,98 % » est donc une **assertion LLM non
vérifiable depuis le dossier**, même si elle est probablement exacte.

L'affirmation *« drawdown actuel de 13,75 % »* n'est reliée à **aucune valeur
stockée**.

**(c) Le contexte macro est stocké SYNTHÉTISÉ, pas sourcé.** Le champ `macro`
porte `regime`, `synthese`, `facteurs_favorables/defavorables` — des phrases
citant « Fed 4,72 % » et « Fear & Greed 63,1 ». **Sans horodatage, sans URL,
sans série brute, sans identifiant d'observation.** Les valeurs viennent bien
de FRED et d'alternative.me (`noyau/sources.py`), mais le lien
source → horodatage → valeur brute → entrée d'agent **n'est pas conservé**.

### Deux subtilités de reproductibilité trouvées en traçant

1. **Les vues des spécialistes sont arrondies à 2 décimales** dans le fichier
   (`−7,67 %` pour une moyenne exacte de `−7,6667 %`). λ recalculé depuis le
   fichier hérite donc d'une erreur d'arrondi. Sans conséquence sur les poids
   (les vues entrant dans BL sont stockées à part), mais la moyenne exacte
   n'est pas récupérable.
2. **Les confiances stockées ont été calculées sous `CONFIANCE_MAX = 1.0`.**
   Depuis la bascule à 0,95 (expérience 14), recalculer une confiance depuis
   `echantillons_pct` donne un **autre nombre** — constaté sur USDT
   (0,97 stocké, 0,95 recalculé). `--verifier` ne le voit pas, car il rejoue
   les confiances **stockées** sans les redériver. **La campagne reste donc
   auto-cohérente, mais un rejeu « depuis le brut » ne la reproduit plus.**

---

# PARTIE 4 — Protocole de l'expérience « shrinkage déterministe »

**NON EXÉCUTÉE. Conçue ici, à préenregistrer avant toute exécution.**

## Hypothèse

> **H₀** : l'agent mère n'apporte rien qu'un rétrécissement déterministe des
> vues des spécialistes ne produirait.
>
> **H₁** : à rétrécissement équivalent, l'arbitrage de l'agent mère produit
> un portefeuille différent, et l'écart n'est pas explicable par le seul λ.

## Variables

- **Indépendante** : la règle de consolidation — `λ` fixe et déterministe
  contre arbitrage LLM.
- **Dépendantes** (déclarées d'avance) : rendement net cumulé, turnover moyen,
  écart de poids L1 à l'allocation du bras C, nombre effectif d'actifs,
  et **fraction du chemin prior → vue parcourue**.

## Choix de λ SANS regarder les résultats du bras C

C'est le point critique — sélectionner λ sur la performance du bras C
fabriquerait le résultat. Trois candidats, chacun défini par une règle
**indépendante de toute performance** :

| λ | Règle de sélection | Fuite possible ? |
|---|---|---|
| **1,00** | aucun shrinkage — c'est **exactement le bras D**, déjà collecté | aucune |
| **0,783** | médiane empirique de λ observée sur le bras C | ⚠️ **dérivée du bras C** — mais de son COMPORTEMENT, pas de sa performance |
| **0,50** | valeur ronde fixée a priori, à mi-chemin | aucune |

⚠️ **Le λ = 0,783 porte une fuite résiduelle** : il est calculé sur les mêmes
31 périodes qui servent à conclure. Il doit être déclaré **exploratoire**, et
seuls λ = 1,00 et λ = 0,50 peuvent porter un statut confirmatoire.

Une alternative propre existe et devrait être préférée : **calculer λ sur les
15 premières périodes, évaluer sur les 16 suivantes.** Elle coûte de la
puissance sur un échantillon déjà insuffisant — arbitrage à trancher au
préenregistrement, pas après.

## Protocole

1. Pour chaque période et chaque actif, partir de `vues_par_specialiste[t].vue_pct`.
2. Appliquer `vue = λ × vue_spécialiste`, **sans aucun appel de modèle**.
3. Confiances : reprendre **celles des spécialistes** (`confiance` mesurée),
   jamais celles de l'agent mère — sinon deux variables changent à la fois.
4. Passer par `allocation_pour(...)`, le **même** chemin que les bras A/B′/C/D.
5. Comptabiliser avec `bl.compute_turnover` et le barème 0,15 %, comme
   l'ablation.

## Test statistique

Identique au reste du projet, sans exception : différence appariée en
log-rendements par période, bootstrap à graine fixe (`SEED = 20260803`),
IC 95 %, **et publication systématique de l'effet minimal détectable**. Un
duel « indistinguable » est attendu — l'expérience 13 le garantit — et ne
renseignera pas sur l'architecture.

## Risques de fuite identifiés

1. **Sélection de λ sur la performance** — traitée ci-dessus.
2. **Choix du nombre de λ testés** : chaque λ supplémentaire est un test de
   plus. Trois maximum, déclarés d'avance, correction de Holm.
3. **Confiances de l'agent mère** : les réutiliser ferait varier deux choses.
4. **Arrondi** : l'agent mère arrondit 82 % de ses vues au demi-point. Un λ
   déterministe n'arrondit pas. **Si l'écart mesuré est attribué au
   shrinkage alors qu'il vient de l'arrondi, la conclusion est fausse** — il
   faut donc un quatrième bras `λ fixe + arrondi au demi-point` pour séparer
   les deux, ou renoncer à attribuer l'effet.

## Exigences de préenregistrement

**✅ La fiche est écrite : `experiments/preenregistrements/15-shrinkage-deterministe.md`.**
Elle déclare d'entrée sa propre faiblesse — elle est posée APRÈS avoir vu les
résultats du bras C, donc toute conclusion qu'elle porte a un statut inférieur
à celui de l'ablation. Elle tranche aussi d'avance les deux arbitrages qui,
décidés après coup, invalideraient l'expérience : le statut exploratoire de
λ = 0,783, et l'ajout d'un bras « λ fixe + arrondi » pour séparer le
rétrécissement de l'arrondi.

**Elle n'a pas été exécutée**, et ne doit pas l'être avant que les corrections
issues de cet audit soient décidées.

---

# PARTIE 5 — Classement final

## A. JUSTIFIÉ

| Paramètre | Pourquoi il passe |
|---|---|
| `frequency=horizon_days` | Défaut n°1 corrigé, documenté, testé, avec la solution alternative rejetée et expliquée |
| Frais 0,15 % tout compris | Sensibilité complète publiée (0 → 2 %), bascules chiffrées |
| `CRYPTO_TRADING_DAYS_PER_YEAR = 365` | Raisonnement de domaine explicite |
| `risk_free_rate = 0.0` | Explicite, cohérent partout, réserve écrite |
| Bornes λ ∈ [0,1] de l'agent mère | Garantie de conception, mesurée (17 refus / 155) |
| `BACKTEST_LOOKBACK_DAYS = 180` | Audité et épinglé |
| `SEED = 20260803` | Fixe, pour que tout chiffre cité se rejoue |

## B. JUSTIFIÉ MAIS EXIGE UNE ANALYSE DE SENSIBILITÉ

| Paramètre | Ce qui manque |
|---|---|
| **B-1 `TAU_BLACK_LITTERMAN = 0.05`** | Mesuré inerte sous Idzorek, mais **actif dans `bl_cov()`** (1,8 pt de poids à τ=1). La valeur reste celle de la librairie. |
| **B-2 `CONFIANCE_MAX = 0.95`** | Préenregistrée et vérifiée, mais **0,95 est un choix, pas une estimation** — la fiche le dit elle-même. |
| **B-3 Rebalancement 30 j** | **Aucune sensibilité.** Un pas de 15 ou 60 j changerait turnover, frais et probablement le classement. |
| **B-4 `USDT_MAX_WEIGHT = 30 %`** | **MESURÉ : le poids USDT est exactement au plafond sur 24 périodes sur 31 (77 %).** La contrainte est donc SATURÉE la plupart du temps : ce n'est pas une borne de sécurité, **c'est elle qui fixe l'allocation du refuge**. Aucune sensibilité publiée. |
| **B-5 `SEUIL_VUE_NULLE_PTS = 0,5`** | Le principe est justifié, la valeur non. **MESURÉ : 21 couples sur 155 déclenchés (13,5 %).** Un seuil à 0,3 ou 0,8 changerait ce compte, donc les vues, donc les poids. |
| **B-6 Aversion au risque δ** | Utilisée pour le prior d'équilibre ; sa valeur n'a pas de sensibilité publiée. |
| **B-7 `weight_bounds = (0, 1)`** | Écrit explicitement, mais **coïncide exactement avec le défaut PyPortfolioOpt**, et aucun texte ne justifie *pourquoi* long-only sans levier plutôt que `(-1, 1)`. |

## C. NON SOURCÉ / À RÉSOUDRE

| # | Problème | Gravité |
|---|---|---|
| **C-1** | **`nan_to_num` : un rendement manquant devient 0,0** dans Ledoit-Wolf, sans trace. Viole le principe n°1 du projet (« aucune donnée mockée ») **à l'intérieur d'une librairie**. | 🔴 |
| **C-2** | **`optimal_inaccurate` accepté** par pypfopt sans distinction, et **rien ne le détecterait**. MESURÉ : 0 période sur 31 concernée — le risque est réel mais n'a pas mordu. Reste non sourcé : le projet n'a jamais CHOISI d'accepter ce statut. | 🟠 |
| **C-3** | **Provenance rompue** : les entrées des agents ne sont pas stockées ; les affirmations chiffrées du raisonnement ne se vérifient pas, et l'une diverge (44,98 % contre 46,53 %). | 🔴 |
| **C-4** | **`LLM_CONFIDENCE_SCALE = 5`** — le coefficient qui transforme une dispersion en confiance, donc **qui pilote tout l'arbitrage prior ↔ vue**. Aucune justification de la valeur. | 🔴 |
| **C-4bis** | **`ddof = 1` sur N = 3 échantillons** (`agents/market_agents.py:248`, `statistics.stdev`, jamais écrit). Sur trois tirages, `n−1` contre `n` change la dispersion d'un facteur **√(3/2) ≈ 1,22** — donc change la confiance, donc l'arbitrage prior ↔ vue. **Ce paramètre se multiplie avec C-4 : ensemble, ils fixent entièrement le régime de confiance du bras C.** | 🔴 |
| **C-4ter** | **Valeur de repli `50.0`** quand haut = bas dans « position dans la fenêtre » (`agents/indicators.py:63`). Une valeur **fabriquée** est montrée à l'agent, dans un projet dont le principe n°1 interdit les valeurs de repli inventées. | 🔴 |
| **C-5** | ~~**`poids_max_par_actif = 45 %`** — non sourcé, et la stratégie publiée le viole 27 fois sur 31.~~ ✅ **CLOS le 2026-08-13** par l'expérience 19 ([bornes-du-garde-fou](bornes-du-garde-fou.md)) : la valeur est **un minimum LOCAL** du balayage 0,20 → 1,00 (sommet à 0,30), donc elle n'a pas été réglée sur ces données ; son coût sur ce chemin vaut **3,90 pt**, et la contradiction backtest / produit est chiffrée (**+28,54 pt**, dont le signe **s'inverse** au retrait de 3 périodes sur 31). La valeur n'a PAS été modifiée. | ✅ |
| **C-6** | **`nombre_effectif_actifs_min = 2,0`** — aucun commentaire, aucune source. | 🟠 |
| **C-7** | **`shrinkage_target = "constant_variance"`** — une cible sur trois, jamais discutée, change la covariance. | 🟠 |
| **C-8** | **`clean_weights(cutoff=1e-4, rounding=5)`** — modifie les poids publiés après optimisation. | 🟠 |
| **C-9** | **τ hérité dans deux scripts d'analyse** — même valeur aujourd'hui, divergence garantie demain. | 🟠 |
| **C-10** | **`log_returns=False`** et **`compounding=True`** — les conventions de rendement du projet entier ne sont écrites nulle part. | 🟠 |
| **C-11** | **`solver` et tolérances non fixés** — une mise à jour de cvxpy peut déplacer les poids publiés. | 🟠 |
| **C-12** | **Bornes du profil `offensif`** (0,60 / 1,5 / 0,20 / 0,0 / 0,90 / 0,65) — **six valeurs, aucune justification.** Plus `part_stablecoin_min = 0,20` du profil prudent, et `cvar_95_horizon_max = None` hérité du défaut de la dataclass sur deux profils : **une contrainte de risque déclarée mais jamais active.** | 🟠 |
| **C-15** | **Fenêtres de performance 7 / 30 / 90 j** montrées aux agents (`indicators.py:71-73`) — les données d'entrée du raisonnement, sans justification. | 🟠 |
| **C-16** | **Tolérances `1e-9`** de détection des dépassements de l'agent mère (`chief_agent.py:201,219,228,236`) et `−1e-9` des poids négatifs. Elles décident de ce qui est **compté** comme un refus — donc du chiffre « 17 refus sur 155 ». | 🟡 |
| **C-17** | **`np.quantile(interpolation='linear')`** — défaut numpy sur la VaR empirique (`risk.py:138`, `:199`). Le docstring justifie le quantile *empirique*, jamais sa méthode d'interpolation. | 🟡 |
| **C-13** | **`fix_method="spectral"`**, **`ddof=1`**, **`corr()` Pearson**, **`jac=None`** — conventions héritées, sans effet connu mais non examinées. | 🟡 |
| **C-14** | **Confiances non redérivables** depuis le brut après la bascule `CONFIANCE_MAX`. | 🟡 |

## Réfutations retenues — ce que l'audit a eu tort de signaler

Vérifiées à la main, dans le code. Elles sont listées parce qu'un audit qui ne
publie que ses trouvailles n'est pas un audit.

| Paramètre | Justification réellement présente |
|---|---|
| **τ = 0,05** | `noyau/config.py:203-228` — justification longue, citant Walters 2014 formule 41, l'inertie mesurée (posterior identique de τ=0,01 à 1,0) et l'effet résiduel dans `bl_cov()`. **Bien meilleure que ce que l'audit avait vu.** Reste en B-1 parce qu'elle justifie de *garder* 0,05, pas de le *choisir*. |
| **Formule d'Idzorek** | Choix de la forme fermée documenté à plusieurs endroits ; l'origine « défaut de librairie » était une erreur de classification. |
| **Température des auditeurs** | `agents/config.py:291-293` — « eux doivent être stables et reproductibles, aucune dispersion à mesurer ». |
| **Tolérance `1e-4` sur la somme des poids** | Justifiée trois fois dans les tests (`test_integrite_donnees.py:21-23`, `test_api.py:327-329`). |
| **Tolérance `1e-6` du plafond USDT** | `risk_guard.py:39-41` — « une contrainte à 0,30 ne doit pas se déclencher sur 0,3000001 ». |

Et **une classification corrigée** : `market_neutral` n'est pas un défaut
hérité — l'argument **n'existe pas** sur `max_sharpe` ni `min_volatility` dans
PyPortfolioOpt 1.6.0. La contrainte « pleinement investi » est **structurelle
au chemin retenu**, et aucun texte du dépôt ne la nomme. Le problème change de
nature : ce n'est plus un défaut accepté, c'est une hypothèse de modélisation
non écrite.

---

# PARTIE 6 — Réponses aux questions posées

### Les 10 problèmes non résolus, classés par risque scientifique

1. **C-4 + C-4bis — le couple `LLM_CONFIDENCE_SCALE = 5` et `ddof = 1`.**
   Ils se multiplient : `confiance = 1/(1 + 5·σ)` où σ est lui-même
   l'écart-type d'échantillon de **trois** tirages. Passer `ddof` de 1 à 0
   diviserait σ par 1,22 et remonterait toutes les confiances ; changer le 5
   ferait la même chose. **Ensemble, ces deux constantes non sourcées fixent
   entièrement la position du bras C sur l'axe prior ↔ vue** — et le balayage
   montre que cet axe va de 11 % à 96 % de prior écrasé. **C'est le risque
   n°1 du projet.**
2. **C-3 — provenance rompue.** Sans les entrées des agents, aucune
   affirmation de raisonnement n'est vérifiable. C'est le point exact de la
   revue externe.
3. **C-1 — `nan_to_num`.** Le projet interdit les données inventées et une
   librairie en fabrique dans sa boucle centrale.
4. **C-5 — le 45 %**, doublé de la contradiction backtest / produit
   (27/31 violations).
5. **B-4 — `USDT_MAX_WEIGHT`**, contrainte *active* qui détermine le portefeuille et n'a aucune sensibilité.
6. **B-3 — pas de rebalancement**, jamais varié.
7. **C-7 — `shrinkage_target`**, qui change la covariance.
8. **B-5 — `SEUIL_VUE_NULLE_PTS`**, qui décide de 13 % des couples.
9. **C-9 — τ hérité dans deux analyses publiées.**
10. **C-4ter + repli non enregistré** : une valeur de repli fabriquée
    (`50.0`) entre dans le raisonnement de l'agent ; et la bascule
    max-Sharpe → variance minimale n'est pas stockée — **mesurée par rejeu
    à 3 périodes sur 31**, soit 10 % de l'échantillon qui n'optimise pas le
    même objectif.

### Détails d'implémentation sans danger scientifique

`verbose`, `market_neutral`, `returns_data`, `block_size`, `risk_free_rate`
de `BlackLittermanModel` (inerte), `risk_aversion=1` de `BlackLittermanModel`
**tant que `bl_weights()` n'est pas appelé**. Ils restent listés : leur
innocuité est **conditionnelle au chemin de code actuel**.

### Ce qui pourrait invalider ou affaiblir les conclusions A/B/C/D

- **C-4 et C-4bis** : si le coefficient 5 et le `ddof` sont arbitraires, le
  régime de confiance observé l'est aussi — donc la position de tous les bras
  sur l'axe prior ↔ vue. **Le classement A/B/C/D pourrait s'en trouver
  réordonné.** Nuance qui limite la casse : les bras B, B′, C et D subiraient
  le MÊME déplacement, puisqu'ils partagent la formule. Le bras A, dont la
  confiance est balayée séparément, non.
- **Repli `min_volatility`** : **3 périodes sur 31 du bras C** (2025-11-21,
  2026-03-21, 2026-06-19) optimisent la variance minimale et non le Sharpe
  maximal. Elles ne mesurent donc pas le même objectif que les 28 autres.
  C'est **10 % de l'échantillon**, à écrire dans le rapport — mais le défaut
  est borné : l'information se reconstruit par rejeu, elle n'est pas perdue.
- **C-1** : une covariance biaisée par des zéros fabriqués déplace tous les
  bras — mais **dans le même sens**, ce qui protège partiellement les *duels*.
- **C-2** : **écarté par la mesure** — 0 période sur 31 en `optimal_inaccurate`.
  L'écart entre bras ne contient pas de bruit de solveur sur cette campagne.
- **B-4** et **C-7** : déplacent les poids, donc les rendements. Effet sur le
  *classement* inconnu, faute de sensibilité.

**Ce qui ne les invalide PAS** : la conclusion centrale est
*« aucun des 36 duels n'est décidable »*. Elle est **robuste à ces défauts**,
parce qu'elle vient du rapport entre effet et bruit d'échantillonnage, pas de
la valeur absolue des rendements. Un paramètre déplacé change les rendements ;
il ne rend pas 31 périodes suffisantes.

### À corriger AVANT la démonstration du prototype

- ~~**C-5** : documenter le 45 % et la contradiction backtest / produit.~~
  ✅ **FAIT le 2026-08-13** — et la mesure a coûté plus qu'une page, parce
  qu'elle a demandé de chiffrer la contradiction au lieu de la décrire :
  `backend/garde_fou_sensitivity.py`, note
  [bornes-du-garde-fou](bornes-du-garde-fou.md), 18 tests,
  8 mutations sur 8. **Un défaut de produit a été trouvé en la faisant** :
  `enforce` pouvait laisser une contrainte violée sans qu'aucune phrase le
  dise, dès lors que la désensibilisation ne la vise pas — le cas exact de
  `cvar_95_horizon_max` (C-12).
- **C-3 (partiel)** : dire à l'écran que les raisonnements sont des
  assertions non sourcées. Une phrase.
- **C-4ter** : la valeur de repli `50.0` viole le principe n°1 dans le chemin
  d'entrée des agents. Coût : un test qui la refuse, et un `None` à la place.
  **Mais toute correction change les entrées d'agents, donc le bras C** — à
  ne PAS toucher avant la fin de l'évaluation scientifique. À documenter.

### Peut attendre après la démonstration

C-6 à C-14, B-1 à B-6, et la provenance complète (C-3 intégral), qui est un
chantier de conception.

---

# Ce que cet audit ne dit PAS

**Le système n'est pas scientifiquement validé parce que le code et les tests
passent.** 806 tests confirment `code → sortie` ; **aucun ne valide une
hypothèse de modélisation**. Cet audit montre précisément l'inverse : un
pipeline dont chaque étape numérique se rejoue à l'identique, et dont
plusieurs hypothèses d'entrée ne sont justifiées nulle part.

Les deux affirmations tiennent ensemble, et il faut écrire les deux :

> *Le portefeuille est intégralement reproductible depuis des entrées
> structurées, sans aucune prose de modèle. Et plusieurs des constantes qui
> le déterminent n'ont pas de justification écrite.*
