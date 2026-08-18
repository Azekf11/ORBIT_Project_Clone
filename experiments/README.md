# Registre des expériences

Une ligne par question posée aux données, avec son verdict et l'endroit exact
où les chiffres vivent.

**Ce registre POINTE, il ne recopie pas.** Chaque expérience a déjà son script,
sa sortie JSON et sa note de contexte ; les recopier ici créerait une seconde
source de vérité, et le mode de défaillance documenté de ce projet est
exactement celui-là — deux chiffres plausibles, aucun moyen de savoir lequel
fait foi. Pour un chiffre, ouvrir la sortie. Pour le *pourquoi*, la note.

Ce que ce fichier apporte que les autres n'ont pas : **la vue d'ensemble**, et
la distinction nette entre ce qui est tranché, ce qui est en cours, et ce qui
n'a pas encore été tenté.

---

## Le gel

**La stratégie publiée ne bouge plus.** `backtest_progress.json` (31 périodes,
campagne v2) et `backtest_results.json` sont figés. Toute variation devient une
expérience datée dans ce registre, jamais une modification de la référence.

Ce n'est pas une intention : `tests/test_resultats_publies.py` contient les
chiffres du rapport écrits en dur et **échoue exprès** si l'un d'eux change.
Un basculement reste possible, mais il devient délibéré — il force à mettre à
jour le test, `README.md` et `docs/research/` d'un seul mouvement.

---

## Expériences tranchées

| № | Question | Verdict | Script | Sortie | Détail |
|---|---|---|---|---|---|
| 01 | L'échelle temporelle du prior BL est-elle correcte ? | **Non — défaut n°1 du projet, corrigé.** Le brut de l'IA passe de +21,55 % à +36,06 % | `backend/black_litterman.py` | `backtest_results.json` | [correction-horizon](../docs/research/correction-horizon-black-litterman.md) |
| 02 | Les 58,8 % de turnover contiennent-ils du bruit supprimable ? | **Réfutée.** Diviser λ par 3,5 économise 1,5 pt de frais et coûte 5,4 pts de brut | `backend/black_litterman.py` (`ia_partial`) | `backtest_results.json` | [resultat-final](../docs/research/backtest-31-31-resultat-final.md) |
| 03 | Une politique de bande morte ferait-elle mieux ? | **Rejetée.** +68 % → +23 % pour 0,10 de variation du seuil : surapprentissage | — | — | [resultat-final](../docs/research/backtest-31-31-resultat-final.md) |
| 04 | La **consistance** des réponses (dispersion) prédit-elle la fiabilité d'une vue ? | **Réfutée.** ρ = −0,046 (p = 0,61) une fois l'ampleur de la vue neutralisée | `backend/confidence_calibration.py` | `confidence_calibration.json` | [calibration-confiance](../docs/research/calibration-confiance.md) |
| 05 | Le classement dépend-il du barème de frais retenu ? | **Mesuré.** Stable de 0,05 % à 0,29 % ; l'IA n'est 1ʳᵉ que sous 0,008 % | `backend/fee_sensitivity.py` | `fee_sensitivity.json` | [sensibilite-frais](../docs/research/sensibilite-frais.md) |
| 06 | L'approximation de capitalisation historique fausse-t-elle le prior ? | **Mesurée, bénigne** — mais seulement dans le régime de confiance observé | `backend/market_cap_sensitivity.py` | `market_cap_sensitivity.json` | [sensibilite-market-cap](../docs/research/sensibilite-market-cap.md) |
| 07 | L'avantage de l'IA est-il distinguable du hasard ? | **Non. Le résultat le plus important du projet.** P(IA > BTC en brut) = 50,6 % | `backend/robustness_analysis.py` | `robustness_analysis.json` | [robustesse-statistique](../docs/research/robustesse-statistique.md) |
| 08 | L'IA se comporte-t-elle différemment selon le régime de marché ? | **Piste la plus solide.** 3ᵉ/9 en latéral contre 6ᵉ/9 en directionnel, stable de 5 % à 20 % de seuil | `backend/robustness_analysis.py` | `robustness_analysis.json` | [robustesse-statistique](../docs/research/robustesse-statistique.md) |
| 09 | Des paramètres ont-ils été choisis après avoir vu les données ? | **Un seul** (λ du rebalancement partiel), et il n'entre pas dans la stratégie publiée | — | — | [audit-des-parametres](../docs/research/audit-des-parametres.md) |
| 13 | **Quel est le plus petit effet que 31 périodes permettent de détecter ?** | **Aucun des 36 duels publiés n'est décidable.** Le duel IA vs BTC aurait exigé un effet 25× plus grand ; le verdict « indistinguable » était garanti par le plan | `backend/power_analysis.py` | `power_analysis.json` | [puissance-du-plan](../docs/research/puissance-du-plan.md) |
| 14 | **Faut-il plafonner la confiance avant Idzorek ?** | **Défaut confirmé, correction préenregistrée et pas encore active.** À confiance = 1, Idzorek pose Ω = 0 et le prior de marché est intégralement écrasé — constaté sur BTC (2025-12-21), XRP (2026-01-20) et USDT (2026-04-20) dans le bras C. **Plafond ACTIVÉ à 0,95 le 2026-08-06, et les 4 prédictions tiennent** : écart de poids médian 0,000 pt, maximal 2,635 pt, effet net **+0,38 pt** — correction de principe, pas de performance. Un obstacle annoncé par la fiche (`--verifier` casserait) s'est révélé **inexistant** à la mesure | `backend/noyau/config.py` | — | [14-plafond-de-confiance](preenregistrements/14-plafond-de-confiance.md) |
| 10 | Les chiffres publiés se reproduisent-ils ailleurs ? | **Oui.** macOS/Python 3.13 et Linux/Python 3.11, trois bibliothèques numériques à des versions différentes | `tests/test_resultats_publies.py` | — | `requirements.txt` |
| 12 | **À quel point le portefeuille dépend-il de la confiance accordée aux vues ?** | **Mesuré sur 31 périodes réelles.** La part du chemin prior → vue passe de **11 %** (confiance 0,05) à **96 %** (0,95) : dans le régime observé, le prior de marché ne pèse presque plus. Et les confiances **mesurées** (0,40-1,00, une par couple) font mieux que tout niveau uniforme — +3,80 pt sur le meilleur, avec **moins** de turnover ; écart très au-dessous du seuil de détection, donc à ne pas présenter comme un verdict | `backend/confidence_sensitivity.py` | `confidence_sensitivity.json` | [12-sensibilite-confiances](preenregistrements/12-sensibilite-confiances.md) |
| 11 | **Une architecture multi-agents fait-elle mieux qu'un analyste unique bien échantillonné ?** | **Indistinguable, comme préenregistré.** Le bras C est en tête des neuf (+38,13 % net contre +32,37 %), et **aucun des 36 duels ne dépasse son seuil** : C vs B′ vaut +0,137 %/période pour un seuil de 3,26 %. L'agent mère se révèle un opérateur de **shrinkage** (82 % de vues arrondies contre 31 % chez ses spécialistes) ; sans lui, le bras D perd 21 points | `backend/ablation_agents.py` | `ablation_agents.json` | [ablation-multi-agents](../docs/research/ablation-multi-agents.md) |
| 16 | **Le classement des bras survit-il aux hyperparamètres ?** | **Il tient — mais le paramètre décisif n'est aucun de ceux qu'on surveillait.** C devant B′ sur **85,2 %** des 27 points, devant D sur **100 %**. Le plus influent est **`USDT_MAX_WEIGHT`** (amplitude **26,7 pts**), devant l'échelle de confiance (12,7), δ (9,1), τ (3,4) et `ddof` (0,14). **2 prédictions sur 5 réfutées**, consignées telles quelles. ⚠️ Un premier balayage, invalidé, rendait un pic parfait sur la valeur par défaut — erreur d'unité ×100 masquée par un court-circuit sur le défaut | `backend/hyperparam_sensitivity.py` | `hyperparam_sensitivity.json` | [16-sensibilite-hyperparametres](preenregistrements/16-sensibilite-hyperparametres.md) |
| 17 | **Peut-on remonter d'un poids jusqu'à la donnée qui l'a produit ?** | **L'aval est exact, l'amont n'existe pas.** Les 7 maillons de la vue au poids se rejouent à **0,00e+00** sur les 155 couples ; les ENTRÉES des agents et les prix horodatés sont stockés **0 fois sur 155**. Mesuré par les agents eux-mêmes : sur **450 nombres cités** dans leurs raisonnements, **439 ne sont pas reproductibles** depuis le dossier. Audit d'état, sans prédiction — donc sans préenregistrement | `backend/provenance.py` | — | [provenance-des-decisions](../docs/research/provenance-des-decisions.md) |
| 19 | **Que coûtent les bornes du garde-fou, et le 45 % est-il un point choisi ?** | **Il n'a pas été réglé sur ces données — et l'écart qu'il produit ne survit pas au jackknife.** Appliquer le garde-fou aux 31 périodes publiées change le net cumulé de **+28,54 pt** (profil modéré), mais **retirer les 3 périodes les plus influentes inverse le signe : −6,36 pt** — même inversion sur les trois profils. Le mécanisme est nommé : le prorata porte une ligne à **3,07 % jusqu'à 45 %** juste avant une période où XRP fait +44 %. Sur le balayage 0,20 → 1,00, **0,45 est un minimum LOCAL** (le sommet est à 0,30), donc l'accusation « valeur ajustée après coup » tombe. **Q2 tranchée** : sur **10 626 allocations × 3 profils**, aucune ne ressort en violation — marge la plus serrée, nombre effectif 2,532 pour 2,5 exigés en « prudent ». **2 prédictions sur 5 réfutées** | `backend/garde_fou_sensitivity.py` | `garde_fou_sensitivity.json` | [19-bornes-du-garde-fou](preenregistrements/19-bornes-du-garde-fou.md) |
| 18 | **Peut-on montrer les données dont l'agent disposait à CET instant ?** | **Oui — les entrées ne sont pas stockées, mais elles se RECONSTRUISENT, et la reconstruction se PROUVE.** Les 31 périodes reconstruites reproduisent la covariance stockée (pire écart **1,45e-05**, seuil **1e-3 calibré par la mesure** : un décalage d'un jour vaut 2,01e-02, 1 383 fois plus). Sur **450 nombres cités** par les agents, **371 (82,4 %) sont retrouvés** dans leurs entrées — contre 11 depuis le dossier seul. Les 79 orphelins examinés sont des conversions approximatives de l'agent, pas des faits inventés. La seule source PERDUE (titres RSS) est désactivée en backtest | `backend/audit_des_sources.py` | — | [audit-des-sources](../docs/research/audit-des-sources.md) |

## Expériences en cours

| № | Question | État | Script | Préenregistrement |
|---|---|---|---|---|
*(aucune — les douze expériences ouvertes ont été tranchées.)*

## Ce qui n'a pas été tenté, et pourquoi

| Question | Pourquoi pas |
|---|---|
| Walk-forward sur une **seconde fenêtre** (2021-2023) | Demande un modèle à coupure antérieure à 2021. Faisable en principe — c'est une limitation **expérimentale**, pas une impossibilité du domaine. Hors budget du stage. |
| Apprendre une confiance calibrée sur les 31 périodes | Ce serait du surapprentissage sur l'échantillon qui sert aussi à conclure. À ne tenter qu'avec des données hors échantillon. |
| Exécution d'ordres réels | Hors périmètre par conception. Change la problématique (custody, slippage, conformité) sans rien apporter à la démonstration. |

---

## Comment ajouter une expérience

1. **Écrire le préenregistrement AVANT de collecter ou de calculer** —
   hypothèse, ce qui la confirmerait, ce qui la réfuterait, et la prédiction.
   Poser la prédiction après coup produit une histoire qui s'ajuste au
   résultat ; le lecteur ne peut plus faire la différence, et l'auteur non plus.
2. Écrire le script, avec un **contrôle de reproduction** : il doit refuser de
   produire un résultat s'il n'arrive pas d'abord à retrouver les chiffres
   déjà publiés.
3. Le tester hors ligne, et **valider les tests par mutation** — un test qui
   n'a jamais échoué ne prouve rien.
4. Ajouter la ligne ici, la note dans `docs/research/`, et l'entrée dans
   `README.md`.

> Un verdict négatif est un résultat. Cinq des onze expériences tranchées de
> ce registre réfutent une hypothèse du projet, et c'est ce qui lui donne sa
> valeur. L'expérience 13 va plus loin : **trois de ses cinq prédictions
> préenregistrées sont réfutées, dont une par une faute de raisonnement de
> l'auteur** — consignée plutôt que corrigée en silence, parce qu'un
> préenregistrement qu'on retouche après coup ne vaut rien.
