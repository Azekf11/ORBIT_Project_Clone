#!/usr/bin/env python3
"""Supprimer son compte — et tout ce qui lui appartient, pour de bon.

## Le défaut que cette route ferme

`database-design.md` affirme que le RGPD est satisfait par la cascade
`ON DELETE CASCADE` posée sur les quatre clés étrangères. La cascade EST bien
déclarée — mais **rien ne la déclenchait jamais** : aucun écran, aucune route,
aucun chemin. Le droit à l'effacement était une propriété du schéma que le
produit ne savait pas exercer.

## Pourquoi elle passe par le SERVEUR

C'est la seule opération du SaaS qui ne peut pas se faire depuis le navigateur.
Tout le reste passe par PostgREST avec le jeton de l'utilisateur et RLS
arbitre ; supprimer une ligne d'`auth.users` exige la **clé de service**, que
GoTrue seul accepte pour cette opération — et cette clé ne doit jamais
approcher un navigateur.

## ⚠️ Les trois règles de sécurité, et aucune n'est cosmétique

1. **L'identité vient du JETON, jamais du corps.** On supprime le `sub`
   vérifié, un point. Accepter un identifiant du corps donnerait à n'importe
   quel porteur de compte le pouvoir de supprimer n'importe quel autre — la
   faille la plus banale de cette famille de routes.
2. **La confirmation se compare à l'adresse du JETON**, pas à une adresse
   fournie. Sinon la confirmation ne confirme rien : on la remplirait avec ce
   qu'on vient de taper.
3. **La clé de service ne sort pas d'ici.** Elle n'est ni journalisée, ni
   renvoyée, ni mise dans un message d'erreur.

⚠️ **Et l'opération est IRRÉVERSIBLE.** Le produit le dit avant, l'écran exige
de recopier l'adresse, et la réponse ne prétend pas qu'on peut revenir en
arrière. Un « êtes-vous sûr ? » seul ne protège de rien : on clique deux fois
aussi vite qu'une.
"""

from __future__ import annotations

import os

import requests
from fastapi import APIRouter, Depends

from ..auth import Utilisateur, utilisateur_requis
from ..modeles import CorpsSuppressionCompte
from ..reponses import ReponseJSON, erreur

router = APIRouter(prefix="/api", tags=["compte"])

# Le même plafond que les autres appels sortants du service : une suppression
# qui traîne doit rendre la main, pas bloquer un worker sur l'unique instance.
TEMPS_MAX_S = 10


def _configure() -> bool:
    return bool(os.environ.get("SUPABASE_URL")
                and os.environ.get("SUPABASE_SERVICE_KEY"))


@router.post("/account/delete")
def supprimer_le_compte(
    corps: CorpsSuppressionCompte,
    utilisateur: Utilisateur = Depends(utilisateur_requis),
):
    """Supprime le compte de l'APPELANT, et rien d'autre."""
    if not _configure():
        # 503 et non 401 : c'est le serveur qui n'est pas prêt, pas l'appelant
        # qui est mal identifié. La distinction est celle d'`auth.py`.
        return erreur(
            "Account deletion is not available on this deployment.", 503)

    # ⚠️ La confirmation se compare à l'adresse DU JETON. Comparer à une
    # adresse du corps ferait d'elle une formalité qu'on remplit avec ce qu'on
    # vient d'écrire — une confirmation qui ne confirme rien.
    attendue = (utilisateur.email or "").strip().lower()
    fournie = (corps.confirmation or "").strip().lower()
    if not attendue or fournie != attendue:
        return erreur(
            "Type the email address of this account exactly to confirm.", 400)

    base = os.environ["SUPABASE_URL"].rstrip("/")
    cle = os.environ["SUPABASE_SERVICE_KEY"]
    try:
        reponse = requests.delete(
            # ⚠️ `utilisateur.id` — le `sub` VÉRIFIÉ. Jamais un identifiant du
            # corps : ce serait donner à tout porteur de compte le pouvoir de
            # supprimer les autres.
            f"{base}/auth/v1/admin/users/{utilisateur.id}",
            headers={"apikey": cle, "Authorization": f"Bearer {cle}"},
            timeout=TEMPS_MAX_S)
    except requests.RequestException:
        # Le détail porte l'hôte et parfois la requête : il part au journal,
        # jamais dans le corps. Règle du dépôt depuis `messages.py`.
        print("[API] suppression de compte — le service d'identité n'a pas répondu")
        return erreur(
            "We could not reach the sign-in service. Nothing was deleted — "
            "try again in a moment.", 503)

    if reponse.status_code >= 400:
        print(f"[API] suppression de compte refusée — HTTP {reponse.status_code}")
        return erreur(
            "Your account could not be deleted right now. Nothing was "
            "changed — try again in a moment.", 502)

    # La cascade a fait le reste : profil, portefeuilles et versions sont
    # partis avec la ligne d'`auth.users` (quatre clés étrangères en
    # `ON DELETE CASCADE`, migration 0001).
    return ReponseJSON({
        "supprime": True,
        "message": "Your account and everything in it have been deleted.",
    })
