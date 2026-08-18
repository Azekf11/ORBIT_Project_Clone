---
name: systeme-multi-agents
description: "Le système multi-agents (dossier agents/) — 10 agents LangGraph, règle anti-fuite Llama/Gemini, quota Gemini 20 req/jour/modèle contourné par un modèle par agent"
metadata: 
  node_type: memory
  type: project
  originSessionId: dbc6e95f-e341-46ad-9963-4cfe3454f54c
  modified: 2026-07-31T08:33:02.644Z
---

Créé le 2026-07-31 dans `backend/agents/` (voir `backend/agents/README.md`, écrit pour un
débutant en multi-agents). Dix agents en LangGraph : agent macro → 5 agents
d'actif **en parallèle** (Send API + réducteurs `Annotated[list, operator.add]`)
→ agent mère (arbitrage) → Black-Litterman (le code existant, pas de
réimplémentation) → 3 auditeurs en parallèle (données, calculs, résultats).
Sortie : `agents_report.json`, consommé par l'API, le dashboard et l'app iOS.

**Règle anti-fuite du futur, appliquée par le code** (`ProviderPolicy` dans
`backend/agents/config.py`, lève `FutureLeakError`) : en mode backtest les agents qui
produisent des vues sont forcés sur Llama/Groq (coupure fin 2023) ; en mode
live Gemini est autorisé ; les auditeurs, qui ne produisent aucune vue,
utilisent Gemini dans les deux modes.

**Contraintes Gemini découvertes en test réel (2026-07-31)** :
- Palier gratuit = **20 requêtes/jour et par MODÈLE**
  (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`). D'où `MODEL_BY_AGENT` :
  un modèle attitré par agent + chaîne de repli automatique. Modèles
  disponibles sur cette clé : gemini-3.6-flash, 3.5-flash, 3.5-flash-lite,
  3.1-flash-lite, 3-flash-preview. Les « Pro » n'ont plus de palier gratuit.
- **La température est ignorée sur Gemini 3.x** (dépréciée 21/07/2026). La
  dispersion existe quand même (échantillonnage interne) donc la confiance
  par dispersion reste valable, mais elle n'est plus pilotable — à mentionner
  dans le rapport de stage. Sur Groq elle reste contrôlée par temperature=0.7.
- N_SAMPLES_PER_ASSET = 3 (contre 10 dans le pipeline principal), imposé par
  ce quota.

Premier run complet réussi : 21 appels, 149 s, allocation BTC 83 % / USDT 17 %,
3 verdicts d'audit. [[architecture-produit-stage26]]
