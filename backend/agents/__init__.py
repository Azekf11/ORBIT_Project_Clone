"""
Système multi-agents de gestion de portefeuille crypto.

Lire agents/README.md en premier : il explique qui fait quoi, dans quel
ordre, et surtout POURQUOI l'architecture est faite ainsi.

Lancement :
    python -m agents.run_agents               # analyse d'aujourd'hui
    python -m agents.run_agents --mode backtest --date 2025-06-01
"""

# Contrôle d'environnement AVANT tout import tiers du paquet. `.config`
# importe dotenv, les agents importent pandas et langgraph : lancé avec un
# interpréteur qui n'est pas celui du venv, le premier import cassait avec un
# message qui désigne le mauvais coupable (« Unable to import required
# dependency dateutil », levé par pandas). Voir preflight.py pour la panne
# d'origine et le diagnostic rendu.
#
# Le bricolage de `sys.path` qui vivait ici a disparu avec le regroupement du
# code : il servait à rendre les modules de la racine importables depuis
# `agents/`, ce qu'un import relatif dans un paquet fait nativement. Il
# recalculait au passage une racine de plus — celle-là même que
# `backend/chemins.py` centralise, et que `tests/test_chemins.py` interdit
# désormais de redériver.
from .. import preflight as _preflight

_preflight.exiger(_preflight.MODULES_AGENTS)

from .config import MODE_BACKTEST, MODE_LIVE, ProviderPolicy  # noqa: E402,F401

__all__ = ["MODE_LIVE", "MODE_BACKTEST", "ProviderPolicy"]
