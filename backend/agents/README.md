# Le système multi-agents — comment ça marche

Ce dossier contient une **équipe d'agents IA** qui travaillent ensemble pour
produire une recommandation d'allocation de portefeuille, avec sa justification
et son contrôle qualité.

Si tu ne lis qu'une chose, lis ce fichier. Il explique qui fait quoi, dans quel
ordre, sur quelles données, et surtout **pourquoi** c'est construit comme ça.

---

> **⚠️ Ce dossier n'a pas produit les chiffres du backtest.** Les 31 périodes
> publiées viennent d'un analyste LLM unique dans `black_litterman.py`, pas de
> cette chaîne. Elle tourne en direct et n'a jamais été backtestée — voir
> [`docs/research/ce-que-le-backtest-teste-vraiment.md`](../docs/research/ce-que-le-backtest-teste-vraiment.md).

## 1. L'idée en une phrase

Plutôt qu'un seul gros prompt qui demande tout à un modèle, on découpe le
travail entre **dix agents spécialisés** qui se passent l'information dans un
ordre précis — comme une petite salle de marché, où chacun a un métier.

## 2. Qui sont les agents

| # | Agent | Rôle | Produit des vues ? |
|---|-------|------|--------------------|
| 1 | **Agent Macro** | Lit le contexte général (taux Fed réel, Fear & Greed, actualité) et rédige la note de conjoncture du matin | oui |
| 2 | **Agent BTC** | Bitcoin vu comme actif macro : liquidité, taux, flux institutionnels, cycles | oui |
| 3 | **Agent ETH** | Ethereum vu comme plateforme : activité on-chain, L2, ratio ETH/BTC | oui |
| 4 | **Agent SOL** | Solana vu comme actif à bêta élevé : momentum, fiabilité réseau | oui |
| 5 | **Agent XRP** | XRP vu sous l'angle réglementaire et adoption paiements | oui |
| 6 | **Agent USDT** | Tether : surveillance de la parité au dollar | oui |
| 7 | **Agent Mère** | Reçoit tout, arbitre les contradictions, tranche | oui |
| 8 | **Auditeur Données** | Les prix utilisés sont-ils propres ? (trous, doublons, ordre, aberrations) | non |
| 9 | **Auditeur Calculs** | Les chiffres tiennent-ils debout ? (somme des poids, bornes, plausibilité) | non |
| 10 | **Analyste Résultats** | Que raconte le backtest, en français lisible ? | non |

La colonne « produit des vues » n'est pas décorative — voir la section 5.

## 3. Dans quel ordre ils travaillent

```
                          START
                            │
                   ┌────────▼────────┐
                   │ Collecte données│   ← aucun modèle IA ici :
                   │  (prix réels)   │     Binance, Kraken, CoinGecko
                   └────────┬────────┘
                            │
                   ┌────────▼────────┐
                   │  Agent Macro    │   ← publie la note de conjoncture
                   └────────┬────────┘
          ┌──────────┬──────┴──────┬──────────┬──────────┐
          ▼          ▼             ▼          ▼          ▼
      ┌───────┐  ┌───────┐    ┌───────┐  ┌───────┐  ┌────────┐
      │Ag. BTC│  │Ag. ETH│    │Ag. SOL│  │Ag. XRP│  │Ag. USDT│   ← EN PARALLÈLE
      └───┬───┘  └───┬───┘    └───┬───┘  └───┬───┘  └────┬───┘
          └──────────┴──────┬──────┴──────────┴──────────┘
                            │
                   ┌────────▼────────┐
                   │   Agent Mère    │   ← arbitre les 5 vues + la macro
                   └────────┬────────┘
                            │
                   ┌────────▼────────┐
                   │  Black-Litterman│   ← MATHÉMATIQUE PURE, zéro IA
                   │   (optimiseur)  │     → les poids du portefeuille
                   └────────┬────────┘
             ┌──────────────┼──────────────┐
             ▼              ▼              ▼
      ┌────────────┐ ┌────────────┐ ┌────────────┐
      │ Auditeur   │ │ Auditeur   │ │ Analyste   │              ← EN PARALLÈLE
      │ Données    │ │ Calculs    │ │ Résultats  │
      └──────┬─────┘ └──────┬─────┘ └──────┬─────┘
             └──────────────┼──────────────┘
                            ▼
                     agents_report.json
```

**Point essentiel** : l'IA ne calcule **jamais** les poids du portefeuille. Elle
produit des *opinions chiffrées* (« je pense que BTC fera +3,8 % ») assorties
d'une *confiance*. C'est le modèle Black-Litterman — des mathématiques, aucune
IA — qui transforme ces opinions en allocation. C'est exactement ce que demande
le sujet de stage : l'agent est une couche d'orchestration et d'interprétation,
la décision d'allocation repose sur de la théorie quantitative.

## 4. D'où viennent les données

Rien n'est inventé, jamais. Tout vient de sources réelles et gratuites :

| Donnée | Source | Utilisée par |
|--------|--------|--------------|
| Prix BTC, ETH, SOL, XRP | API publique Binance | Collecte → tous les agents d'actif |
| Prix USDT | API publique Kraken + archive Coinbase | idem |
| Capitalisations boursières | CoinGecko | Optimiseur (prior de marché) |
| Taux directeur Fed | FRED (Réserve fédérale) | Agent Macro |
| Fear & Greed Index | alternative.me | Agent Macro |
| Actualité crypto et monde | Cointelegraph RSS, BBC World RSS | Agent Macro |

Si une source est indisponible, le système **lève une erreur** au lieu de
continuer avec une valeur inventée. C'est le principe strict de tout le projet.

## 5. La règle de sécurité la plus importante : pas de fuite du futur

Le projet backteste sur 2024–2026. Un modèle qui **connaît déjà** cette période
ne prédit pas, il se souvient — et le backtest ne vaudrait plus rien.

- **Llama 3.1 8B** (via Groq) a une coupure de connaissances **fin 2023**. Sur
  une période testée en 2024+, il est réellement à l'aveugle.
- **Gemini** a une coupure bien plus récente : il sait ce qu'ont fait BTC et ETH
  en 2024 et 2025.

D'où la règle, écrite en **code** dans `config.py` (classe `ProviderPolicy`)
plutôt que laissée à la vigilance humaine :

| | Agents qui produisent des vues | Agents auditeurs |
|---|---|---|
| **Mode `live`** (aujourd'hui) | Gemini | Gemini |
| **Mode `backtest`** (date passée) | **Llama obligatoire** | Gemini |

Si un agent tente d'utiliser le mauvais modèle, le système lève
`FutureLeakError` et **refuse de tourner**. Mieux vaut un système qui s'arrête
qu'un backtest silencieusement invalide.

Les auditeurs ont droit à Gemini dans les deux modes parce qu'ils **ne
produisent aucune vue** : ils ne peuvent donc rien faire fuiter dans une
décision d'allocation. Ils constatent, ils ne décident pas.

## 6. Comment la « confiance » est calculée (ce n'est pas ce qu'on croit)

On ne demande **jamais** au modèle « quelle est ta confiance ? » — un LLM
répond toujours « 85 % », que ce soit vrai ou non.

À la place, chaque agent d'actif pose **3 fois la même question** et on mesure
la **dispersion** des réponses :

- 3 réponses ≈ identiques (`-4,5 / -4,5 / -4,5`) → le modèle est stable →
  **confiance haute** (1.00)
- 3 réponses très différentes (`+2 / +25 / -3`) → il n'en sait rien →
  **confiance basse**

La formule : `confiance = 1 / (1 + 5 × dispersion)`.

C'est la méthode du papier LLM-BLM, et c'est la confiance qui entre ensuite dans
Black-Litterman (une vue peu fiable pèse moins dans l'allocation finale).

> **Nuance technique honnête** : sur Groq, on obtient la dispersion en imposant
> une température de 0,7. Sur Gemini 3.x, Google a **déprécié le paramètre de
> température** (juillet 2026) — il est ignoré. La dispersion existe quand même
> (vérifié : 4 appels identiques ont donné 3,5 / 3,8 / 3,5 / 3,5), mais elle
> vient de l'échantillonnage interne du modèle, pas d'un réglage qu'on contrôle.
> À mentionner si tu présentes la méthode.

## 7. Un modèle différent par agent (et pourquoi)

Le palier gratuit de l'API Gemini autorise **20 requêtes par jour et par
modèle**. Une chaîne complète en fait une vingtaine : tout envoyer sur un seul
modèle épuise le quota au milieu du premier run — c'est ce qui s'est produit au
premier essai.

Comme le quota se compte **par modèle**, chaque agent a le sien
(`MODEL_BY_AGENT` dans `config.py`). Ce n'est pas qu'une astuce de quota : faire
travailler des modèles différents sur des questions différentes est un vrai
motif multi-agents — une flotte hétérogène est moins exposée au biais commun
d'un modèle unique. Le modèle le plus capable est réservé aux deux rôles les
plus structurants : l'analyste BTC et l'agent mère.

Si un modèle est épuisé, l'agent **bascule automatiquement** sur un autre encore
disponible, et le rapport indique le modèle **réellement** utilisé (pas celui
configuré).

## 8. Les fichiers

| Fichier | Contenu |
|---------|---------|
| `config.py` | Tous les réglages + **la règle anti-fuite du futur** (`ProviderPolicy`) |
| `schemas.py` | Le format de sortie imposé à chaque agent (Pydantic) |
| `llm.py` | **Seul** point d'accès aux modèles : applique la règle, la cadence, les réessais, la bascule de modèle, et journalise tout |
| `indicators.py` | Calculs déterministes par actif (momentum, volatilité, drawdown, force relative) — aucune IA |
| `market_agents.py` | Agent macro + les 5 agents d'actif |
| `chief_agent.py` | Agent mère (arbitrage) + garde-fous de consolidation |
| `auditors.py` | Les 3 agents de contrôle |
| `graph.py` | Le câblage LangGraph (qui parle à qui, dans quel ordre) |
| `run_agents.py` | Point d'entrée : lance tout, écrit `agents_report.json`. Deux paramètres réservés à la collecte de campagne : `abandon_si_un_specialiste_echoue` (ne pas payer la fin d'une période déjà condamnée) et `rapport_sur_disque=False` (ne pas écraser le rapport live du produit avec un rapport de backtest) |

## 9. Deux mécanismes LangGraph à connaître

Ce sont les deux choses qui font fonctionner le graphe sans que les agents se
marchent dessus :

**L'éventail (`Send`)** — au lieu d'écrire cinq nœuds presque identiques, on
déclare **un** nœud `agent_actif` et on lui envoie cinq messages, un par ticker.
LangGraph crée cinq exécutions parallèles.

```python
return [Send("agent_actif", {**state, "ticker": t}) for t in state["tickers"]]
```

**Les réducteurs (`Annotated[list, operator.add]`)** — quand cinq agents
écrivent en même temps dans le même champ, le dernier écraserait les autres. En
annotant le champ, on dit à LangGraph « ne remplace pas, **concatène** ».

```python
asset_reports: Annotated[List[AssetAgentReport], operator.add]
```

C'est l'erreur classique quand on découvre les graphes d'agents : sans le
réducteur, tu perds 4 rapports sur 5 sans aucun message d'erreur.

## 10. Lancer le système

```bash
# Analyse d'aujourd'hui (mode live, Gemini) — le cas normal
python3 -m backend.agents.run_agents

# Rejouer une date passée (Llama obligatoire, anti-fuite du futur)
python3 -m backend.agents.run_agents --mode backtest --date 2025-06-01

# Régler la fenêtre observée et l'horizon de prédiction
python3 -m backend.agents.run_agents --lookback 180 --horizon 30
```

Compter **~2 à 3 minutes** et une vingtaine d'appels de modèle. Le résultat est
écrit dans `agents_report.json` à la racine du projet, et s'affiche
automatiquement dans le dashboard web (onglet **Agents**) et dans l'app iOS.

## 11. Ce que contient `agents_report.json`

Tout est traçable, y compris le journal complet des appels :

```
genere_le, mode, date_analyse, fenetre_debut, horizon_jours
fournisseurs        → quel modèle pour quoi, et la règle appliquée
macro               → régime + synthèse + facteurs favorables/défavorables
agents_actifs[]     → par actif : vue, dispersion, confiance, raisonnement,
                      risque principal, échantillons bruts, modèle utilisé
agent_mere          → lecture globale, arbitrages, désaccords, conviction
vues_consolidees    → la vue finale par actif et d'où elle vient
allocation          → les poids du portefeuille
audits[]            → les 3 rapports d'audit avec leurs constats
journal_appels[]    → chaque appel : agent, modèle, durée, statut
erreurs[]           → ce qui a échoué, jamais masqué
```

## 12. Limites connues, à assumer si tu présentes le projet

1. **3 échantillons par actif**, contre 10 dans le pipeline principal — imposé
   par le quota gratuit Gemini. La dispersion est donc mesurée sur peu de
   points ; elle indique une tendance, pas une statistique robuste.
2. **La température n'est plus contrôlable sur Gemini 3.x** (voir section 6).
3. **L'agent mère ne peut qu'atténuer.** Sa vue finale vaut λ × la vue du
   spécialiste, avec λ ∈ [0, 1] — voir la section 13. Il ne peut donc ni
   inverser un signe, ni dépasser un spécialiste sur son propre actif, ni
   relever une confiance. À rediscuter si tu veux lui donner plus de latitude,
   mais chaque point de latitude est un point de non-déterminisme.
4. **Les auditeurs ne bloquent rien.** Ils constatent et rapportent ; aucune
   allocation n'est refusée automatiquement sur un verdict `non_conforme`. Le
   garde-fou humain reste nécessaire *sur les audits* — en revanche les
   **contraintes de risque**, elles, sont désormais appliquées par le code
   (`risk_guard.py`) et rien ne peut les contourner.

   Depuis le 2026-08-03, l'auditeur des calculs reçoit le profil de risque et
   fait remonter les bornes dépassées (volatilité, perte de scénario,
   concentration effective) comme constats **critiques**. Il vérifiait
   jusque-là la forme des chiffres — somme des poids, plafond USDT — pendant
   qu'un portefeuille très au-delà des limites passait sans remarque.

## 13. Ce que l'agent mère a le droit de faire — et ce qui lui est interdit

Le principe « l'IA n'alloue pas » protège l'allocation. Il ne disait rien de
ce que l'agent mère pouvait faire aux **vues** avant qu'elles n'atteignent
Black-Litterman. La règle est maintenant écrite en code, dans
`consolidate_views` :

```
vue_finale = λ × vue_du_spécialiste,     λ ∈ [0, 1]
confiance_finale ≤ confiance_mesurée par le spécialiste
```

Trois choses deviennent **structurellement impossibles**, quoi que réponde
le modèle :

| Spécialiste | Agent mère propose | Appliqué | Pourquoi |
|---|---|---|---|
| +4,0 % | +2,0 % | **+2,0 %** | Atténuation : autorisée |
| +4,0 % | 0,0 % | **0,0 %** | Atténuation totale : autorisée |
| +4,0 % | +14,0 % | **+4,0 %** | Amplification refusée |
| +4,0 % | −6,0 % | **0,0 %** | Inversion de signe refusée |
| +0,1 % | +3,0 % | **+0,1 %** | Vue quasi nulle : intouchable |

L'asymétrie est volontaire : ramener +50 % à 0 % est autorisé, porter +10 % à
+15 % ne l'est pas. Atténuer va vers le prior de marché, direction toujours
défendable pour qui n'a pas vu le détail des données ; amplifier ou inverser
fabrique une information que personne n'a produite.

Effet de bord utile : « USDT est un stablecoin, sa vue doit rester proche de
zéro » était une phrase du prompt, donc une espérance. C'est devenu une
garantie — une vue de spécialiste sous 0,5 point ne peut plus être écartée de
zéro par personne.

Le rapport conserve, à côté de la vue appliquée, **ce que l'agent mère avait
proposé** et le facteur d'atténuation retenu. On voit donc toujours ce que le
modèle voulait faire et ce que le code a laissé passer.
