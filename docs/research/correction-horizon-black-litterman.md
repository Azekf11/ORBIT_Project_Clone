---
name: correction-horizon-black-litterman
description: "Le défaut méthodologique n°1 du projet et sa correction — tout le modèle BL est désormais calé sur l'horizon des vues, pas annualisé"
metadata: 
  node_type: memory
  type: project
  originSessionId: dbc6e95f-e341-46ad-9963-4cfe3454f54c
  modified: 2026-07-31T17:31:41.943Z
---

**Le défaut (corrigé le 2026-08-01)** : les vues étaient demandées aux agents
sur 30 jours, mais confrontées à un prior d'équilibre ANNUALISÉ, parce que
`CovarianceShrinkage` de PyPortfolioOpt annualise par défaut
(`frequency=252`). Une vue de +5 % se retrouvait comparée à un prior de
+40 % : lue comme massivement baissière alors qu'elle est haussière sur son
horizon. Le posterior s'effondrait vers une valeur quasi constante et
l'allocation se rabattait mécaniquement sur BTC.

**La correction retenue** : caler TOUT le modèle sur l'horizon des vues, via
`CovarianceShrinkage(prices, frequency=horizon_days)`. Dé-annualiser une
covariance est exact sous hypothèse de rendements indépendants
(Σ_30j = Σ_journalière × 30).

L'autre option — annualiser les vues — a été **rejetée** : composer une vue
courte explose (+26 % sur 30 j donne +1646 % par an), ce qui n'a aucun sens
économique et rend le modèle instable.

Point qui rend la correction sans effet de bord : **δ (aversion au risque)
est invariant par changement d'horizon**, puisque δ = E[R]/σ² et que
numérateur comme dénominateur se rééchelonnent du même facteur. La valeur 2,5
reste donc valable.

Effet mesuré sur des données réelles : prior BTC +52,2 % → **+4,29 %**
(comparable à la vue de +3,80 %), posterior +5,14 % → +3,50 %, et
l'allocation devient réellement sensible aux vues : BTC 85 % → 34 %,
XRP 0 % → 44 %, USDT 15 % → 21 %.

Markowitz et Risk Parity reçoivent le même `horizon_days`, sinon la
comparaison opposerait deux ÉCHELLES au lieu de deux MÉTHODES.

Conséquence : les poids de la campagne v1 sont issus d'un modèle erroné →
recollecte v2 (voir [[backtest-31-31-resultat-final]]).
