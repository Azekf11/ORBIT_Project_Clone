# L'ablation multi-agents — ce que la campagne du bras C a répondu

Expérience 11, **préenregistrée le 2026-08-03 pendant la collecte**, tranchée
le 2026-08-06 quand la campagne a atteint 31/31. Script :
`backend/ablation_agents.py`. Sortie : `ablation_agents.json`. Données :
`agents_campaign_progress.json` (versionné, 31 périodes, 465 Ko).

---

## Le résultat, en une phrase

**Sur le chemin historique testé, la chaîne à dix agents produit le meilleur
rendement des neuf bras — et aucun des 36 duels n'est décidable.** Les deux
comparaisons confirmatoires sortent « indistinguables », exactement comme le
préenregistrement l'avait annoncé avant la collecte.

---

## Le classement, net de frais (0,15 % tout compris)

| Bras | Net | Brut | Turnover |
|---|---|---|---|
| **C — 10 agents avec agent mère** | **+38,13 %** | **+42,07 %** | 62,6 % |
| B' — mêmes vues que B, chemin des autres bras | +32,38 % | +36,07 % | 58,8 % |
| B — analyste unique, 10 échantillons **[PUBLIÉ]** | +32,37 % | +36,06 % | 58,8 % |
| A naïf, confiance 0,10 | +21,93 % | +25,01 % | 54,5 % |
| **D — spécialistes sans agent mère** | +17,05 % | +20,85 % | 68,7 % |
| A naïf, confiance 0,50 | +13,87 % | +18,97 % | 94,3 % |
| A naïf, confiance 0,30 | +13,28 % | +17,47 % | 77,2 % |
| A naïf, confiance 0,70 | −1,56 % | +3,95 % | 116,1 % |
| A naïf, confiance 0,90 | −2,74 % | +3,40 % | 130,8 % |

## Les deux duels confirmatoires

Déclarés **avant** la collecte, et les seuls à porter un statut confirmatoire.

| Duel | Écart cumulé | Par période | IC 95 % | Seuil détectable | Décidable |
|---|---|---|---|---|:--:|
| **C vs B'** — l'architecture apporte-t-elle quelque chose ? | +5,75 pts | +0,137 % | [−1,97 % ; +2,55 %] | **3,26 %** | **non** |
| **C vs D** — l'agent mère apporte-t-il quelque chose ? | +21,08 pts | +0,534 % | [−0,58 % ; +1,99 %] | **1,86 %** | **non** |

P(C devant B') = **53,6 %** — un tirage sur deux. P(C devant D) = **79,0 %**.

**Aucun des 36 duels ne dépasse son seuil** (`depasse_le_seuil: false`
partout). C'est la prédiction du préenregistrement, vérifiée.

### Deux critères différents, et il faut les distinguer

Le préenregistrement fixait **deux** barres, et les confondre serait une
faute de lecture :

- le **plancher de bruit de l'instrument**, mesuré par le duel B vs B′ (mêmes
  vues, chemin des autres bras) : **0,01 point cumulé**. Le harnais est donc
  précis ;
- le **seuil de détection statistique** (MDE), qui dépend de la taille
  d'échantillon : 1,9 à 3,3 % par période selon le duel.

L'écart C − B′ vaut 5,75 points, soit **575 fois le plancher de bruit** : il
n'est pas fabriqué par l'instrument. Il reste pourtant **24 fois sous le seuil
de détection** : 31 périodes ne permettent pas de le distinguer du hasard.

> **La formulation défendable est donc :** *« l'instrument est assez précis
> pour que cet écart ne soit pas un artefact de rejeu, et l'échantillon est
> trop petit pour qu'il soit distinguable du bruit d'échantillonnage. »*
> Écrire « la chaîne multi-agents bat l'analyste unique de 5,8 points » est
> exact au chiffre près et **non défendable** comme conclusion.

## Ce que fait l'agent mère — mesuré, pas raconté

| Mesure | Valeur |
|---|---|
| Atténuation médiane des vues | **0,75** |
| Variation médiane de confiance | −0,07 |
| Vues arbitrées sur un demi-point | **82 %** (spécialistes : 31 %) |
| Vues ramenées à zéro | 8 / 134 |
| Confiances **relevées** | **0** (doit être 0) |

**L'agent mère se comporte comme un opérateur de shrinkage, pas comme un
arbitre.** Il arrondit deux fois et demie plus que ses spécialistes et
atténue d'un quart en médiane. Le bras D — les mêmes spécialistes sans lui —
perd 21 points et gagne 6 points de turnover : retirer le shrinkage laisse des
vues brutes qui font tourner le portefeuille davantage pour moins de résultat.

⚠️ **Cette lecture reste conditionnelle à une consigne de prompt.** Le prompt
de l'agent mère lui demande explicitement d'atténuer. L'écart C − D ne mesure
donc pas une propriété émergente de l'architecture, mais l'effet de cette
consigne, bornée par le code.

## Le code a refusé 17 dépassements sur 155

Répartition des 155 couples actif-période, par source de la vue retenue :

| Source | Couples |
|---|---|
| arbitrage agent mère (atténuation) | 105 |
| spécialiste (vue quasi nulle, arbitrage sans effet) | 21 |
| **amplification au-delà du spécialiste REFUSÉE** | **16** |
| arbitrage agent mère (vue du spécialiste conservée) | 12 |
| **inversion de signe REFUSÉE** | **1** |

**Le modèle a tenté de sortir de son mandat 17 fois sur 155 (11 %), et le
code l'a refusé 17 fois sur 17.** C'est la démonstration empirique du
principe n°4 : ce n'est pas le prompt qui borne l'IA, c'est le code.

## Le confondant redouté ne s'est pas matérialisé

Le préenregistrement signalait un confondant qui poussait vers la prédiction :
si l'agent mère échoue (quota, format, 429), le graphe retombe sur les vues
des spécialistes, et **sur ces couples le bras C EST le bras D** — ce qui
contracte mécaniquement l'écart vers zéro.

Mesuré : **0 période sur 31** sans agent mère, et aucun couple portant
`source = "specialiste (agent mère indisponible)"`. La collecte s'est déroulée
sans une seule défaillance de l'agent mère. Le confondant est écarté par la
mesure, pas par l'espoir.

## La baseline dépend massivement de son paramètre libre

Le bras A n'a **aucune confiance mesurable** — les vues naïves sont
déterministes, donc sans dispersion d'où la déduire. Le harnais balaie donc
0,10 → 0,90 plutôt que de choisir, et le résultat justifie le choix :

**de +21,93 % à −2,74 % selon la valeur retenue**, soit 24,7 points d'écart
sur une baseline. Une baseline dont le classement dépendrait d'un paramètre
libre n'en serait pas une : c'est la fourchette qu'il faut publier, jamais une
valeur.

Fait connexe, cohérent avec le reste du dossier : **plus on injecte les vues
naïves avec confiance, pire c'est** — le turnover passe de 54,5 % à 130,8 % et
le rendement devient négatif. Écraser le prior de marché avec une
extrapolation détruit le portefeuille.

---

## ⚠️ Le résultat le plus inconfortable, et il ne concerne pas l'ablation

Trouvé en vérifiant pourquoi l'auditeur des calculs rendait `non_conforme` sur
sept périodes d'affilée. Le soupçon — « l'auditeur crie encore au loup » —
était **faux** : ses constats critiques sont réels.

`risk_guard.PROFILS["modere"]` plafonne un actif à **45 %** et exige un nombre
effectif d'actifs ≥ 2. Or :

| Bras | Périodes violant le profil « modéré » |
|---|---|
| C — chaîne à 10 agents | **28 / 31** |
| **B — la stratégie PUBLIÉE** | **27 / 31** |

Détail : `poids_max_par_actif` franchi 27 à 28 fois, `nombre_effectif_actifs_min`
19 à 20 fois.

**Ce n'est pas un défaut, c'est la séparation des rôles — mais elle doit être
écrite.** Le backtest mesure la sortie BRUTE de l'optimiseur ; le garde-fou
s'applique dans la couche produit (`POST /api/recommend`). Les chiffres
publiés décrivent donc un portefeuille que le profil « modéré » du projet
**refuserait dans 27 périodes sur 31**.

Deux conséquences, et la seconde est un point fort :

1. **Un lecteur critique posera la question.** « Votre produit refuse ce que votre
   backtest mesure ? » — la réponse honnête est oui, et elle est chiffrée
   ici ;
2. **le garde-fou n'est pas décoratif** : on peut désormais dire qu'il
   mordrait sur 87 % des périodes, au lieu d'affirmer qu'il « protège ».

---

## Contexte de collecte

| | |
|---|---|
| Périodes | 31 / 31, 2024-01-01 → 2026-07-01 |
| Régimes macro détectés | neutre 26, risk-off 5, haussier 0 |
| Conviction déclarée par l'agent mère | faible 26, moyen 5 |
| Appels de modèle, dernière session | 140 réussis, 0 en échec, 1 réessai transitoire |
| Confiance à 1,000 (Ω = 0, prior écrasé) | BTC 2025-12-21, XRP 2026-01-20, USDT 2026-04-20 |

Trois périodes du dernier lot sont tombées en **repli `min_volatility`** : le
posterior Black-Litterman passait intégralement sous le taux sans risque, donc
max-Sharpe était infaisable. Sur ces périodes, l'« allocation IA » est un
portefeuille de variance minimale, pas de Sharpe maximal — à écrire.

---

## Une prédiction de session, réfutée

Posée après lecture des 7 dernières périodes collectées (toutes en
`{BTC 70 %, USDT 30 %}` ou `{BTC 100 %}`) : *« le turnover du bras C sera très
inférieur aux 58,8 % du bras B »*. **Faux — 62,6 %, donc supérieur.**

La prédiction reposait sur un échantillon biaisé : les 7 dernières périodes,
pas les 31. Les 24 premières portent des allocations bien plus variées. C'est
la même faute que celle consignée dans l'expérience 13 — comparer ce qu'on a
sous les yeux à ce dont on parle — et elle est consignée plutôt que corrigée
en silence.

---

[[ce-que-le-backtest-teste-vraiment]] [[puissance-du-plan]] [[robustesse-statistique]]
