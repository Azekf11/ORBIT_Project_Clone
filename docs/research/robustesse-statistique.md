---
name: robustesse-statistique
description: "Le bootstrap tranche : l'avantage brut de l'IA sur BTC n'est réel que dans 50,6 % des rééchantillonnages. Statistiquement indistinguable. Seule la lecture par régime survit"
metadata: 
  node_type: memory
  type: project
  modified: 2026-08-03T00:00:00.000Z
---

**Établi le 2026-08-03.** Script : `backend/robustness_analysis.py`, sortie
`robustness_analysis.json`, exposé par `GET /api/robustness` et affiché en
tête de l'onglet **Robustesse**. Entièrement hors ligne.

## La question

Le projet publie « +36,06 % pour l'IA, meilleur rendement brut des neuf ».
Le chiffre est exact. Il ne dit rien de sa fiabilité : trente-et-une périodes
de trente jours, ce n'est pas un grand échantillon, et un écart de 0,20 point
peut n'être qu'un accident de tirage.

## Le résultat, et il est net

| Comparaison | Écart cumulé | Avantage / période (log) | IC 95 % | Verdict |
|---|---|---|---|---|
| **IA vs BTC, brut** | **+0,20 %** | **+0,005 %** | [−1,37 % ; +1,29 %] | **indistinguables** |
| IA vs BTC, net | −3,28 % | −0,079 % | [−1,45 % ; +1,21 %] | indistinguables |
| IA vs Risk Parity, net | −1,93 % | −0,047 % | [−1,78 % ; +1,65 %] | indistinguables |
| IA vs Équipondéré, net | +2,81 % | +0,069 % | [−1,80 % ; +1,79 %] | indistinguables |

**P(l'IA devant BTC en brut) = 50,6 %.** Un tirage sur deux. L'intervalle de
confiance sur l'avantage par période est **270 fois plus large que
l'estimation**.

En net, l'IA n'est première que dans **13 %** des rééchantillonnages, pour un
rang observé de 3 sur 9.

**Ce que ça change dans la rédaction.** « La stratégie IA produit le meilleur
rendement brut des neuf » reste vrai *sur le chemin historique testé*. « La
stratégie IA est meilleure » n'est pas défendable : l'échantillon ne permet
pas de trancher. Les deux phrases doivent être distinguées avec soin — c'est
la différence entre décrire une observation et affirmer une propriété.

## Trois précautions de méthode, toutes testées

**Seules des statistiques invariantes à l'ordre sont rééchantillonnées.** Le
rendement cumulé est un produit, donc commutatif. Le **max drawdown** suit le
chemin : le bootstrapper produirait un chiffre dénué de sens. Il est exclu, et
un test vérifie que l'ordre change bien le drawdown — sans quoi on pourrait
croire l'exclusion superflue.

**Le tirage est conjoint entre stratégies.** À chaque tirage, les neuf
stratégies reçoivent les mêmes périodes. Des tirages indépendants casseraient
leur corrélation et donneraient des intervalles faussement étroits sur leurs
écarts. Vérifié par un test décisif : comparer une série à sa propre copie
donne un écart **exactement nul à chaque tirage**, ce qui serait impossible
avec des tirages séparés.

**L'écart se lit en log-rendement par période.** Comparer deux rendements
cumulés donne un intervalle énorme ([−87 % ; +102 %]) parce que le cumul est
un produit : la variance de marché s'y multiplie au lieu de s'annuler, même
sur des tirages appariés. Le log est additif, la variation commune s'annule
réellement, et l'intervalle mesure enfin l'avantage propre. Le classement est
identique — cumuler ou sommer les logs range dans le même ordre.

**Ce que le bootstrap ne dit pas.** Il mesure la variabilité d'échantillonnage
*de ces 31 périodes*, pas la performance future. Il suppose les périodes
échangeables ; elles sont non chevauchantes, mais la volatilité crypto
s'agglutine. Un bootstrap par blocs serait plus prudent, impraticable sur 31
observations. **Les intervalles publiés sont donc plutôt optimistes.**

## La seule piste qui survit : les régimes de marché

| Régime | Périodes | Rang IA | IA / période | En tête |
|---|---|---|---|---|
| Haussier | 8 | 6/9 | +18,40 % | ETH achat-conservation |
| **Latéral** | 16 | **3/9** | +1,83 % | Markowitz |
| Baissier | 7 | 6/9 | −16,58 % | 60/40 |

L'IA se classe nettement mieux en marché **latéral** qu'en marché
directionnel. C'est cohérent avec le reste du dossier : elle ne prédit pas la
direction (47,1 %), donc elle ne capte pas les tendances ; ce qu'elle fait,
c'est répartir un peu mieux quand il n'y a pas de tendance à suivre.

**Le seuil de ±10 % a été choisi sur ces données** — même défaut que celui
reproché ailleurs. Il est donc testé contre son propre arbitraire : de 5 % à
20 %, l'IA reste entre **2ᵉ et 3ᵉ** en latéral et entre **5ᵉ et 7ᵉ** en
directionnel. La conclusion ne dépend pas du seuil.

Les seuils qui vident un régime (moins de 5 périodes) sont écartés du verdict
mais **restent affichés** : choisir la plage qui arrange serait exactement le
défaut que ce contrôle cherche à détecter.

Avec 7 à 16 périodes par régime, c'est **la piste la plus solide du projet**,
pas encore un résultat. Elle appelle une validation hors échantillon.

## Métriques complétées au passage

`compute_performance_metrics` renvoie désormais aussi **Sortino** (ne compte
que la volatilité baissière), **Calmar** (rendement annualisé sur pire perte)
et **CVaR** sur les rendements de période.

Réserve publiée avec le CVaR : sur 31 périodes, la queue à 95 % ne contient
que **2 observations**. Ce n'est pas une espérance de queue estimée, c'est à
peu près le pire mois observé. Le champ `n_periodes_dans_la_queue_95` est
publié à côté pour que personne ne s'y trompe.

[[backtest-31-31-resultat-final]] [[audit-des-parametres]]
