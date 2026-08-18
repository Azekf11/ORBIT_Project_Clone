# Préenregistrement — le classement des bras survit-il aux hyperparamètres ?

**Posé le 2026-08-13, avant d'avoir lancé un seul balayage.** Aucune des
valeurs ci-dessous n'a été mesurée au moment où ces lignes sont écrites.

---

## D'où vient la question

Elle est la **priorité n°3** de la revue externe du 2026-08-06 :

> *« Sensibilité des hyperparamètres — τ, confiance, aversion, bornes, frais,
> shrinkage : le classement des bras tient-il ? »*

Et elle vise le trou que l'audit des paramètres a nommé comme **risque n°1** :

> *« Ce n'est pas un paramètre mais un COUPLE : `confiance = 1/(1 + 5·σ)` où σ
> est l'écart-type d'échantillon de trois tirages. `LLM_CONFIDENCE_SCALE = 5`
> n'est justifié nulle part, et `ddof = 1` non plus. »*

Le bras C obtient le rendement net cumulé le plus élevé des neuf
(+38,13 % contre +32,38 % pour B′). **Cet écart est-il une propriété de
l'architecture multi-agents, ou l'artefact d'un réglage arbitraire ?** Tant
qu'on ne l'a pas mesuré, la seconde réponse reste possible, et c'est
exactement la faiblesse qu'un lecteur critique attaquera.

## Ce qui rend l'expérience possible HORS LIGNE

Trois faits, tous vérifiés avant d'écrire cette fiche :

1. `agents_campaign_progress.json` stocke la **matrice de covariance exacte**
   de l'optimiseur (25 flottants par période), le prior, les vues et les
   confiances ;
2. `vues_par_specialiste` stocke les **trois échantillons bruts**
   (`echantillons_pct`) — donc la confiance se **recalcule** sous une autre
   échelle et un autre `ddof`, sans réseau et sans un appel de modèle ;
3. le rejeu à paramètres par défaut reproduit les poids publiés à
   **0.00e+00** — mesuré le 2026-08-13. **C'est la condition de validité de
   tout le reste** : sans elle, un balayage parlerait d'un autre modèle que
   celui qui a produit les chiffres.

## Ce qui est balayé, et pourquoi

| Paramètre | Valeur du projet | Plage balayée | Pourquoi cette plage |
|---|---|---|---|
| `LLM_CONFIDENCE_SCALE` | **5** | 1 → 20 | non justifié ; il fixe **entièrement** la position sur l'axe « prior écrasé », de 11 % à 96 % |
| `ddof` de σ | **1** | 0 et 1 | défaut jamais écrit de `statistics.stdev` ; sur N = 3, change σ d'un facteur √(3/2) ≈ 1,22 |
| `τ` | **0,05** | 0,01 → 1,0 | l'audit a montré qu'il s'annule dans la moyenne posterior, mais **survit dans `bl_cov`** |
| `δ` (aversion) | **2,5** | 1,0 → 6,0 | fixe l'échelle du prior d'équilibre |
| `USDT_MAX_WEIGHT` | **0,30** | 0,10 → 0,50 | **saturé sur 24 périodes sur 31** : c'est lui qui fixe l'allocation du refuge |

Les frais ne sont pas rebalayés : l'expérience 05 l'a déjà fait, et son
verdict tient.

## La question

> **Le classement C > B′ > D survit-il au balayage, ou existe-t-il un réglage
> plausible qui l'inverse ?**

## Prédictions, posées à l'aveugle

- **(a)** le classement **C > B′** tient sur **au moins 80 %** des points de
  balayage ;
- **(b)** `LLM_CONFIDENCE_SCALE` est le paramètre **le plus influent** des
  cinq, mesuré par l'amplitude du rendement net cumulé de C ;
- **(c)** `τ` est le **moins** influent — l'audit prédit son inertie, et cette
  expérience la met à l'épreuve sur les 31 périodes plutôt que sur une ;
- **(d)** le classement **C > D** tient sur **au moins 90 %** des points : le
  bras D perd 21 points, très au-dessus de ce qu'un réglage peut déplacer ;
- **(e)** `ddof = 0` au lieu de 1 déplace le net cumulé de C de **moins de
  2 points**.

## Ce qui RÉFUTERAIT chaque prédiction

- (a) est **réfutée** si C passe derrière B′ sur plus de 20 % des points ;
- (b) est **réfutée** si un autre paramètre produit une amplitude supérieure ;
- (c) est **réfutée** si τ produit une amplitude supérieure à celle de δ ou
  du plafond USDT ;
- (d) est **réfutée** si D passe devant C sur plus de 10 % des points ;
- (e) est **réfutée** par un déplacement de 2 points ou plus.

Une réfutation est **consignée telle quelle**, jamais réécrite après coup —
la prédiction (a) de l'expérience 13 a été réfutée par une faute de
raisonnement de sa propre fiche, et elle est restée écrite.

## Ce que l'expérience ne pourra PAS dire

Quatre limites, posées d'avance :

1. **Elle ne dira pas que l'architecture multi-agents est meilleure.** Aucun
   des 36 duels n'est décidable, et un balayage de paramètres ne crée pas de
   puissance statistique. Un classement stable dit que le résultat n'est pas
   un artefact de réglage — **pas** qu'il est réel.
2. **Elle ne teste qu'un seul chemin de prix.** La stabilité constatée est
   celle de ces 31 périodes ; un autre marché pourrait la démentir.
3. **Elle ne peut pas balayer le bras A ni le bras B publiés.**
   `backtest_progress.json` ne contient aucune donnée de marché ; seul B′,
   rejoué depuis la covariance du bras C, est atteignable hors ligne.
4. **Elle ne dira rien de la fenêtre d'estimation ni du shrinkage.** La
   covariance stockée est celle de Ledoit-Wolf à 180 jours ; la recalculer
   autrement exigerait les prix, donc le réseau, et rouvrirait le risque de
   parler d'une autre matrice que celle qui a décidé des poids.

## Ce qui ne bougera pas

Aucun fichier gelé, aucun paramètre du moteur. Le balayage se fait dans un
module dédié qui **lit** la campagne et n'écrit que son propre rapport. Les
chiffres publiés ne dépendent pas de cette expérience et ne doivent pas
bouger d'un flottant — un contrôle le vérifie avant de produire le moindre
tableau.
