---
name: sensibilite-frais
description: "Le classement selon le barème de frais — l'IA n'est première que sous 0,008 % tout compris, soit pratiquement gratuit. Son avantage brut sur BTC ne vaut que 0,20 pt et ne survit à aucun coût réel"
metadata: 
  node_type: memory
  type: project
  modified: 2026-08-03T00:00:00.000Z
---

**Testé le 2026-08-03.** Script : `backend/fee_sensitivity.py`, sortie
`fee_sensitivity.json`. Arithmétique pure sur `backtest_results.json` :
aucun appel de modèle, aucun accès réseau, aucune recollecte.

## Pourquoi la question se pose

Le résultat publié tient dans une tension : l'IA a le meilleur rendement
**brut** des neuf (+36,06 %) et finit **troisième en net** (+32,37 %), parce
qu'elle échange 58,8 % du portefeuille à chaque rebalancement. Tout l'écart
tient dans un barème de 0,15 %. Or un barème est une hypothèse : de 0,02 %
en institutionnel à 0,60 % chez un particulier sur Coinbase.

Les poids et les rendements réalisés ne dépendent pas du barème — aucune
stratégie du projet n'optimise en tenant compte des frais, `ia_partial`
comprise (sa règle ne regarde que les poids). Rejouer un barème est donc de
l'arithmétique sur des données figées.

**Garde-fou** : au barème publié, le script reproduit `backtest_results.json`
à 1e-9 près sur les 9 stratégies, sinon il refuse de tourner. Il réutilise
`compute_turnover` et `compute_performance_metrics` de `backend/black_litterman.py`
au lieu de les réimplémenter — la dérive des poids entre deux dates est
précisément la subtilité qu'une réécriture raterait.

Note de modèle : le coût vaut `turnover × (frais + glissement)`. Seule la
**somme** entre dans le calcul. « 0,10 % + 0,05 % » et « 0,15 % tout
compris » sont rigoureusement indiscernables — il n'y a pas deux leviers.

## Le résultat : l'IA n'est première que si échanger est gratuit

| Coût tout compris | IA | BTC hold | Risk Parity | IA partielle | Équipondéré | Rang IA |
|---|---|---|---|---|---|---|
| 0,00 % | **+36,06 %** | +35,86 % | +35,14 % | +31,91 % | +30,31 % | **1** |
| 0,05 % | +34,82 % | +35,79 % | +34,86 % | +31,36 % | +30,06 % | 3 |
| 0,10 % | +33,59 % | +35,72 % | +34,58 % | +30,81 % | +29,81 % | 3 |
| **0,15 %** (publié) | **+32,37 %** | +35,65 % | +34,30 % | +30,26 % | +29,56 % | **3** |
| 0,26 % | +29,73 % | +35,50 % | +33,69 % | +29,07 % | +29,02 % | 3 |
| 0,50 % | +24,14 % | +35,16 % | +32,36 % | +26,50 % | +27,85 % | 5 |
| 1,00 % | +13,22 % | +34,45 % | +29,63 % | +21,30 % | +25,43 % | 5 |

Seuils de bascule, au point de base près :

| Bascule | Seuil |
|---|---|
| IA passe **devant BTC achat-conservation** (rang 1) | **0,008 %** |
| IA passe devant Risk Parity (rang 2) | 0,048 % |
| IA repasse sous l'équipondéré (rang 4) | 0,298 % |
| IA repasse sous son propre rebalancement partiel | 0,311 % |

**La lecture qui compte.** La fenêtre où l'IA est première mesure 0,8 point
de base. C'est en dessous du coût d'exécution de n'importe quel acteur, y
compris institutionnel — autrement dit, l'IA n'est première **que si
échanger ne coûte rien**. Il ne s'agit pas d'un seuil qu'un praticien pourrait
espérer atteindre par une meilleure exécution : c'est zéro, en pratique.

**Le corollaire, plus important encore.** Si 0,8 bp de frais suffit à
renverser le classement, c'est que l'avantage brut de l'IA sur BTC
achat-conservation ne vaut que **0,20 point sur 31 périodes**. Le « meilleur
rendement brut des neuf » est exact mais la marge est dérisoire, et elle ne
survit à aucune friction. À écrire ainsi dans le rapport plutôt que de
laisser « meilleur rendement brut » suggérer une supériorité robuste.

En sens inverse, le classement est **stable sur toute la plage réaliste** :
de 0,05 % à 0,29 %, ce qui couvre Binance taker (0,10 %), le barème du projet
(0,15 %) et Kraken taker (0,26 %), l'IA reste troisième derrière BTC et Risk
Parity. La conclusion publiée ne dépend donc pas d'un choix de barème
chanceux — elle est robuste là où ça compte. Elle ne bascule qu'aux deux
extrêmes : gratuité totale d'un côté, tarifs particuliers de l'autre.

## Ce que ça change pour la piste turnover fermée

La réduction de turnover avait été testée et réfutée : à 0,15 %, λ=0,5 coûte
5,4 pts de brut pour 1,5 pt de frais économisés. Ce verdict est **conditionné
au barème**. Au-delà de **0,311 %**, le rebalancement partiel passe devant la
stratégie IA complète — l'économie de frais finit par dépasser la perte de
rendement brut.

La piste reste donc fermée *pour ce projet*, dont le barème de référence est
0,15 %. Mais la formulation juste est « inutile à 0,15 % », pas « inutile ».
Un investisseur particulier payant 0,50 % aurait intérêt à la variante
partielle, et c'est une phrase défendable.

[[backtest-31-31-resultat-final]] [[calibration-confiance]]
