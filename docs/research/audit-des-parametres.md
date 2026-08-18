---
name: audit-des-parametres
description: "Quels paramètres ont été choisis en regardant les données de test — le vrai risque de surapprentissage du projet. Un seul l'a été, et il n'est pas dans la stratégie publiée"
metadata: 
  node_type: memory
  type: project
  modified: 2026-08-03T00:00:00.000Z
---

**Établi le 2026-08-03.** Le projet n'entraîne aucun modèle : il n'y a ni
poids appris, ni descente de gradient, ni jeu d'entraînement. On pourrait en
conclure qu'il n'y a pas de surapprentissage possible. Ce serait faux.

Le risque ici est le **surapprentissage de chercheur** : regarder les
résultats, changer un paramètre, regarder à nouveau, et garder ce qui
marche. Sur 31 périodes il suffit de quelques essais pour fabriquer un
résultat qui ne survivra à rien. Ce risque ne se mesure pas dans les
chiffres — il s'audite en relisant le code et l'historique des décisions.

Chaque paramètre libre du projet est donc classé ci-dessous par **provenance**.
Un test (`tests/test_audit_parametres.py`) épingle leurs valeurs : les
changer fait échouer la suite et force à mettre cette page à jour.

## A priori — fixés sans regarder les résultats

| Paramètre | Valeur | Provenance |
|---|---|---|
| `RISK_AVERSION_DELTA` | 2,5 | Valeur standard de la littérature. `market_implied_risk_aversion()` exigerait un indice de marché crypto propre, indisponible en pratique. Documenté dans le code. |
| `CRYPTO_RISK_FREE_RATE` | 0,0 | Choix de simplicité, assumé : USDT est traité comme un actif du portefeuille, pas comme une référence sans risque injectée dans la formule. |
| `CRYPTO_DAYS_PER_YEAR` | 365 | Les cryptos cotent 7j/7. Les 252 jours ouvrés hérités des actions n'ont pas de sens ici. |
| `USDT_MAX_WEIGHT` | 0,30 | Raison **structurelle**, pas de performance : sans plafond, un actif à volatilité quasi nulle ressemble à un repas gratuit pour un optimiseur moyenne-variance et écrase l'allocation. Identifié avant l'intégration d'USDT. |
| `BACKTEST_LOOKBACK_DAYS` | 180 | Fenêtre d'estimation, fixée à la conception. Jamais balayée. |
| `BACKTEST_REBALANCE_FREQUENCY_DAYS` | 30 | Vient du sujet de stage. Contrainte, pas choix. |
| `N_LLM_SAMPLES` | 10 | Compromis quota / précision de la dispersion. |
| `LLM_SAMPLING_TEMPERATURE` | 0,7 | Sert à **obtenir** de la dispersion, pas à améliorer un résultat. |
| Frais 0,10 % + glissement 0,05 % | 0,15 % | Barème plausible fixé à l'avance. La sensibilité a ensuite montré le classement stable de 0,05 % à 0,29 % — l'ordre idéal : choisir, puis vérifier que le choix ne porte rien. |

## Arbitraire, documenté, jamais réglé sur les résultats

| Paramètre | Valeur | Statut |
|---|---|---|
| `LLM_CONFIDENCE_SCALE` | 5,0 | Le code le dit lui-même : « choix arbitraire mais documenté ». Il fixe la vitesse à laquelle la confiance décroît avec la dispersion. **Jamais balayé, jamais optimisé.** |

Nuance importante : la calibration de confiance a montré que le nombre
produit est **non informatif** (ρ partiel −0,046). Ce paramètre pèse donc
moins qu'il n'y paraît — mais il reste un bouton libre, et le dire vaut mieux
que de le taire.

## Choisis APRÈS avoir vu les résultats — le vrai risque

| Paramètre | Valeur | Ce qu'il faut en dire |
|---|---|---|
| `PARTIAL_REBALANCE_LAMBDA` | 0,5 | **Choisi a posteriori.** λ = 0,5 a été retenu après avoir balayé 1,00 / 0,85 / 0,50 / 0,30 sur la période de test. |
| Seuils de régime (`backend/robustness_analysis.py`) | ±10 % | **Choisi a posteriori**, en regardant ces données. |

**Pourquoi ce n'est pas fatal, et ce qu'il faut quand même écrire :**

`ia_partial` n'est **pas la stratégie publiée**. Elle figure dans le backtest
comme *témoin du compromis* turnover/frais, pas comme une amélioration — et
le balayage a montré une dégradation **monotone** du brut, donc aucune valeur
de λ n'a été sélectionnée pour sa performance. Le résultat publié
(+32,37 % net, rang 3) ne dépend pas d'elle. Il faut néanmoins écrire dans le
rapport que λ a été fixé après observation, et ne jamais présenter
`ia_partial` comme un résultat.

Les seuils de régime, eux, ont été **testés contre leur propre arbitraire** :
de 5 % à 20 %, l'IA reste entre 2ᵉ et 3ᵉ en marché latéral et entre 5ᵉ et 7ᵉ
en marché directionnel. La conclusion ne dépend pas du seuil, ce que
`backend/robustness_analysis.py` vérifie et affiche à chaque exécution.

## Exploré sur le jeu de test, puis rejeté

La politique de **bande morte** (rebalancer seulement au-delà d'un écart
seuil θ) a été explorée sur la période de test. C'est en toute rigueur une
fuite d'information — mais ce qui compte est ce qu'on en a fait :

- θ = 0,65 donnait **+68 %**, θ = 0,75 donnait **+23 %**, alors que θ = 0,65
  et θ = 0,70 sautaient le *même* nombre de rebalancements ;
- la piste a été **rejetée pour cette instabilité même**, et non retenue à sa
  meilleure valeur.

C'est le comportement correct : explorer puis rejeter pour cause
d'instabilité, plutôt que sélectionner le maximum. Retenir θ = 0,65 aurait
été le contre-exemple parfait — un résultat spectaculaire et entièrement
fabriqué.

## Ce que cet audit ne remplace pas

Un audit de provenance dit d'où viennent les paramètres. Il ne remplace pas
une **validation hors échantillon**, qui reste le manque principal du
projet :

- une seule fenêtre historique, 2024-01 → 2026-07 ;
- 31 périodes, dont le bootstrap montre qu'elles ne permettent pas de
  distinguer l'IA de BTC achat-conservation ;
- une seule fenêtre historique, faute de modèle à coupure antérieure à
  2024 — remonter plus loin avec Llama exposerait le backtest à une fuite du
  futur, ce que le principe n°2 interdit.

**Attention à ne pas dire « pas de walk-forward » : c'est faux dans les deux
sens.** La ré-estimation à origine glissante EST faite —
`BACKTEST_LOOKBACK_DAYS = 180` et la fenêtre est recalculée à chacune des 31
dates de rebalancement. Dire l'inverse sous-estime le protocole réel.

Ce qui manque est une **seconde fenêtre indépendante**, et cette limite tient
au modèle disponible, pas au principe. Llama 3.1 8B a été choisi pour le
palier gratuit de Groq ; sa coupure fin 2023 borne le backtest à 2024+.
Tester 2021-2023 demanderait un modèle à coupure plus ancienne — faisable en
principe, seulement coûteux à mettre en place.

**C'est donc une limitation EXPÉRIMENTALE, pas une impossibilité
fondamentale.** La présenter comme un obstacle indépassable du domaine serait
se donner le beau rôle : un évaluateur verra qu'il suffit d'un autre modèle.

[[backtest-31-31-resultat-final]] [[calibration-confiance]]
