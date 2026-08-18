---
name: calibration-confiance
description: "La confiance mesurée par dispersion ne prédit PAS l'erreur — elle mesure la timidité de la vue, pas sa fiabilité. Testé sur v2, 155 observations, résultat négatif et propre"
metadata: 
  node_type: memory
  type: project
  modified: 2026-08-03T00:00:00.000Z
---

**Testé le 2026-08-03 sur la campagne v2, et le résultat est négatif.**
Script : `backend/confidence_calibration.py` (arithmétique pure, aucun appel de
modèle, aucun accès réseau). Sortie : `confidence_calibration.json`.

## La question

Le principe non négociable n°3 dit que la confiance se mesure au lieu de se
demander : elle vient de la dispersion de N réponses à la même question, et
c'est elle qui pondère les vues dans Black-Litterman. Ce pilier n'avait
jamais été vérifié. Rien ne garantit qu'une dispersion faible corresponde à
une prédiction juste — **un modèle peut être stablement faux**.

Matériau : 31 périodes × 5 actifs = 155 couples (confiance annoncée, erreur
réalisée). v2 est la première campagne à stocker les confiances, d'où
l'impossibilité de faire ce test avant.

## Le piège à éviter : USDT

| Échantillon | Spearman ρ | p |
|---|---|---|
| Tous actifs (n=155) | **−0,565** | < 0,001 |
| Hors USDT (n=124) | **−0,159** | 0,078 |

Sur l'échantillon complet la corrélation paraît forte et très significative.
Elle est presque entièrement fabriquée par USDT : un stablecoin dont la vue
vaut ~0, le rendement réalisé ~0 et la confiance 0,979 en moyenne (MAE
0,30 pt contre 19 à 26 pts pour les actifs risqués). **Ne jamais citer le
chiffre groupé.** Hors USDT il ne reste qu'un −0,159 non significatif à 5 %.

## Le test décisif : la confiance mesure la timidité, pas la fiabilité

Il existe un chemin purement mécanique par lequel une confiance élevée
s'accompagne d'une erreur faible, sans la moindre compétence prédictive. La
formule `1/(1+5·dispersion)` récompense les réponses resserrées ; or un
modèle qui prédit « à peu près rien » produit à la fois des réponses
resserrées **et** une erreur faible dès que le marché ne bouge pas beaucoup.
Prudence et justesse deviennent indiscernables.

Les chiffres confirment ce chemin, hors USDT :

| Relation | ρ | p |
|---|---|---|
| confiance ↔ \|vue\| | **−0,506** | < 0,001 |
| \|vue\| ↔ erreur | **+0,238** | 0,008 |
| confiance ↔ erreur, brut | −0,159 | 0,078 |
| **confiance ↔ erreur, en neutralisant \|vue\|** | **−0,046** | **0,611** |

La confiance est fortement liée à l'ampleur de la vue annoncée : le modèle
est « sûr » quand il prédit un petit mouvement. Les vues audacieuses sont
plus fausses. Et **une fois l'ampleur de la vue neutralisée, il ne reste
rien** : ρ partiel −0,046, p = 0,61. La confiance n'apporte aucune
information sur l'erreur au-delà de ce que l'audace de la prédiction dit
déjà.

## Test de permutation : pas d'information de timing non plus

Une corrélation groupée peut n'être qu'un effet de composition — les actifs
calmes sont à la fois plus sûrs et plus prévisibles, sans qu'aucune confiance
ne prédise jamais rien dans le temps. D'où une permutation **à l'intérieur de
chaque actif** : on rebat les confiances d'un même actif entre ses 31
périodes, ce qui conserve sa distribution de confiance et son échelle
d'erreur, et ne détruit que le lien confiance↔période.

```
ρ observé      −0,159
ρ sous H0      −0,054 ± 0,080     ← l'effet de composition est réel
p-value         0,094             (10 000 permutations, unilatéral)
```

Le ρ observé n'est qu'à 1,3 écart-type du hasard. La confiance ne sait pas
dire « aujourd'hui je suis plus fiable que d'habitude ».

## Le détail qui fait le plus mal

L'avantage de l'IA sur l'extrapolation naïve, par tranche de confiance
croissante (hors USDT) :

| Tranche | Confiance | MAE IA | MAE naïve | Avantage | Direction |
|---|---|---|---|---|---|
| 1 | 0,22–0,60 | 24,34 pts | 33,52 pts | **+9,18 pts** | 48,8 % |
| 2 | 0,61–0,69 | 22,04 pts | 23,33 pts | +1,29 pts | 51,2 % |
| 3 | 0,70–0,92 | 21,16 pts | 23,05 pts | +1,88 pts | **42,9 %** |

L'erreur absolue décroît bien avec la confiance (24,3 → 21,2), ce qui isolé
ressemblerait à une calibration — mais c'est l'effet de timidité décrit plus
haut. Les deux lectures qui comptent vont dans l'autre sens :

1. **L'IA sert surtout là où elle se dit la moins sûre.** Son avantage sur la
   naïve vaut +9,2 pts dans la tranche la moins confiante contre +1,9 dans la
   plus confiante. C'est l'inverse de ce qu'une confiance utile produirait.
2. **La tranche la plus confiante est la pire directionnellement** (42,9 %,
   sous le pile ou face). La confiance ne protège pas du contresens.

## Par actif (31 points chacun)

| Actif | Confiance moy. | σ | MAE | ρ | p |
|---|---|---|---|---|---|
| BTC | 0,686 | 0,058 | 19,08 pts | −0,340 | 0,061 |
| ETH | 0,618 | 0,091 | 22,97 pts | +0,029 | 0,875 |
| SOL | 0,577 | 0,096 | 25,59 pts | −0,180 | 0,332 |
| XRP | 0,699 | 0,144 | 22,37 pts | −0,048 | 0,799 |
| USDT | 0,979 | 0,017 | 0,30 pt | −0,754 | < 0,001 |

Seul USDT est significatif, trivialement. BTC est à la limite (p = 0,061)
et reste la piste la moins morte, mais 31 points donnent trop peu de
puissance pour conclure — un ρ non significatif ici ne prouve pas l'absence
d'effet, il ne conclut pas.

## Ce que ça change, et ce que ça ne change pas

**Ça n'invalide pas le projet.** La stratégie IA garde le meilleur rendement
brut des neuf en v2. Mais la source de cet avantage n'est pas celle qu'on
croyait : ni la justesse directionnelle (47,1 %, du hasard), ni la
pondération par une confiance informative (démontrée non informative ici).
Ce qui reste : Black-Litterman sait tirer quelque chose de vues imparfaites
en les mélangeant à un prior de marché, y compris quand leur pondération est
essentiellement du bruit.

**Ça ne condamne pas la méthode de mesure.** Mesurer la dispersion reste
préférable à demander au modèle son propre taux de confiance — un LLM répond
toujours « 85 % ». Ce qui est réfuté, c'est que le nombre obtenu soit
*informatif sur ce corpus*, pas que la démarche soit mauvaise.

**Pistes si on veut sauver la confiance** — aucune n'est engagée :
- 3 échantillons par actif seulement en mode agents (10 dans le pipeline
  principal). La dispersion est estimée sur très peu de points.
- La température n'est plus pilotable sur Gemini 3.x, donc la dispersion
  n'est plus un réglage mais un sous-produit de l'échantillonnage interne.
- Une confiance recalibrée *a posteriori* (isotonique sur les périodes
  passées) serait un vrai objet d'étude — mais avec 31 périodes, le risque
  de surapprentissage est celui qui a déjà tué la piste bande morte.

[[backtest-31-31-resultat-final]] [[systeme-multi-agents]]
