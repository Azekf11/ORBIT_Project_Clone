"""
================================================================================
CONFIGURATION DU SYSTEME MULTI-AGENTS — agents/config.py
================================================================================

Tout ce qui se règle sans toucher au code des agents : quels modèles, à
quelle vitesse, avec quelles limites. Et surtout LA REGLE DE SECURITE
centrale du projet, formalisée ici en code plutôt que laissée à la
vigilance humaine (voir ProviderPolicy plus bas).
"""

from __future__ import annotations

import os
from typing import Dict, List

# Charge .env depuis la RACINE du projet (le dossier parent de agents/),
# pas depuis le dossier courant : le système doit être lançable de n'importe où.
# La racine du DÉPÔT. `dirname(dirname(...))` donnait la racine tant que
# agents/ était à la racine ; depuis backend/agents/, il donne backend/.
from ..chemins import RACINE_PROJET as PROJECT_DIR
from ..chemins import charger_env

# ⚠️ Passe par `charger_env` : le `.env` est cherché à la racine du DÉPÔT,
# jamais à partir du répertoire courant. Sans ce détour, lancer un module
# depuis un sous-dossier rendrait une clé « absente » alors qu'elle est posée.
charger_env()


# ==============================================================================
# 1. LES DEUX FOURNISSEURS DE MODELE, ET POURQUOI ON EN A DEUX
# ==============================================================================
#
# Ce projet a une contrainte fondatrice : un backtest ne doit JAMAIS être
# fait avec un modèle qui "connaît déjà" la période testée, sinon il ne
# prédit pas, il se souvient. Llama 3.1 8B a une coupure de connaissances
# fin 2023 : sur une période testée en 2024+, il est réellement à l'aveugle.
# Gemini, lui, a une coupure bien plus récente : il SAIT ce qu'ont fait BTC
# et ETH en 2024 et 2025. L'utiliser pour produire des vues sur ces
# périodes invaliderait tout le backtest.
#
# D'où la répartition :
#   - Llama/Groq  : le seul autorisé à produire des VUES en mode backtest.
#   - Gemini      : autorisé partout où aucune vue sur le passé n'est
#                   produite (mode live, et tous les agents auditeurs), là
#                   où il est nettement plus capable.

PROVIDER_GROQ = "groq"
PROVIDER_GEMINI = "gemini"

# Modèle Groq : identique à celui du pipeline principal (black_litterman.py),
# pour que les vues des agents restent comparables à celles déjà collectées.
GROQ_MODEL = "llama-3.1-8b-instant"

# Modèle Gemini. Choisi après test réel sur la clé du projet (2026-07-31) :
# les modèles "Pro" (gemini-3.1-pro-preview) n'ont plus de palier gratuit et
# renvoient 429, et les 2.x sont dépréciés. gemini-3.6-flash est le modèle
# généraliste recommandé aujourd'hui pour des agents, disponible en gratuit,
# et il a répondu correctement en test. A changer ici si la clé passe un
# jour sur un palier payant.
GEMINI_MODEL = "gemini-3.6-flash"

# ATTENTION, changement d'API à connaître (annoncé le 21/07/2026) : sur les
# modèles Gemini 3.x, les paramètres d'échantillonnage (temperature, top_p,
# top_k) sont IGNORES — la librairie émet même un avertissement explicite.
# Conséquence directe pour ce projet : on ne peut plus PILOTER la dispersion
# des réponses en montant la température, comme on le fait sur Groq.
#
# La bonne nouvelle, vérifiée en test réel : la dispersion existe quand même
# (4 appels identiques sur gemini-3.6-flash ont donné 3.5 / 3.8 / 3.5 / 3.5,
# soit un écart-type de 0.15). L'échantillonnage interne du modèle n'est pas
# déterministe. La mesure de confiance par dispersion reste donc valable —
# simplement, sur Gemini, la dispersion est celle que le modèle veut bien
# produire, alors que sur Groq c'est nous qui la réglons via la température.
# C'est une différence à assumer et à mentionner dans un rapport, pas un
# détail d'implémentation.
GEMINI_IGNORES_TEMPERATURE = True

# --- Répartition des modèles entre agents -------------------------------
#
# Le palier gratuit de l'API Gemini limite à 20 REQUETES PAR JOUR ET PAR
# MODELE (quota "GenerateRequestsPerDayPerProjectPerModel-FreeTier", relevé
# en test réel le 2026-07-31). Une chaîne complète d'agents fait une
# vingtaine d'appels : tout envoyer sur un seul modèle épuise le quota au
# milieu du premier run — c'est exactement ce qui s'est produit au premier
# essai.
#
# Comme le quota est compté PAR MODELE, on donne à chaque agent le sien.
# Ce n'est pas qu'un contournement de quota : faire travailler des modèles
# différents sur des questions différentes est un vrai motif multi-agents
# (une flotte hétérogène est moins sujette au biais commun d'un modèle
# unique). Le modèle le plus capable est réservé aux deux rôles les plus
# structurants : l'analyste de BTC (l'actif qui donne le ton) et l'agent
# mère (qui arbitre tout le monde).
#
# Répartition calculée pour N_SAMPLES_PER_ASSET = 3 : au maximum 5 appels
# par modèle, soit un quart du quota journalier, ce qui laisse de la marge
# pour les réessais.
MODEL_BY_AGENT: Dict[str, str] = {
    "agent_macro":          "gemini-3.5-flash",
    "agent_BTC-USD":        "gemini-3.6-flash",
    "agent_ETH-USD":        "gemini-3.5-flash",
    "agent_SOL-USD":        "gemini-3.5-flash-lite",
    "agent_XRP-USD":        "gemini-3.1-flash-lite",
    "agent_USDT-USD":       "gemini-3-flash-preview",
    "agent_mere":           "gemini-3.6-flash",
    "auditeur_donnees":     "gemini-3.1-flash-lite",
    "auditeur_calculs":     "gemini-3.5-flash",
    "analyste_resultats":   "gemini-3-flash-preview",
}

# Ordre de repli quand le modèle attitré d'un agent est épuisé pour la
# journée. On essaie les autres modèles encore disponibles avant
# d'abandonner : perdre un agent entier parce qu'un seul modèle est à sec
# serait absurde alors que trois autres attendent.
GEMINI_FALLBACK_CHAIN: List[str] = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
]


def gemini_model_for(agent_name: str) -> str:
    """Modèle attitré d'un agent, ou le modèle par défaut s'il n'est pas listé."""
    return MODEL_BY_AGENT.get(agent_name, GEMINI_MODEL)


# ==============================================================================
# 2. LA REGLE DE SECURITE, EN CODE
# ==============================================================================

MODE_LIVE = "live"          # on analyse aujourd'hui : le futur est inconnu de tous
MODE_BACKTEST = "backtest"  # on rejoue une date passée : risque de fuite du futur


class FutureLeakError(RuntimeError):
    """
    Levée quand un agent tente d'utiliser un modèle à coupure récente pour
    produire une vue sur une période passée. C'est un garde-fou volontaire :
    plutôt que de produire un backtest silencieusement invalide (le pire
    résultat possible pour ce projet), le système refuse de tourner.
    """


class ProviderPolicy:
    """
    Décide QUEL modèle a le droit de répondre, selon le mode et le rôle de
    l'agent. Un seul endroit à lire pour comprendre la règle, et un seul
    endroit à modifier si elle évolue.

    produces_views=True  -> l'agent énonce une opinion sur les rendements
                            futurs, qui finira dans l'allocation. Sensible.
    produces_views=False -> l'agent vérifie, contrôle ou raconte. Il ne peut
                            pas modifier une vue, donc aucun risque de fuite.
    """

    def __init__(self, mode: str):
        if mode not in (MODE_LIVE, MODE_BACKTEST):
            raise ValueError(f"Mode inconnu : {mode!r} (attendu {MODE_LIVE!r} ou {MODE_BACKTEST!r}).")
        self.mode = mode

    def provider_for(self, *, produces_views: bool) -> str:
        if not produces_views:
            # Auditeurs et narrateurs : Gemini, plus capable, sans risque.
            return PROVIDER_GEMINI
        if self.mode == MODE_BACKTEST:
            # Vues sur une période passée : Llama uniquement.
            return PROVIDER_GROQ
        # Mode live : le futur n'est connu de personne, Gemini est le meilleur choix.
        return PROVIDER_GEMINI

    def assert_allowed(self, provider: str, *, produces_views: bool) -> None:
        expected = self.provider_for(produces_views=produces_views)
        if provider != expected:
            raise FutureLeakError(
                f"Fournisseur {provider!r} refusé pour un agent "
                f"{'produisant des vues' if produces_views else 'auditeur'} en mode "
                f"{self.mode!r} : seul {expected!r} est autorisé ici. "
                "Voir agents/config.py, section 'REGLE DE SECURITE'."
            )


# ==============================================================================
# 3. CADENCE ET ROBUSTESSE DES APPELS
# ==============================================================================

# Espacement minimum entre deux appels au MEME fournisseur. Le palier
# gratuit de l'API Gemini est limité en requêtes par minute ; comme pour
# Kraken et Groq ailleurs dans ce projet, on préfère ralentir nous-mêmes
# plutôt que de taper la limite et d'attendre bien plus longtemps ensuite.
MIN_SECONDS_BETWEEN_CALLS: Dict[str, float] = {
    PROVIDER_GEMINI: 4.0,
    # Relevé de 1,0 à 2,0 s après l'échec de la première période du bras B :
    # la limite de Groq est en tokens PAR MINUTE, et chaque prompt d'agent
    # d'actif transporte 180 jours de marché. Le surcoût est d'environ
    # 15 secondes par période — huit minutes sur toute la campagne, contre
    # une campagne qui n'aboutit pas.
    PROVIDER_GROQ: 2.0,
}

# Nombre d'agents producteurs de vues autorisés à appeler le modèle EN MÊME
# TEMPS, par fournisseur.
#
# Ce n'est PAS un doublon du throttle ci-dessus, et la distinction a coûté une
# campagne. `_throttle` espace les DÉPARTS ; il laisse cinq requêtes se
# chevaucher en vol. Or la limite de Groq porte sur les tokens consommés dans
# la minute : cinq prompts chargés partis à une seconde d'intervalle la font
# sauter d'un coup, les 429 en cascade épuisent les réessais, et la période
# meurt avec 0 échantillon sur 3.
#
# Le bras A ne rencontrait pas ce mur parce qu'il est strictement séquentiel
# (`for i in range(n_samples)` dans `ai_analyst_node`) : jamais plus d'une
# requête en vol, sur 31 périodes.
#
# Gemini garde le parallélisme : sa contrainte est un quota JOURNALIER par
# modèle, pas un débit par minute, et son throttle est déjà à 4 s.
MAX_CONCURRENT_AGENTS: Dict[str, int] = {
    PROVIDER_GEMINI: 5,
    PROVIDER_GROQ: 1,
}

# --- Deux budgets de réessai, parce que les échecs n'ont pas la même nature ---
#
# Un budget unique traitait pareillement deux situations opposées, et c'était
# le vrai gaspillage :
#
#   · échec TRANSITOIRE — 429 / limite par minute, timeout, connexion coupée,
#     serveur en difficulté. L'appel était bon, le moment ne l'était pas :
#     attendre a de vraies chances de suffire, et abandonner jette un
#     échantillon qui aurait abouti.
#
#   · format invalide, réponse vide — le modèle a répondu, mal. Rien
#     n'attend : soit la génération suivante passe (c'est stochastique), soit
#     le modèle ne sait pas produire cette forme et huit tentatives donneront
#     huit fois le même refus. Constaté sur `AssetView` : six sur six.
#
# D'où deux plafonds séparés. Le second est bas exprès — c'est là que partait
# le quota. Mesure du pire cas sur un actif du bras B (3 échantillons) :
# 3 × 8 = 24 tentatives possibles avant, 3 × 3 = 9 maintenant, et la bascule
# en mode JSON (qui, elle, CHANGE quelque chose) reste gratuite.
MAX_ATTEMPTS_TRANSIENT = 8
MAX_ATTEMPTS_FORMAT = 3

# Conservé sous son ancien nom : c'est le plafond total de tentatives pour un
# appel, et plusieurs modules le lisent pour composer leurs messages. Il ne
# décide plus rien tout seul — ce sont les deux budgets ci-dessus qui arrêtent
# la boucle — mais il reste la borne dure qui empêche un classement d'erreur
# inattendu de tourner sans fin.
MAX_ATTEMPTS_PER_CALL = MAX_ATTEMPTS_TRANSIENT + MAX_ATTEMPTS_FORMAT

BACKOFF_BASE_SECONDS = 4.0
BACKOFF_MAX_SECONDS = 60.0

# Délai après une erreur qui n'est PAS un souci de débit (format mal formé,
# réseau). Court exprès : le modèle repasse souvent du premier coup avec une
# génération différente, et attendre n'y change rien. Constante plutôt que
# valeur en dur pour que le filet puisse l'annuler.
RETRY_FORMAT_SECONDS = 2.0


# ==============================================================================
# 4. ECHANTILLONNAGE DES VUES (principe conservé du pipeline principal)
# ==============================================================================
#
# La confiance d'une vue n'est JAMAIS une auto-évaluation du modèle ("je
# suis sûr à 80%") : elle est mesurée sur la DISPERSION de N réponses à la
# même question. Peu de dispersion = le modèle est stable = confiance
# haute. C'est la méthode du papier LLM-BLM, et elle impose une température
# non nulle (à température 0, les N réponses sont identiques et la
# dispersion est artificiellement nulle).

# 3 échantillons : le minimum pour qu'un écart-type ait un sens, choisi
# sous la contrainte des 20 requêtes/jour/modèle du palier gratuit Gemini
# (voir MODEL_BY_AGENT). Sur Groq, où le quota se compte en tokens et non
# en requêtes, on peut monter sans problème — d'où les 10 échantillons du
# pipeline principal.
N_SAMPLES_PER_ASSET = 3
SAMPLING_TEMPERATURE = 0.7

# En dessous de deux échantillons, `statistics.stdev` n'a pas de valeur : il
# n'y a pas de dispersion à mesurer, donc pas de confiance honnête à produire.
#
# Cette constante est le SEUIL, et elle est nommée pour une raison précise :
# elle sert deux fois, à deux endroits qui doivent rester d'accord — le refus
# après la boucle d'échantillonnage, et l'abandon anticipé dès que le seuil
# devient inatteignable. Deux littéraux `2` finiraient par diverger, et la
# divergence coûterait soit des appels inutiles, soit une vue fabriquée sur un
# seul échantillon.
MIN_SAMPLES_FOR_DISPERSION = 2

# Température des agents auditeurs : eux doivent être stables et
# reproductibles, aucune dispersion à mesurer, donc 0.
AUDIT_TEMPERATURE = 0.0

# Même conversion dispersion -> confiance [0,1] que le pipeline principal
# (black_litterman.LLM_CONFIDENCE_SCALE), pour que les deux chaînes restent
# directement comparables.
CONFIDENCE_SCALE = 5.0

# Le plafond de confiance est IMPORTÉ, pas recopié. En faire une seconde
# constante ici rouvrirait exactement le défaut que la ligne du dessus
# documente : deux nombres censés être égaux, qui divergent au premier
# ajustement — et le bras B et le bras C cesseraient d'être comparables sans
# qu'aucun test ne bronche. Le sens de la dépendance est sûr : `agents`
# importe `noyau`, jamais l'inverse (test_perimetre_backtest l'épingle).
from ..noyau.config import CONFIANCE_MAX  # noqa: E402,F401

# ==============================================================================
# 5. PERSONAS DES AGENTS DE MARCHE
# ==============================================================================
#
# Un agent par actif, chacun avec une spécialité réelle : ce qui fait bouger
# BTC (macro, liquidité) n'est pas ce qui fait bouger XRP (juridique) ni
# USDT (mécanique de peg). Donner à chaque agent le bon angle d'analyse est
# tout l'intérêt d'avoir plusieurs agents plutôt qu'un seul prompt global.

ASSET_PERSONAS: Dict[str, Dict[str, str]] = {
    "BTC-USD": {
        "nom": "Agent BTC",
        "specialite": "Bitcoin comme actif macro",
        "angle": (
            "Tu raisonnes en macro : liquidité globale, taux directeurs, appétit pour le "
            "risque, flux institutionnels, cycles de halving, dominance de BTC sur le reste "
            "du marché. Bitcoin est l'actif de référence : il donne souvent le ton au reste "
            "du portefeuille."
        ),
    },
    "ETH-USD": {
        "nom": "Agent ETH",
        "specialite": "Ethereum comme plateforme applicative",
        "angle": (
            "Tu raisonnes en écosystème : activité on-chain, frais de réseau, dynamique des "
            "L2, offre en staking, position d'ETH par rapport à BTC (le ratio ETH/BTC est "
            "un indicateur d'appétit pour le risque à l'intérieur de la crypto)."
        ),
    },
    "SOL-USD": {
        "nom": "Agent SOL",
        "specialite": "Solana, actif à bêta élevé",
        "angle": (
            "Tu raisonnes en haut-bêta : SOL amplifie les mouvements du marché à la hausse "
            "comme à la baisse. Tu regardes le momentum, la fiabilité du réseau, l'activité "
            "des applications, et tu sais que sa volatilité est structurellement supérieure "
            "à celle de BTC — une vue prudente sur SOL n'est pas un manque de conviction, "
            "c'est de la lucidité."
        ),
    },
    "XRP-USD": {
        "nom": "Agent XRP",
        "specialite": "XRP, actif dirigé par le réglementaire",
        "angle": (
            "Tu raisonnes en juridique et adoption : XRP réagit historiquement plus aux "
            "décisions réglementaires et aux partenariats de paiement qu'aux indicateurs "
            "techniques. Ses mouvements sont souvent brutaux et discontinus, avec de longues "
            "phases plates entre deux catalyseurs."
        ),
    },
    "USDT-USD": {
        "nom": "Agent USDT",
        "specialite": "Tether, stabilité du peg",
        "angle": (
            "Tu surveilles un stablecoin indexé sur le dollar. Sa valeur reste normalement "
            "dans une bande très étroite autour de 1.00 USD ; un écart de quelques dixièmes "
            "de pourcent est déjà un évènement (crise SVB de mars 2023 : ~0.997). Ta vue "
            "doit refléter cette mécanique, jamais un mouvement de type crypto volatile. "
            "Un rendement attendu de quelques points de base est la réponse normale."
        ),
    },
}


# ==============================================================================
# 6. SORTIES
# ==============================================================================

# Rapport complet de la chaîne de décision, consommé par l'API (api.py),
# le dashboard web et l'app iOS.
AGENTS_REPORT_FILE = os.path.join(PROJECT_DIR, "agents_report.json")
