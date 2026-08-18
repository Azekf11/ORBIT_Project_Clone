---
name: backtest-31-31-resultat-final
description: "Résultat publié = campagne v2 (horizon corrigé), 31/31, 9 stratégies nettes de frais — l'IA a le meilleur brut et finit 3e en net ; réduire le turnover a été testé et réfuté"
metadata: 
  node_type: memory
  type: project
  originSessionId: dbc6e95f-e341-46ad-9963-4cfe3454f54c
  modified: 2026-08-03T00:00:00.000Z
---

**Campagne v2 (horizon corrigé), 31/31 périodes, 2024-01-01 → 2026-07-01.**
C'est ce que servent l'API, les dashboards et l'app depuis le 2026-08-03.
Nette de frais : 0,10 % de frais + 0,05 % de glissement sur le notionnel
échangé, dérive des poids prise en compte.

| Stratégie | Net | Brut | Sharpe | Max DD | Turnover |
|---|---|---|---|---|---|
| **BTC achat-conservation** | **+35,65 %** | +35,86 % | **0,47** | −49,3 % | 3,2 % |
| Risk Parity (ERC) | +34,30 % | +35,14 % | 0,46 | **−43,7 %** | 13,4 % |
| **IA (BL + LLM)** | +32,37 % | **+36,06 %** | 0,46 | −45,6 % | 58,8 % |
| IA — rebalancement partiel (λ=0,5) | +30,26 % | +31,91 % | 0,44 | −44,4 % | 26,9 % |
| Équipondéré | +29,56 % | +30,31 % | 0,44 | −51,4 % | 12,1 % |
| 60/40 crypto-stable | +11,36 % | +11,89 % | 0,29 | −38,6 % | 10,2 % |
| Markowitz | +4,49 % | +7,57 % | 0,33 | −63,4 % | 64,6 % |
| ETH achat-conservation | −31,67 % | −31,57 % | 0,15 | −66,3 % | 3,2 % |
| Momentum 30 j | −36,26 % | −31,58 % | −0,04 | −53,9 % | 150 % |

MAE vues IA 18,06 pts vs naïve 21,30 pts · direction 47,1 %.

**Le résultat central** : une fois l'échelle temporelle réparée, l'IA produit
le **meilleur rendement brut des neuf stratégies** (+36,06 %, devant BTC
achat-conservation). Elle finit pourtant **troisième en net** : 58,8 % de
turnover par rebalancement lui coûtent 2,73 % de frais. *L'écart brut observé
est positif, mais du même ordre que le coût de sa mise en œuvre — et que le
bruit d'échantillonnage.* C'est plus intéressant qu'une victoire ou une
défaite franche, et c'est la phrase qui résume le projet.

Cet écart brut vaut **+0,20 point sur 31 périodes**, et le bootstrap ne le
distingue pas de zéro. Ne jamais écrire « le modèle génère de l'alpha ».

**Réduire le turnover : testé, réfuté.** L'hypothèse était que ces 58,8 %
contenaient du bruit supprimable. C'est l'inverse — le brut décroît de façon
monotone avec l'activité : λ=1,00 → +36,06 % ; λ=0,85 → +33,72 % ; λ=0,50 →
+31,91 % ; λ=0,30 → +30,66 %. Diviser le turnover par 3,5 économise 1,5 pt de
frais et coûte 5,4 pts de brut. **Aucune part du turnover ne s'est révélée
être du bruit supprimable** — sur ce chemin de prix et à ce barème.

C'est une **association, pas une causalité** : à λ < 1 le portefeuille reste
partiellement collé aux poids précédents, donc le coût vient peut-être du
retard de suivi plutôt que de la transaction. Indiscernables ici.

La variante λ=0,5 reste dans le backtest sous `ia_partial`, comme témoin du
compromis et non comme amélioration.

Une politique de « bande morte » a aussi été essayée puis rejetée :
+68 % à θ=0,65 contre +23 % à θ=0,75, alors que θ=0,65 et θ=0,70 sautent le
*même* nombre de rebalancements. Du surapprentissage sur un chemin de prix,
pas un signal. Ne pas rouvrir sans données hors échantillon.

**Direction correcte 47,1 %** (49,0 % en v1) : dans les deux campagnes, la
qualité directionnelle reste celle du hasard. L'avantage de l'IA ne vient pas
de la justesse de ses prédictions mais de la façon dont Black-Litterman
pondère des vues imparfaites.

**Historique des chiffres, pour ne pas se tromper de version** : 21 périodes
partielles → IA en tête à +7,75 % (artefact d'un trou de collecte de 10 mois,
**ne jamais citer**) ; v1 31/31 nettes → IA 4e à +19,44 % ; v2 31/31 nettes →
IA 3e à +32,37 %. Toujours préciser la campagne : 13 points bruts séparent v1
de v2 sur la seule stratégie IA. v1 est archivée dans `_archive/` et n'est pas
comparable à v2. [[correction-horizon-black-litterman]]
