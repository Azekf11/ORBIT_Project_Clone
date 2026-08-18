---
name: sensibilite-market-cap
description: "Le dernier défaut méthodologique, chiffré : l'approximation de capitalisation déplace au plus 0,5 % du portefeuille dans le régime de confiance observé — mais 12 % si la confiance était basse"
metadata: 
  node_type: memory
  type: project
  modified: 2026-08-03T00:00:00.000Z
---

**Mesuré le 2026-08-03.** Script : `backend/market_cap_sensitivity.py`, sortie
`market_cap_sensitivity.json`. Entièrement hors ligne — les capitalisations,
volatilités, vues et confiances viennent de `agents_report.json`, les
corrélations des 31 rendements réalisés de `backtest_results.json`.

## Le défaut

Faute d'API gratuite donnant la circulating supply passée,
`fetch_market_caps_coingecko_historical` estime la capitalisation d'une date
passée par **supply d'aujourd'hui × prix réel de cette date**. Les deux
composants sont réels, mais l'hypothèse « la supply n'a pas bougé » est
fausse à des degrés très inégaux : quasi vraie pour Bitcoin (émission
déterministe et lente), discutable pour Solana (inflation publiée et
significative), indéfendable pour Tether dont l'offre est discrétionnaire.

## Le fait mathématique qui gouverne tout

Les poids de marché sont des **ratios** : `w_i = cap_i / Σ cap_j`. Multiplier
toutes les capitalisations par un même facteur laisse donc l'allocation
**exactement** inchangée — vérifié sur les vraies données, écart 0,00e+00 aux
facteurs ×0,5, ×2 et ×10.

**Une erreur de supply uniforme est donc sans effet. Seuls les écarts de
croissance entre actifs comptent.** C'est ce qui rend l'approximation
potentiellement bénigne, et c'est ce qu'il fallait mesurer plutôt que
supposer.

## Le résultat, dans le régime de confiance observé

Erreur balayée : supply passée jusqu'à 40 % plus faible qu'aujourd'hui —
bornes volontairement larges, l'objectif étant d'encadrer, pas de deviner.

| Actif | Part du prior | Écart max d'allocation | Élasticité locale |
|---|---|---|---|
| ETH | 12,7 % | **0,49 %** | 0,011 |
| BTC | 70,9 % | 0,39 % | 0,008 |
| XRP | 3,7 % | 0,11 % | 0,003 |
| USDT | 10,3 % | 0,07 % | 0,002 |
| SOL | 2,4 % | 0,02 % | 0,001 |

« Écart » = fraction du portefeuille qui serait arbitrée autrement (distance
L1 divisée par deux, pour ne pas compter chaque transfert à la vente *et* à
l'achat).

Même à 40 % d'erreur — bien au-delà de tout scénario plausible — l'allocation
bouge de **moins d'un demi-point**. À comparer aux 58,8 % de turnover par
rebalancement : l'approximation est noyée dans le bruit d'exécution.

Classement stable quand les volatilités reconstituées sont mises à l'échelle
de ±25/30 %, donc la conclusion ne tient pas à la reconstitution de la
covariance — la seule approximation que le script introduit lui-même.

## La nuance qui empêche de sur-conclure

Ce chiffre **ne vaut que dans le régime de confiance observé**. Black-Litterman
mélange prior et vues en proportion de la confiance ; le rapport analysé porte
des confiances de 0,90 à 0,98, qui écrasent le prior. Mesurer la sensibilité
au prior uniquement là reviendrait à conclure « le prior n'a pas d'importance »
alors qu'on aurait montré « ces vues-là écrasent le prior ».

| Confiance moyenne | Actif le plus sensible | Écart max |
|---|---|---|
| 0,10 | BTC | **12,37 %** |
| 0,24 | BTC | 9,87 % |
| 0,48 | BTC | 10,45 % |
| 0,72 | ETH | 2,36 % |
| 0,96 | ETH | 0,49 % |

**Le prior compte d'autant plus que l'IA est incertaine.** Le chiffre de
0,5 % ne doit jamais être cité sans son régime de confiance.

## Ce que ça dit du projet, au-delà de la question posée

Trois lectures à garder ensemble :

1. **L'approximation de capitalisation ne porte pas les résultats publiés.**
   Elle peut être documentée comme limite, sans réserve sur le classement des
   stratégies. Le dernier défaut méthodologique connu est donc chiffré, et
   il est bénin.

2. **Mais elle n'est bénigne que parce que les confiances sont hautes.** Or
   `docs/research/calibration-confiance.md` a montré que ces confiances ne
   sont **pas informatives** : elles mesurent la timidité de la vue, pas sa
   fiabilité. L'allocation est donc pilotée par des vues dont la pondération
   est essentiellement du bruit, et le prior de marché — la seule composante
   dont on sait qu'elle repose sur une donnée réelle — n'y pèse presque rien.

3. **Conséquence pratique.** Si une version future recalibrait les confiances
   vers le bas (ce que la calibration suggère), le prior reprendrait du
   poids et cette analyse serait à rejouer. Le script existe justement pour
   ça : il tourne en quelques secondes, hors ligne.

[[calibration-confiance]] [[correction-horizon-black-litterman]]
