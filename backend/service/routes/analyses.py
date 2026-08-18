"""Les analyses déjà calculées, servies telles quelles.

Aucun réseau, aucun calcul, aucun appel de modèle : ces routes lisent un
fichier du dépôt et le renvoient. Elles sont donc instantanées, et c'est ce qui
fait de `/api/power` la sonde de diagnostic du projet — voir `api._qui_tient_le_port`.

**Les fichiers sont relus à CHAQUE requête**, sans cache serveur. C'est voulu :
une collecte peut les réécrire à tout moment (écriture atomique côté écrivain),
et le dashboard se rafraîchit tout seul quand elle progresse.
"""

import json
import os

from fastapi import APIRouter

from .. import fichiers
from ..reponses import ReponseJSON, servir_fichier_json

router = APIRouter(prefix="/api", tags=["analyses"])


def _servir(attribut: str, label: str):
    """Sert le fichier désigné par `fichiers.<attribut>`.

    L'indirection par NOM plutôt que par valeur n'est pas de la coquetterie :
    les tests qui simulent l'absence d'un fichier détournent l'attribut du
    module, et une valeur capturée à l'import ne le verrait jamais.
    """
    chemin = getattr(fichiers, attribut)
    commande = fichiers.COMMANDE_POUR.get(label, fichiers.COMMANDE_PAR_DEFAUT)
    return servir_fichier_json(chemin, label, commande)


@router.get("/results", summary="Les 31 périodes évaluées, neuf stratégies")
def resultats():
    """`backtest_results.json` — les chiffres publiés, gelés par principe."""
    return _servir("RESULTS_FILE", "backtest_results.json")


@router.get("/agents", summary="Le dernier passage de la chaîne d'agents")
def agents():
    """`agents_report.json` — vues, confiances, allocation, diagnostics BL.

    C'est l'horloge des VUES : datée, figée jusqu'au prochain `run_agents`.
    """
    return _servir("AGENTS_FILE", "agents_report.json")


@router.get("/calibration", summary="La confiance est-elle informative ? (non)")
def calibration():
    """`confidence_calibration.json` — un résultat NÉGATIF, servi comme les autres.

    Une fois l'ampleur de la vue neutralisée, ρ = −0,046 (p = 0,61) : la
    consistance mesurée ne prédit pas l'erreur réalisée sur ce corpus. Le
    cacher dans un fichier reviendrait à ne le montrer qu'à qui sait déjà où
    regarder.
    """
    return _servir("CALIBRATION_FILE", "confidence_calibration.json")


@router.get("/fees", summary="Le classement des neuf selon le barème")
def frais():
    """`fee_sensitivity.json` — la fenêtre où l'IA est première mesure 0,8 bp."""
    return _servir("FEES_FILE", "fee_sensitivity.json")


@router.get("/robustness", summary="Bootstrap, jackknife et régimes de marché")
def robustesse():
    """`robustness_analysis.json` — P(IA devant BTC en brut) = 50,6 %."""
    return _servir("ROBUSTNESS_FILE", "robustness_analysis.json")


@router.get("/power", summary="Ce que 31 périodes permettent de DÉTECTER")
def puissance():
    """`power_analysis.json` — elle se lit AVEC le bootstrap, jamais à sa place.

    L'un mesure l'incertitude de ce qu'on a observé, l'autre ce qu'on aurait pu
    observer. Sur les 36 duels entre les neuf stratégies, aucun n'est décidable.

    C'est aussi la route de diagnostic du projet : servie depuis un fichier,
    donc elle répond en millisecondes, ce qui permet d'identifier l'occupant du
    port 8787 sans risquer un délai d'attente.
    """
    return _servir("POWER_FILE", "power_analysis.json")


@router.get("/progress", summary="Où en est la collecte : X/31 périodes")
def progression():
    """L'état de la collecte, lu en direct dans le fichier de progression."""
    periods = []
    if os.path.exists(fichiers.PROGRESS_FILE):
        with open(fichiers.PROGRESS_FILE) as f:
            periods = json.load(f)
    dates = sorted(p["rebalance_date"] for p in periods)
    return ReponseJSON({
        "collected": len(periods),
        "planned": fichiers.N_PERIODS_PLANNED,
        "complete": len(periods) >= fichiers.N_PERIODS_PLANNED,
        "first_rebalance": dates[0] if dates else None,
        "last_rebalance": dates[-1] if dates else None,
    })
