# Préenregistrement — Sensibilité du portefeuille aux confiances

**Posé le 2026-08-03, avant tout balayage sur données réelles.**

Le script est écrit et testé ; il n'a tourné que sur des entrées synthétiques.
La prédiction ci-dessous est donc formulée sans connaître le résultat réel.

---

## La question

À quel point l'allocation publiée dépend-elle du **nombre** qu'on donne à
Black-Litterman comme confiance dans les vues ?

C'est le trou le plus attaquable du projet, parce que trois faits établis
séparément deviennent gênants une fois réunis :

1. les confiances observées valent **0,90 à 0,98** — quasiment le maximum ;
2. la calibration a démontré qu'elles sont **non informatives** : une fois
   l'ampleur de la vue neutralisée, ρ = −0,046 (p = 0,61). Elles mesurent la
   timidité de la réponse, pas sa fiabilité ;
3. dans Black-Litterman, la confiance décide de **l'arbitrage entre le prior
   de marché et la vue**.

## Le protocole, figé

À **vues constantes**, balayer la confiance sur {0,05 · 0,10 · 0,20 · 0,30 ·
0,50 · 0,70 · 0,90 · 0,95}, uniformément sur tous les actifs, et mesurer :

- l'écart à l'allocation publiée (demi-somme des écarts absolus) ;
- la concentration (nombre effectif d'actifs) ;
- **la part du chemin prior → vue parcourue par le posterior** ;
- le rendement et le turnover, quand les 31 périodes sont disponibles.

**Décision méthodologique.** La part du chemin est mesurée **globalement**, en
norme L2 sur tous les actifs, **jamais actif par actif**. Black-Litterman est
multivarié : une vue sur un actif déplace les autres par la covariance, et le
ratio par actif atteint des valeurs absurdes — **1809 % constaté** sur les
données réelles du projet. Un test épingle la version globale.

**Contrainte de données assumée.** Le balayage exige la matrice de covariance
exacte de l'optimiseur. La reconstituer depuis les rendements réalisés
utiliserait du futur par rapport à la période testée, et ne reproduirait pas
le shrinkage de Ledoit-Wolf : elle parlerait d'une autre matrice que celle qui
a décidé des poids. Le script **refuse** de le faire.

## La prédiction

> Dans le régime réellement observé (0,90-0,98), **le posterior parcourra plus
> de 80 % du chemin entre le prior de marché et la vue du LLM**. Autrement
> dit : le prior de marché ne pèsera plus que pour environ un cinquième, voire
> moins.
>
> L'allocation sera **fortement sensible** au niveau de confiance : je
> m'attends à un écart d'au moins 20 points de portefeuille entre les
> extrémités du balayage.
>
> Et une conséquence qu'il faudra regarder de près : **abaisser la confiance
> devrait réduire le turnover**, puisque le portefeuille reste plus proche du
> prior de marché, qui bouge lentement. Si c'est le cas, ça donne un second
> levier de réduction du turnover — distinct du λ déjà réfuté, et cette fois
> agissant sur la *cause* plutôt que sur l'*effet*.

## Ce qui confirmerait, ce qui réfuterait

| Issue | Lecture |
|---|---|
| Part du chemin > 80 % dans le régime observé | **Prédiction confirmée.** Le portefeuille publié est presque entièrement l'opinion du LLM, pondérée par une mesure non calibrée. À écrire tel quel dans les limites du rapport. |
| Part du chemin < 50 % | **Prédiction réfutée**, et c'est une bonne nouvelle : le prior de marché amortirait davantage qu'attendu, et la non-calibration de la confiance porterait à moins de conséquences. |
| Allocation peu sensible (< 10 pts d'écart) | Le problème serait bien plus bénin qu'annoncé. Il faudrait alors comprendre pourquoi — probablement les bornes de l'optimiseur, ou des vues proches du prior. |
| Turnover décroissant avec la confiance | Second levier identifié. **Ne pas l'optimiser sur ces 31 périodes** : ce serait exactement le surapprentissage que la bande morte a déjà produit. À poser comme piste, pas comme réglage. |

## Le piège à ne pas répéter

La politique de bande morte a été rejetée parce que son rendement passait de
+68 % à +23 % pour 0,10 de variation du seuil — du surapprentissage sur un
chemin de prix particulier.

**Si le balayage fait apparaître une confiance « optimale », elle n'en est pas
une.** Elle sera le point qui a le mieux marché sur cet échantillon. La
publier comme un réglage recommandé serait la même faute, avec un paramètre
différent.

## Ce que cette expérience ne pourra PAS dire

- Quelle confiance il *faudrait* employer. Le balayage décrit une dépendance ;
  il ne désigne pas un optimum défendable hors échantillon.
- Si une confiance calibrée existerait. C'est une autre expérience, qui
  demande des données hors échantillon.

---

[[calibration-confiance]] [[sensibilite-market-cap]] [[audit-des-parametres]]
