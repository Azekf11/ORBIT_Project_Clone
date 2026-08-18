# « Montre-moi les données dont l'agent disposait à cet instant »

**Priorité n°6 de la revue externe**, traitée le 2026-08-13.

    python3 -m backend.audit_des_sources --carte              # hors ligne
    python3 -m backend.audit_des_sources --date 2024-01-01    # exige le réseau
    python3 -m backend.audit_des_sources --campagne           # les 31 périodes

---

## Le résultat, et il n'était pas attendu

La note sur la [provenance](provenance-des-decisions.md) concluait que les
entrées des agents ne sont **pas stockées**. C'est exact — et incomplet.

> **Elles ne sont pas stockées, mais elles sont RECONSTRUCTIBLES.**

Et la reconstruction se **prouve**, ce qui la distingue d'une reconstruction
plausible :

| | Résultat |
|---|---|
| Périodes reconstruites et **prouvées** | **31 / 31** |
| Pire écart à la covariance stockée | **1,45e-05** (seuil 1e-3) |
| Nombres cités par les agents | **450** |
| **Retrouvés dans leurs entrées reconstruites** | **371 (82,4 %)** |
| Orphelins | 79 (17,6 %) |

À comparer au constat de la provenance : depuis le **dossier seul**, 11
nombres sur 450 étaient vérifiables (2,4 %). Depuis les **sources
reconstruites**, on passe à **82,4 %**.

## Comment la reconstruction se prouve

Deux preuves indépendantes, et il faut les deux :

1. **la covariance.** On refait la collecte sur la fenêtre exacte
   (`rebalance_date − lookback_days` → `rebalance_date`), on recalcule
   Ledoit-Wolf par `prior_de_marche` — le point unique de la convention
   d'horizon — et on compare à la covariance **stockée**. Si elle coïncide,
   les prix reconstruits sont ceux qui ont servi ;
2. **les nombres cités.** Les indicateurs recalculés doivent retrouver les
   valeurs qui apparaissent dans le raisonnement de l'agent.

Exemple complet — BTC au 2024-01-01, fenêtre 2023-07-05 → 2024-01-01,
181 cotations, écart à la covariance **3,21e-07** :

| Ce que l'agent a écrit | Reconstruit |
|---|---|
| « +11,99 % » sur 30 jours | `perf_30j_pct` = **+11,99** ✓ |
| « volatilité annualisée de 38,89 % » | `volatilite_annualisee_pct` = **38,89** ✓ |
| « est de 2 % » | son propre échantillon `[1, 2, 2]` ✓ |

Et le contexte macro, reconstruit lui aussi :

> Taux directeur Fed moyen (FEDFUNDS) sur 2023-07-05 → 2024-01-01 : **5,30 %**
> Fear & Greed Index moyen : **56,6/100**

— exactement les valeurs que la synthèse macro stockée reprend.

## ⚠️ Le seuil est calibré par la MESURE, pas choisi au goût

La première version rejetait une période sur trois avec un seuil à 1e-6. Au
lieu de le relâcher jusqu'à ce que ça passe, il a été **calibré sur ce qu'il
doit discriminer** — la bonne fenêtre contre une fenêtre décalée :

| Décalage de fenêtre | Écart relatif à la covariance |
|---|---|
| **0 jour** (la bonne) | **1,45e-05** |
| 1 jour | 2,01e-02 — **1 383 fois plus** |
| 2 jours | 1,60e-02 |
| 5 jours | 9,04e-03 |

Trois ordres de grandeur séparent les deux régimes. **1e-3 tombe au milieu du
fossé** : il accepte les fractions de point de base par lesquelles l'archive
USDT (cross-validée à 30 bp) diffère de ce que la collecte avait lu, et rejette
tout décalage de fenêtre. Le seuil trop strict rejetait des reconstructions
**parfaites** — leurs indicateurs coïncidaient à la deuxième décimale.

## La carte des sources

| Source | État | Preuve |
|---|---|---|
| Prix Binance (BTC, ETH, SOL, XRP) | ✓ **reconstructible** | la covariance recalculée reproduit celle stockée |
| Prix USDT (Kraken + archive Coinbase) | ✓ **reconstructible** | idem, via l'archive au-delà de ~700 j |
| Indicateurs par actif | ✓ **reconstructible** | dérivés des prix, formule déterministe |
| Taux FRED (FEDFUNDS) | ✓ **reconstructible** | série historique |
| Fear & Greed | ✓ **reconstructible** | l'API rend l'historique complet |
| Capitalisations | ~ **approximé** | supply actuelle × prix historique — déjà une approximation à la collecte |
| Titres RSS | ✗ **perdu** | aucune archive, flux glissant |

⚠️ **La seule source définitivement perdue est SANS EFFET sur le backtest** :
les flux RSS y sont **désactivés** par construction, faute d'archive. Pour les
31 périodes publiées, **rien de ce que l'agent a vu n'est perdu.**

## Les 79 orphelins — ce qu'ils sont, et ce qu'ils ne sont pas

Un orphelin est un nombre cité qui ne correspond à aucune entrée reconstruite
ni à aucune sortie de l'agent. **Deux ont été examinés, et aucun n'est une
donnée inventée** : ce sont des conversions que l'agent fait lui-même.

> « La volatilité annualisée de **62,50 %** suggère un mouvement de l'ordre de
> **±15 %** sur 30 jours »

La conversion exacte donne 62,50 × √(30/365) = **17,9 %**. L'agent annonce
15 %. Même schéma au 2025-08-23 : 83,72 % annualisé → il annonce ±23,25 %, la
conversion exacte donne 24,0 %.

**Ce sont donc des approximations d'arithmétique, pas des faits fabriqués** —
et elles n'entrent dans aucun calcul : seule la vue chiffrée sort de l'agent.
⚠️ Deux orphelins sur 79 ont été lus ; **rien ne permet d'affirmer que les 77
autres sont de la même nature**, et les caractériser demanderait de les lire un
par un.

## Ce que ça change pour le rapport

La formulation défendable devient :

> *« Les entrées des agents ne sont pas conservées, mais elles sont
> reconstructibles à partir de sources immuables, et la reconstruction se
> prouve en reproduisant la covariance stockée. Sur les 31 périodes publiées,
> 82,4 % des nombres cités par les agents sont retrouvés dans leurs
> entrées. »*

**Ce qu'il ne faut PAS écrire** : « la provenance est complète ». Elle est
*reconstructible*, ce qui n'est pas la même chose — elle dépend de la
disponibilité future de Binance, de Kraken et d'une archive locale hors dépôt.
Stocker les entrées reste la bonne pratique, et la spécification est écrite
dans la note de provenance.

## ⚠️ Pourquoi ce n'est pas une fuite du futur

Les prix passés sont immuables : la bougie du 2023-12-31 vaut aujourd'hui ce
qu'elle valait à la collecte. La fenêtre reconstruite s'arrête à
`rebalance_date`, jamais après — et c'est le contrôle par la covariance qui le
**garantit**, puisqu'une fenêtre décalée d'un seul jour ne la reproduit pas
(mesuré : 1 383 fois l'écart).

## Ce que ce module ne fait PAS

- Il **n'appelle aucun modèle** : il reconstruit les ENTRÉES, jamais les vues.
  Rejouer les vues demanderait des appels, donc un autre tirage, donc une
  autre expérience.
- Il **exige le réseau**, comme `download_usdt_archive`. Il n'entre pas dans
  la suite de tests, qui est hors ligne par principe ; ses tests couvrent la
  dérivation de fenêtre, la carte des sources et l'appariement des citations.
- Il **ne couvre que le bras C**. Le bras B publié ne stocke pas de
  covariance : sa reconstruction ne pourrait pas se prouver.
