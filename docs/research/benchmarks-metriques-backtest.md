---
name: benchmarks-metriques-backtest
description: "Le backtest compare 4 stratégies (IA/équipondéré/Markowitz/Risk Parity ERC) avec Sharpe, MaxDD, vol — livrables exigés par le sujet de stage"
metadata: 
  node_type: memory
  type: project
  originSessionId: dbc6e95f-e341-46ad-9963-4cfe3454f54c
  modified: 2026-07-31T04:32:16.617Z
---

Depuis le 2026-07-31, `evaluate_backtest_loop` compare 4 stratégies exigées par
le sujet de stage (section 5 Scope) : IA (Black-Litterman+LLM,
poids stockés), équipondéré, Markowitz mean-variance (max Sharpe, repli
min_volatility documenté si tous rendements ≤ 0) et Risk Parity ERC (SLSQP
maison, PyPortfolioOpt n'a que le HRP). Poids benchmarks recalculés à
l'évaluation sur la même fenêtre de lookback (180 j) que l'IA — aucun appel
Groq, pas de fuite du futur. Plafond USDT 30 % appliqué aux 4 stratégies
(structurant pour l'ERC : USDT sature, égalisation sur les 4 cryptos).
Métriques : cumulé, Sharpe et vol annualisés par la durée moyenne réelle des
périodes, MaxDD avec richesse initiale 1.0 dans le chemin. La fonction
retourne {stratégie: métriques} pour le futur dashboard.

Divergence à trancher : le sujet de stage demande un **web
dashboard**, l'utilisateur veut une **app iOS** — à clarifier avant de coder
la suite. [[backtest-16-31-plafond-kraken]]
