# Préenregistrement — L'agent mère apporte-t-il autre chose qu'un shrinkage ?

**Posé le 2026-08-06, APRÈS avoir vu les résultats du bras C — et c'est une
faiblesse qu'il faut déclarer d'entrée.**

Les préenregistrements 11 à 14 de ce projet ont été écrits avant leurs
données. Celui-ci ne peut pas l'être : la question naît du résultat de
l'ablation (l'agent mère se comporte comme un opérateur de rétrécissement).
**Toute conclusion tirée de cette expérience porte donc un statut inférieur à
celui du bras C**, et doit être présentée comme exploratoire.

**⚠️ Cette expérience ne doit PAS être exécutée avant que l'audit des
hypothèses quantitatives soit clos et ses corrections décidées.** Elle est
écrite maintenant pour que sa prédiction précède sa mesure, pas pour être
lancée maintenant.

---

## La question

L'ablation C − D montre que retirer l'agent mère coûte 21 points cumulés. La
mesure du comportement montre qu'il agit comme un rétrécissement non uniforme
(médiane λ = 0,783, écart-type 0,259, 31,6 % des vues intactes).

> **Un facteur λ fixe, déterministe, sans aucun appel de modèle, produirait-il
> le même effet ?**

Si oui, l'agent mère — dix appels de modèle, deux à trois minutes, du quota —
n'apporte rien qu'une multiplication ne donne.

## Hypothèses

- **H₀** : à rétrécissement équivalent, l'arbitrage de l'agent mère ne produit
  pas de portefeuille différent d'un λ fixe.
- **H₁** : il en produit un, et l'écart n'est pas explicable par le seul λ.

## Variables

**Indépendante** : la règle de consolidation — λ fixe déterministe *contre*
arbitrage par LLM.

**Dépendantes, déclarées d'avance** (aucune autre ne sera rapportée comme
résultat) :

1. rendement net cumulé sur 31 périodes ;
2. turnover moyen ;
3. écart de poids L1 moyen à l'allocation du bras C ;
4. nombre effectif d'actifs moyen ;
5. part du chemin prior → vue parcourue.

## Les λ candidats, et leur règle de sélection

**Le piège central : choisir λ en regardant la performance du bras C
fabriquerait le résultat.** Chaque candidat est donc défini par une règle qui
n'utilise aucune performance.

| λ | Règle | Statut |
|---|---|---|
| **1,00** | aucun rétrécissement — **c'est exactement le bras D, déjà collecté** | **confirmatoire** |
| **0,50** | valeur ronde fixée a priori, à mi-chemin de l'intervalle | **confirmatoire** |
| **0,783** | médiane empirique de λ observée sur le bras C | **exploratoire** |

⚠️ **Pourquoi 0,783 ne peut pas être confirmatoire** : il est calculé sur les
31 périodes mêmes qui servent à conclure. C'est une fuite — atténuée (il vient
du *comportement*, pas de la *performance*), mais réelle.

**Alternative plus propre, à trancher ICI et pas après** : calculer λ sur les
15 premières périodes et n'évaluer que sur les 16 suivantes. Elle supprime la
fuite et coûte la moitié d'un échantillon déjà insuffisant. **Décision
retenue : garder les 31 périodes et publier 0,783 comme exploratoire**, parce
qu'un test sur 16 périodes aurait un seuil de détection encore plus haut que
les 1,9-3,3 %/période déjà constatés — il ne trancherait rien du tout.

## Protocole

1. Pour chaque période et chaque actif, partir de
   `vues_par_specialiste[t].vue_pct` — les vues **avant** arbitrage.
2. `vue = λ × vue_spécialiste`, **zéro appel de modèle**.
3. **Confiances : celles des spécialistes** (`confiance` mesurée par
   dispersion), jamais celles issues de l'agent mère. Sinon deux variables
   changent à la fois et l'expérience ne mesure plus rien.
4. Passer par `allocation_pour(...)` — le **même** chemin que A, B′, C et D.
5. Comptabiliser avec `bl.compute_turnover` et le barème 0,15 %, comme
   l'ablation.
6. Aucune écriture dans `ablation_agents.json` : sortie dédiée.

## Test statistique

Le même que partout ailleurs, sans exception : différence appariée en
log-rendements par période, bootstrap à graine fixe (`SEED = 20260803`),
IC 95 %, **et publication systématique de l'effet minimal détectable à côté de
l'estimation**. Correction de Holm sur les deux duels confirmatoires
uniquement.

**Un verdict « indistinguable » est attendu** — l'expérience 13 le garantit
pour tout effet sous ~1,9 %/période. Il ne renseignera pas sur l'architecture.

## Le confondant qui peut ruiner l'interprétation

**L'agent mère arrondit 82 % de ses vues au demi-point ; un λ fixe
n'arrondit pas.** Si un écart apparaît, rien ne dira s'il vient du
rétrécissement ou de l'arrondi.

**Conséquence sur le protocole** : soit un quatrième bras `λ fixe + arrondi au
demi-point` est ajouté pour séparer les deux, soit **l'expérience renonce
explicitement à attribuer l'effet**. Choisir après avoir vu les chiffres
serait exactement la faute que ce document existe pour empêcher.

**Décision retenue : ajouter le bras avec arrondi**, en statut exploratoire.

## Prédictions posées d'avance

- **(a)** λ = 1,00 reproduira le bras D **au flottant près** (c'est un
  contrôle de bon fonctionnement du harnais, pas une prédiction sur le monde).
- **(b)** Aucun des duels λ-fixe *contre* agent mère ne dépassera son seuil de
  détection.
- **(c)** L'écart de poids L1 entre « λ = 0,783 fixe » et le bras C sera
  **inférieur à 10 points** en moyenne — autrement dit, le rétrécissement
  explique l'essentiel de ce que fait l'agent mère.
- **(d)** Le turnover du bras λ fixe sera **inférieur** à celui du bras C,
  parce qu'un facteur constant ne réagit pas au contexte.

## Ce qui réfuterait chaque prédiction

- **(a)** réfutée si l'écart dépasse 1e-6 : le harnais serait faux, et
  **l'expérience s'arrête là**.
- **(b)** réfutée si un duel dépasse son seuil — ce serait le premier du
  projet, et il faudrait le vérifier avant de le publier.
- **(c)** réfutée si l'écart L1 dépasse 10 points : l'agent mère ferait alors
  quelque chose de qualitativement différent d'un rétrécissement, et il
  faudrait dire quoi.
- **(d)** réfutée si le turnover du λ fixe est supérieur : le caractère
  adaptatif de l'agent mère **réduirait** les échanges, ce qui serait un
  résultat en soi.

## Ce que cette expérience ne pourra pas dire

Que l'agent mère est inutile. Elle compare **une** consigne de prompt à
**trois** valeurs de λ, sur **un** chemin de prix, avec un dispositif dont on
sait qu'il ne peut pas trancher un effet sous 1,9 % par période.

Elle peut en revanche établir un fait négatif utile : *si un λ constant
reproduit le portefeuille de l'agent mère à quelques points près, alors dix
appels de modèle par période achètent quelque chose que ce protocole ne voit
pas.*

## Interdiction explicite

**Cette expérience ne peut servir à améliorer le bras C.** Ses résultats ne
peuvent pas être utilisés pour modifier une consigne, un seuil, ou la
consolidation. Le bras C est gelé au même titre que la stratégie publiée.
