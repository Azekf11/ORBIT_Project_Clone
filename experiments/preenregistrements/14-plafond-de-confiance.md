# Préenregistrement — Faut-il plafonner la confiance avant Idzorek ?

**Posé le 2026-08-06, avant d'avoir activé le plafond et avant d'avoir mesuré
son effet sur une seule allocation.**

`CONFIANCE_MAX` vaut `1.0` — donc inactif — au moment où ces lignes sont
écrites. Les prédictions ci-dessous sont formulées à l'aveugle.

---

## Le défaut constaté

Idzorek pose `α = (1 − confiance) / confiance`, puis `Ω = τ · α · PΣPᵀ`
(Walters 2014, formule 41). À **confiance = 1, α = 0, donc Ω = 0** : la vue
devient une certitude mathématique et le prior de marché est intégralement
écrasé.

Mesuré sur le vrai chemin de code, vue BTC à +2,00 % contre un prior
d'équilibre à +3,74 % :

| confiance | α | Ω | posterior BTC |
|---|---|---|---|
| 0,90 | 0,111 | 1,3 e−4 | +2,184 % |
| 0,98 | 0,020 | 2,4 e−5 | +2,037 % |
| 0,999 | 0,001 | 1,2 e−6 | +2,002 % |
| **1,000** | **0** | **0** | **+2,000 %** — le prior a disparu |

Et le cas se produit sur des données réelles, parce que
`confiance = 1/(1 + 5·dispersion)` vaut exactement 1,000 quand les N réponses
du modèle sont identiques :

- **campagne publiée** : 2 couples sur 155, tous deux sur `USDT-USD` ;
- **campagne du bras C** : constaté sur `BTC-USD` (2025-12-21) et `XRP-USD`
  (2026-01-20).

La différence entre les deux compte. Sur un stablecoin, une dispersion nulle
est une observation honnête : le prix ne bouge pas, la vue est ~0, et écraser
le prior n'a presque aucune conséquence. Sur BTC, c'est autre chose — **trois
réponses identiques d'un modèle de 8 milliards de paramètres ne sont pas une
certitude, c'est un mode de collapse**, et le prix d'équilibre du marché est
jeté sur cette base.

## La question

> **Plafonner la confiance à 0,95 change-t-il matériellement les allocations,
> ou est-ce une correction de principe sans effet mesurable ?**

## Pourquoi le plafond n'est PAS encore actif

Deux raisons, et aucune n'est de la prudence de façade :

1. **La campagne du bras C est à 24/31.** L'activer maintenant ferait
   collecter les périodes 25 à 31 sous une règle différente des 24
   précédentes. Un bras dont la moitié obéit à une règle et l'autre moitié à
   une autre ne compare plus rien.
2. **`--verifier` rejouerait faux.** Le contrôle de niveau 2 recalcule chaque
   allocation depuis les entrées stockées et exige une coïncidence à 1e−3.
   Un plafond appliqué après coup déplacerait les poids d'environ 0,3 pt sur
   les périodes concernées — au-delà de la tolérance — et signalerait comme
   corrompues des périodes parfaitement saines.

La bascule se fait donc **après** la campagne, en changeant un seul nombre
dans `backend/noyau/config.py`.

## Prédictions posées d'avance

- **(a)** Le plafond à 0,95 déplacera l'allocation de **moins de 1 point** en
  écart absolu maximum sur la médiane des 31 périodes publiées.
- **(b)** Il déplacera l'allocation de **plus de 2 points** sur au moins une
  période — celles où une confiance ≥ 0,99 porte sur un actif risqué.
- **(c)** L'effet sur le rendement cumulé net sera **inférieur à 1 point**,
  donc **très en dessous** du seuil de détection du plan (1,95 % par période
  pour le duel IA vs BTC, mesuré expérience 13). Autrement dit : la
  correction sera **juste sans être démontrable**, et devra être présentée
  comme telle.
- **(d)** Sur `USDT-USD`, l'effet sera **négligeable** (< 0,1 point), parce
  que la vue y est proche de zéro et que le plafond de poids à 30 % mord
  avant Idzorek.

## Ce qui RÉFUTERAIT chaque prédiction

Écrit avant la mesure, pour qu'aucune ne puisse être réinterprétée après coup :

- **(a) serait réfutée** si l'écart de poids médian sur les 31 périodes
  dépassait 1 point. Cela voudrait dire que le plafond n'est pas une
  correction de détail mais un changement de régime du modèle.
- **(b) serait réfutée** si aucune période ne bougeait de plus de 2 points.
  La divergence d'Idzorek serait alors théorique sur ce corpus, et il faudrait
  le dire au lieu de présenter la correction comme un sauvetage.
- **(c) serait réfutée** si le rendement cumulé net bougeait de plus de
  1 point. Il faudrait alors reconnaître que les chiffres publiés dépendent
  d'un artefact numérique, et argumenter une recollecte — ce qui n'est pas
  prévu.
- **(d) serait réfutée** si USDT bougeait de plus de 0,1 point, ce qui
  signifierait que le plafond de poids à 30 % ne mord pas là où on le croit.

## Ce que chaque résultat voudra dire

| Résultat | Lecture |
|---|---|
| (a) et (c) tiennent | Correction de principe : on la garde parce qu'elle est juste, pas parce qu'elle rapporte. C'est l'issue attendue. |
| (b) est réfutée | La divergence ne mord jamais en pratique — à dire, et à ne pas transformer en victoire. |
| (c) est réfutée | Effet supérieur au seuil de détection : il faudrait alors rejouer la campagne publiée, ce qui n'est PAS prévu et devra être argumenté. |

## Ce que cette expérience ne pourra pas dire

Elle **ne pourra pas** dire que 0,95 est la bonne valeur. Le plafond est un **choix**,
pas une grandeur estimée : il traduit l'idée que N réponses identiques d'un
petit modèle ne prouvent pas une dispersion nulle. Une justification
statistique du niveau exact demanderait de modéliser l'erreur
d'échantillonnage de l'écart-type sur N = 3 ou N = 10 tirages, ce qui n'est
pas fait ici et ne doit pas être sous-entendu.

## Protocole

1. Attendre que le bras C soit complet (31/31) et commité.
2. Passer `CONFIANCE_MAX` de `1.0` à `0.95`.
3. Rejouer les 31 périodes publiées hors ligne depuis les confiances
   stockées, et mesurer l'écart de poids période par période.
4. Consigner le verdict ici, y compris si les prédictions sont réfutées.

**La stratégie publiée reste gelée.** Ce plafond ne réécrit ni
`backtest_progress.json` ni `backtest_results.json` : il vaut pour les
allocations FUTURES et pour l'analyse de sensibilité, jamais rétroactivement.

---

# VERDICT — 2026-08-06

Mesuré dès que la campagne du bras C a atteint 31/31 et a été versionnée.
Méthode : rejeu hors ligne de chaque période depuis ses entrées stockées
(capitalisations, covariance, aversion, vues), une fois avec les confiances
telles quelles, une fois avec ces mêmes confiances écrêtées à 0,95. Aucun
appel de modèle, aucun réseau.

## Les quatre prédictions tiennent — 4 sur 4

| | Prédiction | Mesuré | Verdict |
|---|---|---|---|
| **(a)** | écart de poids médian < 1 pt | **0,000 pt** | ✅ tenue |
| **(b)** | > 2 pt sur au moins une période | **2,635 pt** (2024-03-01) | ✅ tenue |
| **(c)** | effet sur le net < 1 pt | **+0,38 pt** (38,13 % → 38,52 %) | ✅ tenue |
| **(d)** | USDT < 0,1 pt | **0,072 pt** au maximum | ✅ tenue |

C'est l'issue que la table de lecture désignait comme attendue : **(a) et (c)
tiennent, donc correction de principe — on la garde parce qu'elle est juste,
pas parce qu'elle rapporte.** Les +0,38 pt sur 31 périodes valent environ
0,01 % par période, très au-dessous du seuil de détection du plan (1,9 à
3,3 % selon le duel, expérience 13). **Écrire « le plafond améliore le
rendement » serait indéfendable.**

## Combien de confiances le plafond mord-il, et où

**22 couples sur 155 dépassent 0,95**, répartis sur **16 périodes sur 31** :

| Actif | Couples au-dessus de 0,95 |
|---|---|
| USDT-USD | 12 |
| ETH-USD | 4 |
| BTC-USD | 3 |
| XRP-USD | 2 |
| SOL-USD | 1 |

La moitié est sur le stablecoin, où une dispersion nulle est une observation
honnête et sans conséquence. **L'autre moitié — 10 couples sur des actifs
risqués — est exactement le cas que ce préenregistrement visait.**

## ⚠️ Un obstacle annoncé par cette fiche n'existait PAS

Le point 2 de « Pourquoi le plafond n'est PAS encore actif » affirmait :

> *« `--verifier` rejouerait faux. […] Un plafond appliqué après coup
> déplacerait les poids d'environ 0,3 pt sur les périodes concernées — au-delà
> de la tolérance — et signalerait comme corrompues des périodes parfaitement
> saines. »*

**C'est faux, et la mesure le montre** : plafond actif, `--verifier` rejoue
les 31 périodes avec un **écart de poids maximal de 0,00e+00**.

La raison est structurelle, et elle méritait d'être comprise plutôt que
supposée : `verifier()` rejoue les confiances **STOCKÉES** à travers
`allocation_pour`, qui ne consulte jamais `CONFIANCE_MAX`. Le plafond agit là
où la confiance est **calculée** depuis la dispersion — `noyau/vues.py` et
`market_agents.py` — donc au moment de la collecte, pas au rejeu.

Cette fiche est **corrigée par ajout, jamais par réécriture** : le
raisonnement fautif reste lisible au-dessus. Le report du plafond restait
justifié par le point 1 (une campagne à moitié collectée sous deux règles
différentes ne compare plus rien), qui était exact.

## Décision appliquée

`CONFIANCE_MAX` passe de `1.0` à **`0.95`** dans `backend/noyau/config.py`.

Ce que ça change et ce que ça ne change pas :

- ✅ les allocations **futures** (chaîne live, toute collecte à venir) ;
- ✅ l'analyse de sensibilité ;
- ❌ **rien de rétroactif.** `backtest_progress.json`,
  `backtest_results.json` et `agents_campaign_progress.json` sont inchangés,
  et les chiffres publiés du rapport ne bougent pas d'un centième.

Corollaire à écrire : la campagne du bras C a été collectée **sous
`CONFIANCE_MAX = 1.0`**. Ses trois cas de confiance exactement égale à 1,000
(BTC 2025-12-21, XRP 2026-01-20, USDT 2026-04-20) sont donc réels dans les
données publiées, et l'avertissement de l'optimiseur les a bien signalés à
l'écran pendant la collecte.

## Ce que cette expérience ne dit toujours pas

Que 0,95 soit la bonne valeur. C'est un **choix**, pas une grandeur estimée —
et le mesurer ne l'a pas transformé en mesure. La justification statistique du
niveau exact demanderait de modéliser l'erreur d'échantillonnage de
l'écart-type sur N = 3 ou N = 10 tirages, ce qui n'est pas fait ici.
