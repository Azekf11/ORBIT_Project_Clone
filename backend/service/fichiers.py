"""Où vivent les JSON que l'API sert — le point unique, côté service.

Même raison d'être que `backend/chemins.py`, un cran plus bas : les chemins
sont dérivés ICI et nulle part ailleurs. Une route qui recalculerait le sien
deviendrait fausse au premier déplacement de fichier, et la panne serait
SILENCIEUSE — un fichier introuvable donne un 404 « analyse absente », qui est
un état parfaitement normal du projet. On chercherait la cause dans la
collecte, pas dans un chemin.

Les tests qui simulent l'absence d'un fichier détournent l'attribut de CE
module (`service.fichiers.AGENTS_PROGRESS_FILE`), jamais sa ré-exportation
depuis `backend.api` : rebinder un nom ré-exporté ne change rien pour le code
qui lit l'original.
"""

import os

from ..chemins import RACINE_PROJET as PROJECT_DIR

DEFAULT_PORT = 8787

RESULTS_FILE = os.path.join(PROJECT_DIR, "backtest_results.json")
PROGRESS_FILE = os.path.join(PROJECT_DIR, "backtest_progress.json")
AGENTS_FILE = os.path.join(PROJECT_DIR, "agents_report.json")
AGENTS_PROGRESS_FILE = os.path.join(PROJECT_DIR, "agents_run_progress.json")

# Les analyses qui mettent le projet à l'épreuve. Elles sont servies au même
# titre que les résultats : un résultat négatif documenté vaut un résultat
# positif, et le cacher dans un fichier reviendrait à ne le montrer qu'à qui
# sait déjà où regarder.
CALIBRATION_FILE = os.path.join(PROJECT_DIR, "confidence_calibration.json")
FEES_FILE = os.path.join(PROJECT_DIR, "fee_sensitivity.json")
ROBUSTNESS_FILE = os.path.join(PROJECT_DIR, "robustness_analysis.json")
POWER_FILE = os.path.join(PROJECT_DIR, "power_analysis.json")

N_PERIODS_PLANNED = 31  # même grille que refresh_backtest_results.py

# Quel script régénère quoi — le message d'erreur doit donner la COMMANDE, pas
# seulement constater l'absence. Un 404 « fichier absent » envoie chercher un
# bug ; un 404 « lance ceci » se répare en dix secondes.
COMMANDE_POUR = {
    "confidence_calibration.json": "-m backend.confidence_calibration",
    "fee_sensitivity.json": "-m backend.fee_sensitivity",
    "robustness_analysis.json": "-m backend.robustness_analysis",
    "power_analysis.json": "-m backend.power_analysis",
    "agents_report.json": "-m backend.agents.run_agents",
    "agents_run_progress.json": "-m backend.agents.run_agents --journal",
}

COMMANDE_PAR_DEFAUT = "-m backend.refresh_backtest_results"
