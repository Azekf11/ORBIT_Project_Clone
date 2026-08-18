#!/usr/bin/env python3
"""Collecte le SECOND bras de l'ablation : la chaîne à dix agents, sur les 31 mêmes dates.

## Pourquoi ce script existe

Les 31 périodes publiées ont été produites par un **analyste LLM unique**
interrogé dix fois (`ai_analyst_node` dans `black_litterman.py`). La chaîne à
dix agents de `agents/` n'a **jamais été backtestée** — voir
`docs/research/ce-que-le-backtest-teste-vraiment.md`.

Le projet contient donc déjà les deux bras d'une vraie expérience, et il
manque seulement la collecte du second :

```
Bras A (existant)   1 analyste LLM, 10 échantillons ──┐
                                                       ├── mêmes 31 dates ── comparer
Bras B (ce script)  macro + 5 spécialistes + mère ────┘
```

Question posée : *une architecture multi-agents apporte-t-elle un gain
mesurable sur un analyste unique bien échantillonné, une fois les coûts de
transaction pris en compte ?*

## Le piège que ce script évite, et il a déjà coûté cher une fois

La campagne v1 n'avait pas stocké les **confiances**. Quand la calibration est
devenue nécessaire, elle était impossible : il a fallu tout recollecter, deux
à trois jours de quota Groq.

Le même piège guette ici. Sans les vues de **chaque spécialiste AVANT
arbitrage**, l'ablation « agent mère contre simple moyenne » restera
impossible et imposera une troisième collecte. Ce script les stocke donc
systématiquement, avec les échantillons bruts, la dispersion, la confiance
mesurée, ce que l'agent mère a **proposé** et le facteur d'atténuation
réellement appliqué.

## Garanties

- **Mêmes dates que le bras A**, lues dans `backtest_progress.json`. Une
  grille différente rendrait les deux bras incomparables.
- **Mêmes lookback et horizon**, lus dans le même fichier.
- **Mode backtest imposé** : `ProviderPolicy` force Llama et lève
  `FutureLeakError` si un modèle plus récent est tenté.
- **Reprise après interruption** : chaque période est écrite dès qu'elle est
  produite. Le quota Groq s'épuise en cours de route — c'est prévu, pas
  accidentel. Relancer reprend où ça s'est arrêté.

## Ce qui arrête la session, et ce qui ne l'arrête pas

La distinction a coûté une campagne entière et elle est le cœur de ce script :

| Situation | Réaction |
|---|---|
| **Quota journalier épuisé** (`DailyQuotaExceeded`) | la session s'arrête. La fenêtre est journalière, attendre quelques secondes n'y change rien. |
| **Une période échoue** (spécialiste muet, réseau, format) | on passe à la suivante. Les 30 autres n'y sont pour rien. |
| **Trois périodes d'affilée** | la session s'arrête : ce n'est plus de la malchance. |

Une période en échec n'est **jamais** marquée perdue sur le disque. La reprise
la retentera. Une campagne qui s'amputerait de ses échecs produirait un trou
invisible — le défaut que ce projet a déjà payé une fois.

## Deux niveaux de dry-run

    --dry-run    ce qui SERAIT collecté (instantané, aucun import lourd)
    --verifier   ce qui A ÉTÉ collecté se rejoue-t-il hors ligne ? On recalcule
                 chaque allocation depuis les seules entrées stockées et on la
                 confronte à celle du fichier. C'est ce niveau qui dit si trois
                 jours de quota sont exploitables — avant de les commiter.

Usage :
    python3 -m backend.collect_agents_campaign              # collecte ce que le quota permet
    python3 -m backend.collect_agents_campaign --max 3      # se limite à 3 périodes
    python3 -m backend.collect_agents_campaign --dry-run    # niveau 1 : le plan
    python3 -m backend.collect_agents_campaign --verifier   # niveau 2 : le rejeu hors ligne
    python3 -m backend.collect_agents_campaign --statut     # où ça en est, et si c'est dans git
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Dict, List, Optional

# Les chemins sont ancrés au dossier du script, PAS au dossier courant.
# Ce script se lance typiquement par un chemin absolu depuis n'importe où
# (« python3 /chemin/vers/collect_agents_campaign.py ») : des chemins relatifs
# feraient chercher backtest_progress.json à côté du terminal, et le script
# annoncerait « le bras A n'existe pas » alors qu'il est juste ailleurs.
# La racine du DÉPÔT, jamais le dossier de ce fichier : les données
# vivent à la racine et le code dans backend/. Voir backend/chemins.py.
from .chemins import RACINE_PROJET as PROJECT_DIR

PROGRESS_SOURCE = os.path.join(PROJECT_DIR, "backtest_progress.json")
OUTPUT_FILE = os.path.join(PROJECT_DIR, "agents_campaign_progress.json")

# Pause entre deux périodes. Le quota Groq est une fenêtre glissante de 24 h :
# enchaîner sans répit ne le remplit pas plus vite et multiplie les 429.
PAUSE_ENTRE_PERIODES_S = 5.0


class GrilleIndisponible(RuntimeError):
    """Impossible de lire la grille de dates du bras A."""


# =============================================================================
# Grille et reprise
# =============================================================================

def charger_grille(chemin: str = PROGRESS_SOURCE) -> List[Dict]:
    """Les dates du bras A, telles quelles.

    On ne régénère PAS une grille : on reprend exactement celle qui a produit
    les résultats publiés. Deux bras évalués sur des dates différentes ne se
    comparent pas, et l'écart mesuré parlerait du calendrier plutôt que de
    l'architecture.
    """
    if not os.path.exists(chemin):
        # Message volontairement bavard : la première fois, la cause réelle
        # était un chemin relatif résolu depuis le mauvais dossier. Nommer le
        # fichier cherché évite de rejouer ce diagnostic.
        raise GrilleIndisponible(
            f"Fichier introuvable : {chemin}\n"
            "Le bras A doit exister pour que le bras B ait des dates auxquelles "
            "se comparer.\n"
            "Ce fichier est versionné dans le dépôt : s'il manque, la copie "
            "locale est incomplète (archive partielle plutôt que `git clone` ?)."
        )
    with open(chemin) as f:
        periodes = json.load(f)
    if not periodes:
        raise GrilleIndisponible(f"{chemin} est vide.")

    grille = [
        {
            "rebalance_date": p["rebalance_date"],
            "next_date": p["next_date"],
            "lookback_days": p.get("lookback_days"),
            "horizon_days": p.get("horizon_days"),
            # Recopiées du bras A, et ce n'est pas une contamination : les vues
            # naïves sont une fonction déterministe du prix
            # (`compute_naive_baseline_views`), identique pour tous les bras.
            # Sans elles, `evaluate_backtest_loop` lève KeyError au moment de
            # l'évaluation — c'est-à-dire trois jours de quota plus tard.
            "naive_views": p.get("naive_views"),
        }
        for p in sorted(periodes, key=lambda p: p["rebalance_date"])
    ]

    manquants = [g["rebalance_date"] for g in grille if not g["lookback_days"] or not g["horizon_days"]]
    if manquants:
        raise GrilleIndisponible(
            f"{len(manquants)} période(s) sans lookback/horizon (ex. {manquants[0]}) : "
            "c'est la signature de la campagne v1. Le bras B doit se caler sur v2."
        )
    return grille


def charger_deja_collecte(chemin: str = OUTPUT_FILE) -> Dict[str, Dict]:
    if not os.path.exists(chemin):
        return {}
    with open(chemin) as f:
        return {p["rebalance_date"]: p for p in json.load(f)}


def enregistrer(periodes: Dict[str, Dict], chemin: str = OUTPUT_FILE) -> None:
    """Écriture atomique après CHAQUE période.

    Le quota Groq s'épuise au milieu d'une campagne : c'est le cas normal, pas
    l'exception. Une écriture en fin de boucle perdrait tout ce qui précède.
    """
    ordonnees = sorted(periodes.values(), key=lambda p: p["rebalance_date"])
    tmp = chemin + ".tmp"
    with open(tmp, "w") as f:
        json.dump(ordonnees, f, indent=2, ensure_ascii=False)
    os.replace(tmp, chemin)


# =============================================================================
# Extraction — ce qu'on garde de chaque exécution
# =============================================================================

def extraire_periode(rapport: Dict, grille: Dict) -> Dict:
    """Réduit un rapport d'agents à ce qui sert l'ablation.

    Trois niveaux d'information, et c'est le deuxième qui manquait :

    1. l'allocation finale — pour comparer les performances ;
    2. **les vues de chaque spécialiste AVANT arbitrage** — pour comparer
       l'agent mère à une simple moyenne ;
    3. les vues consolidées et l'atténuation appliquée — pour voir ce que
       l'agent mère a fait, et ce que le code l'a empêché de faire.
    """
    specialistes = {}
    for agent in rapport.get("agents_actifs", []):
        specialistes[agent["ticker"]] = {
            "vue_pct": agent["vue_moyenne_pct"],
            "dispersion_pct": agent["dispersion_pct"],
            "confiance": agent["confiance"],
            "echantillons_pct": agent["echantillons_pct"],
            "n_echantillons_reussis": agent["n_echantillons_reussis"],
            "signal_majoritaire": agent["signal_majoritaire"],
            "modele": agent.get("modele"),
            # LE POURQUOI, et il n'est nulle part ailleurs.
            #
            # `agents_report.json` ne garde que la DERNIÈRE exécution : le
            # raisonnement d'une période est écrasé par la suivante quelques
            # minutes plus tard. Sans copie ici, un écart entre les bras C et D
            # se constate sans jamais pouvoir s'expliquer — et « pourquoi cette
            # vue ? » est précisément la question qu'on pose à une architecture
            # multi-agents.
            #
            # C'est du texte, donc volumineux ; c'est aussi la seule chose que
            # l'ablation ne peut pas reconstituer par le calcul.
            "raisonnement": agent.get("raisonnement"),
            "risque_principal": agent.get("risque_principal"),
        }

    consolidees = rapport.get("vues_consolidees", {})
    return {
        "rebalance_date": grille["rebalance_date"],
        "next_date": grille["next_date"],
        "lookback_days": grille["lookback_days"],
        "horizon_days": grille["horizon_days"],
        "naive_views": grille.get("naive_views"),
        "weights": rapport.get("allocation", {}),
        # LES ENTRÉES DU MODÈLE, et pas seulement sa sortie.
        #
        # `bl_diagnostics.per_asset[t]` porte `market_cap` et `volatility` — les
        # deux ingrédients qui permettent de REJOUER Black-Litterman hors ligne
        # pour cette période, sans Binance, sans Kraken, sans CoinGecko, sans
        # clé d'API. Avec `risk_aversion_delta` et `horizon_days` au niveau du
        # bloc, la chaîne prior -> Idzorek -> poids se reconstitue entièrement.
        #
        # Sans ça, toute question posée plus tard — « et si la confiance valait
        # 0,20 ? », « quels poids donnerait la moyenne des spécialistes ? » —
        # exigerait de rappeler trois API de marché des mois après la collecte,
        # sur une machine qui n'a peut-être plus les clés.
        #
        # C'est exactement le piège des confiances absentes de la campagne v1,
        # déplacé d'un cran : v1 avait gardé les sorties et perdu la mesure ;
        # ici on garderait la sortie et on perdrait les ENTRÉES. Le coût du
        # rattrapage serait le même — tout recollecter.
        "bl_diagnostics": rapport.get("bl_diagnostics"),
        # Vues finales, au même format que le bras A pour que les deux
        # campagnes s'évaluent avec le même code.
        "ai_views": {t: v["vue_pct"] / 100.0 for t, v in consolidees.items()},
        "ai_confidences": {t: v["confiance"] for t, v in consolidees.items()},
        # LE bloc qui rend l'ablation possible.
        "vues_par_specialiste": specialistes,
        "arbitrage_agent_mere": {
            t: {
                "vue_appliquee_pct": v.get("vue_pct"),
                "vue_proposee_pct": v.get("vue_proposee_pct"),
                "vue_specialiste_pct": v.get("vue_specialiste_pct"),
                "attenuation": v.get("attenuation"),
                "source": v.get("source"),
            }
            for t, v in consolidees.items()
        },
        "macro_regime": (rapport.get("macro") or {}).get("regime"),
        # La note macro complète, pas seulement son étiquette : c'est l'entrée
        # COMMUNE aux cinq spécialistes et à l'agent mère. Réduite à un mot,
        # elle ne permet plus de distinguer « les agents ont bien lu le même
        # contexte » de « ils ont lu la même étiquette ».
        "macro": rapport.get("macro"),
        "conviction_agent_mere": (rapport.get("agent_mere") or {}).get("niveau_de_conviction"),
        # Ce que l'agent mère a ÉCRIT. C'est le composant dont le bras D mesure
        # l'apport : sans son texte, un écart C − D reste un chiffre sans
        # explication, et c'est exactement ce qu'on cherche à éviter.
        "agent_mere": rapport.get("agent_mere"),
        "fournisseurs": rapport.get("fournisseurs"),
        "duree_execution_s": rapport.get("duree_execution_s"),
        "erreurs": rapport.get("erreurs", []),
    }


def periode_exploitable(periode: Dict, tickers: List[str]) -> Optional[str]:
    """Motif de rejet, ou None si la période est utilisable.

    Une période incomplète stockée en silence produirait plus tard un backtest
    aux trous invisibles — exactement ce que le projet a déjà payé une fois.
    """
    if not periode.get("weights"):
        return "aucune allocation produite"
    manquants = [t for t in tickers if t not in periode["weights"]]
    if manquants:
        return f"actifs absents de l'allocation : {manquants}"
    if not periode.get("vues_par_specialiste"):
        return "aucune vue de spécialiste — l'ablation serait impossible"
    sans_vue = [t for t in tickers if t not in periode["vues_par_specialiste"]]
    if sans_vue:
        return f"spécialistes manquants : {sans_vue}"
    total = sum(periode["weights"].values())
    if abs(total - 1.0) > 1e-3:
        return f"les poids somment à {total:.4f}"
    motif = motif_de_recollecte(periode)
    if motif:
        return motif
    return None


def motif_de_recollecte(periode: Dict) -> Optional[str]:
    """Ce qui rend une période inutilisable pour une analyse HORS LIGNE.

    Séparé de `periode_exploitable` parce que ce contrôle sert deux fois : au
    moment de la collecte, et à la reprise — où il décide qu'une période déjà
    sur disque doit être refaite. Il ne demande donc pas la liste des tickers,
    qui n'est disponible qu'après l'import tardif de `black_litterman`.
    """
    diagnostics = periode.get("bl_diagnostics")
    if not diagnostics:
        return ("bl_diagnostics absent — collectée avant que les entrées du "
                "modèle soient stockées, donc rejouable seulement avec le réseau")
    par_actif = diagnostics.get("per_asset") or {}
    if not par_actif:
        return "bl_diagnostics sans per_asset : ni capitalisation ni volatilité"
    incomplets = [
        t for t, bloc in par_actif.items()
        if bloc.get("market_cap") is None or bloc.get("volatility") is None
    ]
    if incomplets:
        return f"capitalisation ou volatilité manquante : {sorted(incomplets)}"
    covariance = diagnostics.get("covariance") or {}
    if set(covariance) != set(par_actif):
        return ("matrice de covariance absente ou partielle — la sensibilité "
                "aux confiances devrait reconstituer les corrélations depuis "
                "les rendements réalisés, donc avec du futur")
    if periode.get("naive_views") is None:
        return "naive_views absentes — evaluate_backtest_loop lèverait KeyError"
    return None


# =============================================================================
# Ce qu'une période a coûté
# =============================================================================

def resumer_le_cout(appels: List[Dict]) -> Dict:
    """Ce qu'une tranche du journal d'appels a réellement consommé.

    Le journal (`agents.llm.CALL_LOG`) existait déjà et partait dans le
    rapport ; personne ne le LISAIT pendant la collecte. On voyait donc défiler
    « OK » ou « REJETÉE » sans jamais savoir combien d'appels avaient été payés
    pour y arriver — or c'est la seule grandeur qui décide si la campagne tient
    dans le quota.

    Le détail qui compte est la séparation transitoire / format. Trente réessais
    transitoires veulent dire « ralentis » ; trente réessais de format veulent dire
    « ce modèle ne sait pas produire cette forme », et c'est une tout autre
    décision.
    """
    reussis = [a for a in appels if a.get("statut") == "ok"]
    echecs = [a for a in appels if a.get("statut") == "echec"]
    par_agent: Dict[str, Dict[str, int]] = {}
    for appel in appels:
        bloc = par_agent.setdefault(
            appel.get("agent", "?"), {"ok": 0, "echec": 0, "transitoire": 0, "format": 0})
        if appel.get("statut") == "ok":
            bloc["ok"] += 1
        elif appel.get("statut") == "echec":
            bloc["echec"] += 1
        bloc["transitoire"] += int(appel.get("essais_transitoires") or 0)
        bloc["format"] += int(appel.get("essais_format") or 0)
    return {
        "appels": len(appels),
        "reussis": len(reussis),
        "en_echec": len(echecs),
        "reessais_transitoires": sum(int(a.get("essais_transitoires") or 0) for a in appels),
        "reessais_format": sum(int(a.get("essais_format") or 0) for a in appels),
        "bascules_json": sum(1 for a in appels if a.get("statut") == "bascule_json"),
        "quota_journalier": sum(1 for a in appels if a.get("statut") == "quota_journalier"),
        "secondes_de_modele": round(sum(float(a.get("duree_s") or 0.0) for a in reussis), 1),
        "transports": sorted({a.get("transport") for a in reussis if a.get("transport")}),
        "par_agent": par_agent,
    }


def _afficher_le_cout(cout: Dict, secondes: float) -> None:
    """Une ligne par période, lisible dans un terminal qu'on relit le lendemain."""
    print(f"    Coût : {cout['reussis']} appel(s) réussi(s), "
          f"{cout['en_echec']} en échec · réessais {cout['reessais_transitoires']} "
          f"transitoires / {cout['reessais_format']} format"
          + (f" · {cout['bascules_json']} bascule(s) JSON" if cout["bascules_json"] else "")
          + f" · {secondes:.0f}s")
    couteux = sorted(
        ((nom, b) for nom, b in cout["par_agent"].items() if b["transitoire"] or b["format"] or b["echec"]),
        key=lambda item: -(item[1]["transitoire"] + item[1]["format"] + item[1]["echec"]),
    )
    for nom, bloc in couteux[:5]:
        print(f"        {nom} : {bloc['ok']} ok, {bloc['echec']} échec, "
              f"{bloc['transitoire']} réessai(s) transitoire(s), {bloc['format']} de format")


# =============================================================================
# Boucle de collecte
# =============================================================================

# Nombre d'échecs de période CONSÉCUTIFS tolérés avant d'arrêter la session.
#
# Une période peut échouer seule — un spécialiste que le modèle n'arrive pas à
# faire parler ce jour-là. Trois d'affilée ne sont plus une malchance : réseau
# coupé, clé invalide, palier changé chez le fournisseur. Continuer brûlerait
# le quota restant sur un mur, et c'est précisément ce qu'on veut éviter.
ECHECS_CONSECUTIFS_TOLERES = 3


def collecter(max_periodes: Optional[int] = None, dry_run: bool = False,
              chemin: Optional[str] = None) -> Dict:
    """Collecte ce que le quota permet, en reprenant où la dernière session
    s'est arrêtée.

    `chemin` est un paramètre pour la même raison que dans `statut` : exercer
    la reprise exige un fichier de campagne, et en fabriquer un à la racine du
    dépôt — même le temps d'un test — reviendrait à inventer le jeu de données
    central du projet, qu'un commit malheureux figerait ensuite.
    """
    chemin = chemin or OUTPUT_FILE
    grille = charger_grille()
    deja = charger_deja_collecte(chemin)

    # Reprise : une période déjà sur disque mais collectée avant le stockage
    # des entrées du modèle est refaite. C'est du quota dépensé deux fois, et
    # c'est le bon échange — la garder condamnerait TOUTE la campagne à ne
    # s'analyser qu'avec les trois API de marché disponibles.
    a_refaire = {d: m for d, p in deja.items() if (m := motif_de_recollecte(p))}
    for date in a_refaire:
        del deja[date]

    restantes = [g for g in grille if g["rebalance_date"] not in deja]

    print("=" * 78)
    print("COLLECTE DU BRAS B — chaîne multi-agents, mêmes dates que le bras A")
    print("=" * 78)
    print(f"  Grille        : {len(grille)} périodes, "
          f"{grille[0]['rebalance_date']} -> {grille[-1]['next_date']}")
    print(f"  Déjà collecté : {len(deja)}")
    if a_refaire:
        print(f"  À REFAIRE     : {len(a_refaire)} — {next(iter(a_refaire.values()))}")
    print(f"  Restantes     : {len(restantes)}")
    print(f"  Lookback      : {grille[0]['lookback_days']} j  ·  "
          f"Horizon : {grille[0]['horizon_days']} j")
    print(f"  Sortie        : {chemin}")
    print("=" * 78)

    if dry_run:
        print("\n[dry-run] Aucun appel de modèle. Périodes qui seraient collectées :")
        for g in restantes[:max_periodes] if max_periodes else restantes:
            print(f"    {g['rebalance_date']} -> {g['next_date']}")
        return {"dry_run": True, "restantes": len(restantes),
                "deja": len(deja), "grille": len(grille)}

    if not restantes:
        print("\nRien à collecter : la campagne du bras B est complète.")
        return {"collectees": 0, "total": len(deja)}

    # Import tardif : tire pandas, langchain et langgraph. En dry-run on veut
    # pouvoir afficher le plan sans payer ce chargement.
    import backend.black_litterman as bl
    from backend.agents.config import MODE_BACKTEST
    from backend.agents.llm import CALL_LOG, DailyQuotaExceeded
    from backend.agents.run_agents import run as executer_chaine

    a_faire = restantes[:max_periodes] if max_periodes else restantes
    collectees, rejetees = 0, []
    consecutifs = 0
    arret = None

    for i, g in enumerate(a_faire, 1):
        date = g["rebalance_date"]
        print(f"\n--- [{i}/{len(a_faire)}] {date} " + "-" * 50)

        # Le journal d'appels est GLOBAL et s'accumule sur toute la session :
        # on retient où il en était pour n'attribuer à cette période que les
        # appels qui sont réellement les siens.
        debut_journal = len(CALL_LOG)
        depart = time.monotonic()
        echec_periode = None

        try:
            rapport = executer_chaine(
                # MODE_BACKTEST est ce qui force Llama via ProviderPolicy.
                # Sans lui, Gemini produirait les vues et le backtest serait
                # silencieusement invalide — le pire des échecs possibles.
                mode=MODE_BACKTEST,
                as_of_date=date,
                lookback_days=g["lookback_days"],
                horizon_days=g["horizon_days"],
                # Une période à laquelle il manque un spécialiste sera rejetée
                # plus bas par `periode_exploitable` : autant ne pas payer les
                # appels restants. Réservé à la collecte, voir `run()`.
                abandon_si_un_specialiste_echoue=True,
                # `agents_report.json` est le rapport LIVE du produit — une
                # autre horloge. L'écraser 31 fois par des rapports de backtest
                # laisserait le site servir des vues d'une période passée comme
                # si c'étaient les vues courantes. La collecte n'utilise que le
                # dictionnaire renvoyé.
                rapport_sur_disque=False,
            )
        except DailyQuotaExceeded as exc:
            # LE seul motif d'arrêt de session. Attendre quelques secondes n'y
            # change rien : la fenêtre est journalière. Tout ce qui précède est
            # déjà sur disque, relancer demain reprend ici.
            arret = f"quota journalier épuisé — {str(exc)[:160]}"
            print(f"    ARRÊT DE SESSION : {arret}")
            break
        except Exception as exc:  # noqa: BLE001
            # Échec PROPRE À CETTE PÉRIODE. On passe à la suivante.
            #
            # L'ancienne version faisait `break` ici, et c'était le défaut :
            # une seule période fautive arrêtait la session, et comme la
            # reprise repart de la première période manquante, elle butait le
            # lendemain sur exactement la même — un mur permanent, franchi
            # seulement en éditant le code. Les 30 autres périodes n'y sont
            # pour rien.
            echec_periode = f"{type(exc).__name__} — {str(exc)[:200]}"
            print(f"    ÉCHEC DE PÉRIODE : {echec_periode}")

        secondes = time.monotonic() - depart
        cout = resumer_le_cout(CALL_LOG[debut_journal:])
        _afficher_le_cout(cout, secondes)

        if echec_periode is None:
            periode = extraire_periode(rapport, g)
            motif = periode_exploitable(periode, bl.TICKERS)
        else:
            periode, motif = None, echec_periode

        if motif:
            print(f"    REJETÉE : {motif}")
            rejetees.append({"date": date, "motif": motif, "cout": cout})
            consecutifs += 1
            if consecutifs >= ECHECS_CONSECUTIFS_TOLERES:
                arret = (f"{consecutifs} périodes en échec d'affilée — ce n'est plus "
                         "de la malchance. Vérifier le réseau, la clé Groq et le palier "
                         "avant de relancer.")
                print(f"\n    ARRÊT DE SESSION : {arret}")
                break
            if i < len(a_faire):
                time.sleep(PAUSE_ENTRE_PERIODES_S)
            continue

        consecutifs = 0
        # Le coût part sur le disque avec la période. Une campagne qui dit ce
        # qu'elle a coûté permet de répondre à « combien pour la refaire ? »
        # sans relancer quoi que ce soit — le même réflexe que stocker les
        # entrées du modèle à côté de ses sorties.
        periode["cout_de_collecte"] = cout
        deja[date] = periode
        enregistrer(deja, chemin)
        collectees += 1
        print(f"    OK — poids {({t: round(w, 3) for t, w in periode['weights'].items()})}")
        print(f"    {len(deja)}/{len(grille)} périodes au total.")

        if i < len(a_faire):
            time.sleep(PAUSE_ENTRE_PERIODES_S)

    total_appels = resumer_le_cout(CALL_LOG)
    print("\n" + "=" * 78)
    print(f"  Collectées cette session : {collectees}")
    print(f"  Total                    : {len(deja)}/{len(grille)}")
    print(f"  Appels de modèle         : {total_appels['reussis']} réussis, "
          f"{total_appels['en_echec']} en échec · réessais "
          f"{total_appels['reessais_transitoires']} transitoires / "
          f"{total_appels['reessais_format']} format")
    if rejetees:
        print(f"  Rejetées                 : {len(rejetees)}")
        for r in rejetees:
            print(f"      {r['date']} : {r['motif'][:120]}")
        print("\n  Ces périodes ne sont PAS marquées perdues : la reprise les "
              "retentera.\n  Une campagne qui s'auto-amputerait de ses échecs "
              "produirait un trou\n  invisible — exactement le défaut que ce "
              "projet a déjà payé une fois.")
    if arret:
        print(f"\n  Session arrêtée : {arret}")
        print("  Relancer :  python3 -m backend.collect_agents_campaign")
    if len(deja) == len(grille):
        _annoncer_la_suite(chemin)
    print("=" * 78)
    return {"collectees": collectees, "total": len(deja), "rejetees": rejetees,
            "arret": arret, "cout": total_appels}



def _est_suivi_par_git(chemin: str = OUTPUT_FILE) -> Optional[bool]:
    """Le fichier est-il dans le dépôt ? `None` si git ne répond pas.

    **Ce n'est pas une coquetterie.** Ce fichier a longtemps été exclu par
    `.gitignore`, pour qu'une collecte à moitié faite ne parte pas dans le
    dépôt — et un tel ignore ne se lève pas tout seul quand la collecte se
    termine. Un `git add -A` passe alors dessus SANS RIEN DIRE, le commit part
    sans lui, et le relecteur ne voit jamais le résultat. C'est exactement ce
    qui s'est produit : plusieurs jours de quota Groq restés sur une seule
    machine.

    **Le chemin est interrogé EN ENTIER, et ce détail a compté.** La première
    version ne gardait que `os.path.basename(chemin)` et le cherchait depuis
    `PROJECT_DIR` : une fois le vrai fichier indexé, n'importe quel chemin
    temporaire portant le même nom était déclaré « suivi ». La fonction
    répondait donc juste tant que la campagne n'existait pas, et faux ensuite
    — le seul moment où on la consulte.
    """
    import subprocess
    chemin = os.path.abspath(chemin)
    dossier = os.path.dirname(chemin)
    if not os.path.isdir(dossier):
        return False
    try:
        suivi = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", chemin],
            cwd=dossier, capture_output=True, timeout=10,
        )
        return suivi.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return None


def _annoncer_la_suite(chemin: Optional[str] = None) -> None:
    """Ce qu'il reste à faire quand la campagne est complète, en commandes."""
    chemin = chemin or OUTPUT_FILE
    nom = os.path.basename(chemin)
    suivi = _est_suivi_par_git(chemin)

    print("\n  Campagne du bras C COMPLÈTE.")
    if suivi is False:
        print("\n  ⚠  CE FICHIER EST IGNORÉ PAR GIT ET NE PARTIRA PAS TOUT SEUL.")
        print("     `git add -A` passera dessus sans rien dire. Il faut forcer :")
        print(f"\n       git add -f {nom}")
    print("\n  Puis, dans cet ordre :")
    print("\n       python3 -m backend.ablation_agents      # A / B / B' / C / D, hors ligne")
    print("       python3 -m unittest discover -s tests")
    print(f"       git add -f {nom} ablation_agents.json")
    print("       git commit -m \"Campagne du bras C : les cinq bras\"")
    print("       git push")
    print("\n  L'ablation tourne SANS RÉSEAU : capitalisations, volatilités et")
    print("  covariance sont stockées période par période dans ce fichier.")



# =============================================================================
# Dry-run de second niveau — rejouer ce qui est DÉJÀ sur le disque
# =============================================================================

# Écart de poids toléré entre l'allocation stockée et son rejeu hors ligne.
#
# Zéro serait une exigence fausse : `clean_weights` arrondit à 1e-5, et
# l'optimiseur passe par un solveur dont la dernière décimale n'est pas
# reproductible au bit près d'une version de scipy à l'autre. 1e-3 (un dixième
# de point de portefeuille) est très en dessous de tout ce qui changerait une
# conclusion, et très au-dessus du bruit numérique.
TOLERANCE_REJEU = 1e-3


def verifier(chemin: Optional[str] = None) -> Dict:
    """Le second niveau de dry-run : les périodes acquises sont-elles VRAIES ?

    Le premier niveau (`--dry-run`) dit ce qui SERAIT collecté. Il ne dit rien
    de ce qui l'a déjà été, et c'est pourtant là qu'est le risque coûteux :
    une campagne de trois jours dont on découvre à la fin qu'elle n'est pas
    rejouable hors ligne est à refaire entièrement.

    Ce niveau-ci recalcule donc, période par période et **sans le moindre
    accès réseau**, l'allocation à partir des seules entrées stockées
    (capitalisations, covariance, aversion au risque, vues, confiances), puis
    la confronte à l'allocation enregistrée. Un écart signifie que le fichier
    ne suffit pas à reproduire ses propres chiffres — le pire état possible,
    parce qu'il ne se voit pas.

    Il vérifie aussi le point que le relecteur a demandé explicitement : que
    la reprise ne recollecte JAMAIS une période déjà complète.
    """
    chemin = chemin or OUTPUT_FILE
    grille = charger_grille()
    deja = charger_deja_collecte(chemin)

    print("=" * 78)
    print("VÉRIFICATION HORS LIGNE — ce qui est déjà sur le disque")
    print("=" * 78)
    print(f"  Fichier  : {chemin}")
    print(f"  Périodes : {len(deja)}/{len(grille)}")

    if not deja:
        print("\n  Rien à vérifier : la campagne n'a pas encore commencé ici.")
        print("=" * 78)
        return {"periodes": 0, "saines": 0, "a_refaire": [], "rejouees": 0,
                "ecart_max": None, "divergentes": []}

    # Import tardif : pandas, numpy et pypfopt. Le premier niveau de dry-run
    # doit rester instantané, donc ce chargement n'a pas sa place plus haut.
    import backend.black_litterman as bl
    from backend.ablation_agents import entrees_du_modele
    from backend.market_cap_sensitivity import allocation_pour

    tickers = list(bl.TICKERS)
    a_refaire, divergentes = [], []
    rejouees, ecart_max = 0, 0.0

    for date in sorted(deja):
        periode = deja[date]
        motif = motif_de_recollecte(periode)
        if motif:
            a_refaire.append({"date": date, "motif": motif})
            continue
        try:
            caps, cov, delta = entrees_du_modele(periode, tickers)
            rejoue = allocation_pour(
                caps, cov,
                {t: float(periode["ai_views"][t]) for t in tickers},
                {t: float(periode["ai_confidences"][t]) for t in tickers},
                delta,
            )
        except Exception as exc:  # noqa: BLE001 — on veut le motif, pas la trace
            divergentes.append({"date": date, "motif": f"rejeu impossible : {exc}"})
            continue

        stocke = periode.get("weights") or {}
        ecart = max(abs(float(stocke.get(t, 0.0)) - float(rejoue.get(t, 0.0)))
                    for t in tickers)
        ecart_max = max(ecart_max, ecart)
        rejouees += 1
        if ecart > TOLERANCE_REJEU:
            divergentes.append({"date": date, "motif": f"écart de poids {ecart:.2e}"})

    # La garantie que le relecteur a demandé de vérifier, et elle se teste
    # exactement comme la collecte la calcule — pas sur une reformulation.
    saines = {d: p for d, p in deja.items() if not motif_de_recollecte(p)}
    replanifiees = [g["rebalance_date"] for g in grille
                    if g["rebalance_date"] not in saines]
    recollectees_a_tort = sorted(set(replanifiees) & set(saines))

    print(f"\n  Rejouables hors ligne : {len(saines)}/{len(deja)}")
    print(f"  Effectivement rejouées: {rejouees}"
          + (f"  ·  écart de poids max {ecart_max:.2e}" if rejouees else ""))
    if a_refaire:
        print(f"\n  À REFAIRE ({len(a_refaire)}) — la reprise les replanifiera :")
        for item in a_refaire[:10]:
            print(f"      {item['date']} : {item['motif'][:100]}")
    if divergentes:
        print(f"\n  ⚠  DIVERGENTES ({len(divergentes)}) — le fichier ne reproduit "
              "plus ses propres chiffres :")
        for item in divergentes[:10]:
            print(f"      {item['date']} : {item['motif']}")
    if recollectees_a_tort:
        print(f"\n  ⚠  {len(recollectees_a_tort)} période(s) SAINE(S) seraient "
              "recollectées — du quota jeté :")
        for date in recollectees_a_tort[:10]:
            print(f"      {date}")
    elif saines:
        print(f"\n  Reprise : {len(grille) - len(saines)} période(s) à collecter, "
              f"et aucune des {len(saines)} déjà saines n'y figure.")

    if not a_refaire and not divergentes and rejouees == len(deja):
        print("\n  Tout ce qui est acquis se rejoue hors ligne. Rien à recollecter.")
    print("=" * 78)
    return {"periodes": len(deja), "saines": len(saines), "a_refaire": a_refaire,
            "rejouees": rejouees, "ecart_max": ecart_max if rejouees else None,
            "divergentes": divergentes,
            "recollectees_a_tort": recollectees_a_tort}


def statut(chemin: Optional[str] = None) -> Dict:
    """Où en est la campagne — sans pandas, sans langchain, sans réseau.

    Répond à la seule question que se pose quelqu'un qui revient à son
    terminal après plusieurs jours : « est-ce fini, et est-ce que c'est
    dans le dépôt ? »

    `chemin` est un paramètre et non une constante lue au vol, parce que
    tester le cas « campagne complète » exige un fichier complet — et
    fabriquer un `agents_campaign_progress.json` à la racine, même une
    seconde, reviendrait à inventer le jeu de données central du projet.
    """
    chemin = chemin or OUTPUT_FILE
    grille = charger_grille()
    deja = charger_deja_collecte(chemin)
    complete = len(deja) >= len(grille)
    suivi = _est_suivi_par_git(chemin)

    print("=" * 78)
    print("STATUT DE LA CAMPAGNE — bras C (chaîne multi-agents)")
    print("=" * 78)
    print(f"  Fichier   : {chemin}")
    print(f"  Périodes  : {len(deja)}/{len(grille)}")
    if not deja:
        print("  État      : jamais lancée sur cette machine.")
    elif complete:
        print("  État      : COMPLÈTE.")
    else:
        manquantes = [g["rebalance_date"] for g in grille
                      if g["rebalance_date"] not in deja]
        print(f"  État      : incomplète — {len(manquantes)} période(s) restantes.")
        print(f"  Prochaine : {manquantes[0]}")
    print(f"  Dans git  : {'oui' if suivi else 'NON' if suivi is False else 'indéterminé'}")

    if complete and suivi is False:
        _annoncer_la_suite(chemin)
    elif complete and suivi:
        print("\n  Rien à faire : la campagne est complète et versionnée.")
    elif not complete and deja:
        print("\n  Reprendre :  python3 -m backend.collect_agents_campaign")
    print("=" * 78)
    return {"periodes": len(deja), "attendues": len(grille),
            "complete": complete, "suivi_par_git": suivi}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collecte le bras multi-agents sur les dates du backtest publié."
    )
    parser.add_argument("--max", type=int, default=None,
                        help="Nombre maximum de périodes à collecter cette session.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Niveau 1 : affiche le plan sans appeler aucun modèle.")
    parser.add_argument("--verifier", action="store_true",
                        help="Niveau 2 : rejoue hors ligne les périodes déjà "
                             "collectées et vérifie qu'elles reproduisent leurs "
                             "propres allocations.")
    parser.add_argument("--statut", action="store_true",
                        help="Dit où en est la campagne, et si elle est dans le dépôt.")
    args = parser.parse_args()

    try:
        if args.statut:
            statut()
            return
        if args.verifier:
            rapport = verifier()
            # Sortie non nulle quand le disque ne se rejoue pas : cette
            # commande est faite pour être lancée avant de commiter trois jours
            # de quota, et un enchaînement `&&` doit s'arrêter là.
            if rapport["divergentes"] or rapport.get("recollectees_a_tort"):
                raise SystemExit(2)
            return
        collecter(max_periodes=args.max, dry_run=args.dry_run)
    except GrilleIndisponible as exc:
        print(f"\nERREUR : {exc}\n", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
