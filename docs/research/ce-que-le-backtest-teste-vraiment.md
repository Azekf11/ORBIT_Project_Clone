---
name: ce-que-le-backtest-teste-vraiment
description: "CLARIFICATION CRITIQUE : le backtest ne fait PAS tourner la chaîne à 10 agents. Il teste un seul appel LLM échantillonné 10 fois. Le système multi-agents n'a jamais été backtesté"
metadata: 
  node_type: memory
  type: project
  modified: 2026-08-03T00:00:00.000Z
---

**Établi le 2026-08-03, en préparant l'étude d'ablation demandée en revue.**

Le projet contient **deux systèmes de production de vues**, et il est facile
— y compris pour un lecteur attentif — de croire que le second est celui qui
a été évalué. Il ne l'est pas.

## Les deux systèmes

| | Backtest (`backend/black_litterman.py`) | Chaîne d'agents (`backend/agents/`) |
|---|---|---|
| Graphe | 3 nœuds : `data_fetcher → ai_analyst → optimizer` | 10 agents LangGraph |
| Production des vues | **1 seul appel LLM**, tous les actifs d'un coup | 1 macro + 5 agents d'actif + 1 agent mère |
| Échantillons | 10 par appel (`N_LLM_SAMPLES`) | 3 par actif (`N_SAMPLES_PER_ASSET`) |
| Auditeurs | aucun | 3, en parallèle |
| Appels par période | ~10 | ~20 |
| Sortie | `backtest_progress.json`, 31 périodes | `agents_report.json`, **une seule date** |
| Mode | backtest, Llama imposé | live (Gemini) ou backtest ponctuel |

`backend/black_litterman.py` **n'importe rien de `backend/agents/`** — vérifié, et un test
l'épingle désormais.

## Ce que ça implique, et il faut l'écrire

**Les résultats publiés (+36,06 % brut, 3ᵉ en net) évaluent « des vues LLM
échantillonnées injectées dans Black-Litterman ».** Ils n'évaluent PAS
l'architecture multi-agents.

Le rapport ne peut donc pas écrire « notre système multi-agents obtient
+36,06 % ». La formulation exacte est : *« un analyste LLM unique, interrogé
dix fois pour mesurer sa dispersion, dont les vues alimentent
Black-Litterman »*.

Ce n'est **pas un défaut du backtest** — il est honnête sur ce qu'il fait, et
la règle anti-fuite du futur y est appliquée strictement. C'est un défaut de
**récit** : la chaîne à 10 agents est la partie la plus visible du projet, et
rien n'indiquait qu'elle n'était pas celle qui produit les chiffres.

## L'étude d'ablation demandée devient parfaitement posée

La revue demandait : « chaque agent apporte-t-il quelque chose ? ». La
réponse est qu'on ne peut pas le savoir avec les données actuelles — mais la
question est excellente, et le projet contient déjà **les deux bras de
l'expérience** :

```
Bras A (existant, 31 périodes)   1 analyste LLM, 10 échantillons -> BL
Bras B (à collecter)             10 agents, agent mère -> BL
```

Comparer les deux sur les **mêmes 31 périodes** répondrait à la question la
plus intéressante du projet : *une architecture multi-agents apporte-t-elle
un gain mesurable sur un analyste unique bien échantillonné, une fois les
coûts de transaction pris en compte ?*

**Le script existe** : `backend/collect_agents_campaign.py`, testé hors ligne
(23 tests). Il reprend la grille exacte du bras A, impose le mode backtest,
stocke les vues par spécialiste, et reprend après interruption de quota.

**Ce qu'il faut pour la mener :**

1. Une collecte du bras B sur les 31 mêmes dates, en mode backtest (Llama
   imposé par `ProviderPolicy`, sinon fuite du futur). Environ 20 appels par
   période contre 10 aujourd'hui, soit **2 à 3 jours de quota Groq**.
2. Stocker en plus, à chaque période, les **vues de chaque spécialiste avant
   arbitrage**. Sans elles, l'ablation « agent mère contre moyenne
   arithmétique » — le point 12 de la revue — restera impossible, exactement
   comme les confiances manquantes de v1 avaient rendu la calibration
   impossible avant la recollecte v2. **C'est le même piège, et il est encore
   évitable cette fois.**
3. Rejouer `backend/robustness_analysis.py` sur les deux bras : avec 31 périodes, le
   bootstrap dira très probablement « indistinguables », et ce sera un
   résultat en soi.

## Prédiction à écrire AVANT de collecter

Poser la prédiction maintenant évite de raconter après coup une histoire qui
s'ajuste au résultat :

> Compte tenu de la direction correcte à 47,1 % et de la confiance non
> informative, **il est peu probable que le bras multi-agents produise un
> écart statistiquement distinguable**. Le gain attendu de l'architecture est
> ailleurs : traçabilité, auditabilité, explication — pas performance.

Si le résultat contredit cette prédiction, ce sera d'autant plus intéressant.
S'il la confirme, la conclusion « le multi-agent apporte de la lisibilité,
pas du rendement » sera défendable parce qu'elle aura été annoncée.

[[systeme-multi-agents]] [[robustesse-statistique]] [[audit-des-parametres]]
