# Le classement des bras survit-il aux hyperparamètres ?

Expérience **16**, préenregistrée dans
[`16-sensibilite-hyperparametres.md`](../../experiments/preenregistrements/16-sensibilite-hyperparametres.md),
exécutée le 2026-08-13. Elle répond à la **priorité n°3** de la revue externe :
*« τ, confiance, aversion, bornes, shrinkage : le classement des bras
tient-il ? »*

Rejouée par `python3 -m backend.hyperparam_sensitivity` — hors ligne, zéro
appel de modèle.

---

## Le verdict en une phrase

**Le classement tient — mais le paramètre qui décide le plus n'est aucun de
ceux qu'on surveillait.**

| | Résultat |
|---|---|
| C devant B′ | **85,2 %** des 27 points |
| C devant D | **100 %** des points |
| Paramètre le plus influent | **`USDT_MAX_WEIGHT`** — amplitude **26,74 pts** |
| Paramètre le moins influent | `ddof` — amplitude **0,14 pt** |

## Les deux contrôles, avant tout tableau

Le module refuse de produire une seule ligne tant que ces deux contrôles ne
passent pas — sans eux, le balayage parlerait d'un autre modèle que celui des
chiffres publiés :

| Contrôle | Mesure |
|---|---|
| le recalcul des confiances reproduit-il le stocké ? | **5,0e-05** sur 155 couples |
| le rejeu reproduit-il les poids, confiances **stockées** | **0,00e+00** — exact |
| le rejeu, confiances **recalculées** depuis les échantillons | **2,0e-05** — l'arrondi à 4 décimales, et rien d'autre |

## Le balayage

Univarié : un paramètre bouge, les quatre autres restent au défaut. Rendement
net cumulé du bras C sur les 31 périodes.

| Paramètre | Défaut | Plage | Amplitude sur C | Classement C > B′ |
|---|---|---|---|---|
| **`USDT_MAX_WEIGHT`** | 0,30 | 0,10 → 0,50 | **26,74 pts** [+23,57 % ; +50,31 %] | tombe à 0,40 et 0,50 |
| `LLM_CONFIDENCE_SCALE` | 5 | 1 → 20 | 12,71 pts [+26,38 % ; +39,09 %] | tombe à 20 |
| `δ` (aversion) | 2,5 | 1,0 → 6,0 | 9,11 pts [+32,55 % ; +41,67 %] | tombe à 6,0 |
| `τ` | 0,05 | 0,01 → 1,0 | 3,37 pts [+37,89 % ; +41,26 %] | tient partout |
| `ddof` de σ | 1 | 0 et 1 | **0,14 pt** | tient partout |

**Les quatre points où C passe derrière B′**, tous à des réglages extrêmes :

| Réglage | C | B′ | Écart |
|---|---|---|---|
| `LLM_CONFIDENCE_SCALE` = 20 | +26,38 % | +32,38 % | −6,01 pts |
| `δ` = 6,0 | +32,55 % | +33,41 % | −0,85 pt |
| `USDT_MAX_WEIGHT` = 0,40 | +31,12 % | +32,95 % | −1,83 pt |
| `USDT_MAX_WEIGHT` = 0,50 | +23,57 % | +32,69 % | −9,12 pts |

## Les prédictions, et leur sort

Posées à l'aveugle avant le premier balayage. **Trois confirmées, deux
réfutées** — les réfutations sont consignées telles quelles.

| | Prédiction | Sort |
|---|---|---|
| (a) | C > B′ sur ≥ 80 % des points | ✅ **confirmée** — 85,2 % |
| (b) | `LLM_CONFIDENCE_SCALE` est le plus influent | ❌ **RÉFUTÉE** — il est 2ᵉ, derrière le plafond USDT |
| (c) | `τ` est le moins influent | ❌ **RÉFUTÉE** — il est 4ᵉ sur 5 ; c'est `ddof` le moins influent |
| (d) | C > D sur ≥ 90 % des points | ✅ **confirmée** — 100 % |
| (e) | `ddof = 0` déplace C de moins de 2 pts | ✅ **confirmée** — 0,14 pt |

## Ce que ça apprend, et qui n'était pas su

### 1. Le plafond du refuge est le vrai paramètre critique du système

`USDT_MAX_WEIGHT = 0,30` déplace le résultat de **26,7 points** — deux fois
plus que l'échelle de confiance, huit fois plus que τ. L'audit des paramètres
l'avait déjà signalé sans le chiffrer :

> *« `USDT_MAX_WEIGHT` est SATURÉ sur 24 périodes sur 31 (77 %) : ce n'est pas
> une borne de sécurité, c'est elle qui fixe l'allocation du refuge. »*

Le balayage le confirme et va plus loin : **c'est l'hyperparamètre le plus
conséquent de tout le système**, et il n'est justifié nulle part. À écrire
dans le rapport comme la première limite du dispositif.

⚠️ Le sens de la pente compte : **plus le refuge est bridé, meilleur est le
bras C** (+50,31 % à 0,10 contre +23,57 % à 0,50). Ce n'est pas un argument
pour baisser le plafond — c'est un rappel que le chiffre publié dépend d'un
arbitrage de prudence, pas seulement du modèle.

### 2. L'échelle de confiance compte, mais pas comme le craignait l'audit

L'audit la désignait comme risque n°1. Elle est bien influente (12,71 pts)
mais **monotone et sans falaise** : de 1 à 8, le net de C reste entre +37,5 %
et +39,1 % — il ne se dégrade qu'au-delà. Le résultat publié n'est donc pas
posé sur un pic.

⚠️ Nuance à ne pas perdre : l'échelle ne déplace **que la moitié mesurée** de
la confiance. La chaîne pose `confiance = min(déclarée par l'agent mère,
mesurée chez le spécialiste)` — seul le plafond vient d'une dispersion. Là où
l'agent mère a déclaré une valeur plus basse, changer l'échelle ne fait
strictement rien.

### 3. τ est bien inerte, et `ddof` l'est encore plus

τ ne déplace C que de 3,37 points sur deux ordres de grandeur (0,01 → 1,0), ce
qui confirme l'audit mathématique : Idzorek l'annule dans la moyenne
posterior, il ne survit que dans `bl_cov`. Et le `ddof` — le défaut jamais
écrit de `statistics.stdev`, soupçonné de compter double avec l'échelle —
vaut **0,14 point**. Le soupçon est levé.

### 4. Le bras D ne remonte jamais

C devant D sur **100 %** des 27 points. L'écart de 21 points est très
au-dessus de ce qu'un réglage déplace : sur ces données, court-circuiter
l'agent mère coûte, quel que soit le réglage.

## ⚠️ La leçon de méthode — un balayage FAUX est plus convaincant qu'un vrai

Le premier balayage a rendu ceci :

| `LLM_CONFIDENCE_SCALE` | 1 | 2 | 3 | **5** | 8 | 12 | 20 |
|---|---|---|---|---|---|---|---|
| net de C | +8,2 % | +8,8 % | +9,1 % | **+38,1 %** | +6,1 % | +7,4 % | +8,7 % |

Un pic parfait, exactement sur la valeur du projet. C'est le genre de tableau
qu'on a envie de croire — il raconte que le réglage retenu est le bon.

**Il était entièrement faux, pour deux raisons qui se cachaient l'une
l'autre :**

1. **une erreur d'unité d'un facteur 100** — `echantillons_pct` est en points
   de pourcentage, la formule veut σ en décimal. La confiance de BTC tombait
   de 0,9719 à 0,2573 ;
2. **un court-circuit sur les valeurs par défaut** — le code renvoyait les
   confiances *stockées* quand (échelle, ddof) valait (5, 1) et les
   *recalculait* ailleurs. Le défaut était donc le seul point juste du
   balayage, ce qui **fabriquait le pic** et masquait l'erreur d'unité.

Deux corrections, et la seconde est la vraie : on recalcule **toujours** (plus
aucun cas particulier), et un contrôle vérifie que le recalcul reproduit le
stocké. Ce contrôle aurait attrapé l'erreur en une seconde.

> **La règle, et elle vaut au-delà de cette expérience** : quand un balayage
> produit un extremum pile sur la valeur par défaut, le premier suspect n'est
> pas la nature — c'est le code qui traite le défaut autrement que le reste.

## Ce que cette expérience ne dit PAS

Écrit d'avance dans le préenregistrement, et rien n'a changé :

1. **Elle ne dit pas que l'architecture multi-agents est meilleure.** Aucun
   des 36 duels n'est décidable, et un balayage ne crée pas de puissance
   statistique. Un classement stable dit que le résultat n'est pas un artefact
   de réglage — **pas** qu'il est réel.
2. **Un seul chemin de prix.** La stabilité constatée est celle de ces 31
   périodes.
3. **Ni le bras A ni le bras B publiés ne sont balayés** :
   `backtest_progress.json` ne porte aucune donnée de marché. Seul B′, rejoué
   depuis la covariance du bras C, est atteignable hors ligne.
4. **Rien sur la fenêtre d'estimation ni le shrinkage** : la covariance
   stockée est celle de Ledoit-Wolf à 180 jours ; la recalculer autrement
   exigerait le réseau.
5. **Le balayage est univarié.** Il répond à « le classement tient-il quand on
   déplace un réglage », pas à « existe-t-il un coin de l'espace des
   paramètres où il tombe ». Un plan factoriel complet ferait 2 940 points.

## Ce qui n'a pas bougé

Aucun fichier gelé, aucun paramètre du moteur, aucun chiffre publié. Le module
**lit** la campagne et n'écrit que son propre rapport.
