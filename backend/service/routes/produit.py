"""La couche produit : profils, risque, et la seule route qui sort des euros.

Aucune exécution d'ordre n'est déclenchée ici ni ailleurs. Il n'existe aucun
chemin de code vers un courtier dans ce dépôt — ce n'est pas une politique
d'affichage, c'est une propriété du code.
"""

import json
import os

from fastapi import APIRouter, Query

from .. import etat, fichiers, messages
from ..modeles import CorpsRecommandation
from ..reponses import (
    ReponseJSON,
    erreur,
    erreur_actionnable,
    journaliser_panne,
)

router = APIRouter(prefix="/api", tags=["produit"])


@router.get("/profiles", summary="Ce que « modéré » borne réellement")
def profils():
    """Les bornes chiffrées de chaque profil — LA réponse à « modéré, ça veut dire quoi ? ».

    Servies depuis `risk_guard.PROFILS`, la seule déclaration : recopier ces
    nombres dans une interface, c'est garantir qu'un futur ajustement d'une
    borne fera mentir l'écran qui l'affiche. Les clients doivent lire cette
    route, pas leurs propres constantes.

    Une précision que les chiffres seuls ne portent pas : ces bornes sont des
    CHOIX du projet, pas des standards de l'industrie — le champ `avertissement`
    le dit pour que les interfaces le disent.
    """
    import backend.risk_guard as risk_guard
    from backend.contraintes import minimum_dactifs
    from backend.noyau.config import TICKERS

    sortie = {}
    for nom, limites in risk_guard.PROFILS.items():
        # ⚠️ Le minimum d'actifs est SERVI, jamais laissé à recalculer.
        # L'écran des préférences le recomputait avec `ceil(1 / plafond_max)`
        # — la formule que `contraintes.py` documente comme fausse — parce que
        # cette route ne servait que le plafond des actifs RISQUÉS, sans celui
        # du refuge : le navigateur n'avait littéralement pas de quoi calculer
        # juste. Les deux résultats coïncident sur les profils du jour ; la
        # divergence n'attend qu'un ajustement de borne, et elle serait muette.
        plafonds = {
            t: (limites.part_stablecoin_max if t.startswith("USDT")
                else limites.poids_max_par_actif)
            for t in TICKERS
        }
        sortie[nom] = {
            "poids_max_par_actif_risque": limites.poids_max_par_actif,
            "actifs_minimum": minimum_dactifs(plafonds),
            "nombre_effectif_actifs_min": limites.nombre_effectif_actifs_min,
            "part_stablecoin_min": limites.part_stablecoin_min,
            "part_stablecoin_max": limites.part_stablecoin_max,
            "volatilite_annualisee_max": limites.volatilite_annualisee_max,
            "cvar_95_horizon_max": limites.cvar_95_horizon_max,
            "perte_max_scenario": limites.perte_max_scenario,
        }
    return ReponseJSON({
        "profils": sortie,
        "avertissement": (
            "These bounds are choices made by this project, not industry "
            "standards. They are applied by a deterministic risk guard AFTER "
            "the optimiser, and every correction is logged with its reason."
        ),
    })


@router.get("/risk", summary="Risque de l'allocation courante, et verdict du garde-fou")
def risque(
    profil: str = Query(
        "modere",
        description="Identifiant d'un profil de `risk_guard.PROFILS`."),
):
    """Contrairement aux routes d'analyses, celle-ci CALCULE.

    Le risque dépend d'un historique de prix, qu'aucun JSON du dépôt ne
    contient. Elle réutilise l'instantané de marché déjà mis en cache pour le
    recalcul de vues — donc un seul aller-retour réseau par fenêtre, pas un par
    requête.
    """
    try:
        from ... import risk_guard  # import différé : tire pandas via risk

        # La liste des profils valides n'est PAS recopiée dans un `Enum` de
        # route : `risk_guard.PROFILS` est la déclaration, et une copie
        # survivrait à l'ajout d'un profil en le rendant inatteignable par
        # l'API sans qu'aucun test ne bronche.
        if profil not in risk_guard.PROFILS:
            return erreur(
                f"Unknown profile: {profil!r}. "
                f"Expected: {', '.join(risk_guard.PROFILS)}.", 400)

        if not os.path.exists(fichiers.AGENTS_FILE):
            return erreur(messages.VUES_JAMAIS_PRODUITES, 404)
        with open(fichiers.AGENTS_FILE) as f:
            rapport_agents = json.load(f)

        allocation = rapport_agents.get("allocation")
        if not allocation:
            return erreur(
                "The agent report carries no allocation.", 409)

        prices, _caps, horizon = etat.market_snapshot()

        import backend.risk as risk

        limites = risk_guard.PROFILS[profil]
        rapport = risk.risk_report(prices, allocation, horizon_days=horizon)
        garde = risk_guard.enforce(
            allocation, limites, prices=prices, horizon_days=horizon)

        return ReponseJSON({
            "profil": profil,
            "profils_disponibles": list(risk_guard.PROFILS),
            "allocation_evaluee": allocation,
            "risque": rapport,
            "garde_fou": garde,
        })
    except Exception as exc:  # noqa: BLE001 — toute erreur doit revenir au client
        journaliser_panne(exc)
        return erreur(erreur_actionnable(exc), 500)


@router.post("/recommend", summary="Une allocation traduite en montants, pour un profil")
def recommander(corps: CorpsRecommandation):
    """Produit une recommandation adressée à un profil utilisateur.

    L'allocation vient du dernier rapport d'agents ; ce que cette route ajoute,
    c'est tout ce qui rend une allocation utilisable par quelqu'un : les bornes
    de son profil, la traduction en montants, le rapport de risque, et les
    hypothèses attachées.

    **Aucune exécution d'ordre n'est déclenchée ici ni ailleurs.**
    """
    try:
        import backend.recommendation as reco
        from backend.contraintes import (
            ContraintesImpossibles,
            ContraintesUtilisateur,
        )

        # Les préférences de l'utilisateur, validées AVANT tout calcul : une
        # borne mal formée est une faute d'appelant, et la découvrir au fond de
        # l'optimiseur produirait un 500 là où un 400 explique quoi corriger.
        try:
            contraintes = ContraintesUtilisateur.depuis_dict(
                corps.contraintes.model_dump() if corps.contraintes else None)
        except ValueError as exc:
            return erreur(str(exc), 400)

        try:
            profil = reco.UserProfile(
                capital=float(corps.capital),
                devise=corps.devise,
                profil_risque=corps.profil_risque,
                horizon_jours=int(corps.horizon_jours),
                actifs_autorises=corps.actifs_autorises,
                rebalancement_jours=int(corps.rebalancement_jours),
            )
        except (ValueError, TypeError) as exc:
            # Profil mal formé : c'est une erreur d'appelant, pas du serveur, et
            # le message doit dire quoi corriger. `UserProfile` est la
            # déclaration de ces règles — les répéter dans un modèle Pydantic
            # donnerait deux vérités sur la même contrainte.
            return erreur(str(exc), 400)

        if not os.path.exists(fichiers.AGENTS_FILE):
            return erreur(messages.VUES_JAMAIS_PRODUITES, 404)
        with open(fichiers.AGENTS_FILE) as f:
            rapport = json.load(f)
        allocation = rapport.get("allocation")
        if not allocation:
            return erreur(
                "The agent report carries no allocation.", 409)

        prices, _caps, _horizon = etat.market_snapshot()

        # La recommandation est créée MAINTENANT. Elle l'était auparavant à la
        # date de `genere_le` — celle du rapport d'agents — ce qui n'était pas
        # qu'un affichage : `_identifiant` hache `creee_le`, donc deux
        # recommandations produites des jours différents pour le même profil
        # recevaient le même identifiant, et le suivi papier ouvrait une
        # position datée d'un autre jour que ses prix.
        aujourdhui = etat.date_du_jour()
        fraicheur = etat.fraicheur_des_vues(
            rapport, aujourdhui, int(rapport.get("horizon_jours") or 30)
        )["vues"]
        debut, fin = etat.fenetre_de_calcul(rapport)

        recommandation = reco.construire(
            profil=profil,
            poids_optimiseur=allocation,
            hypotheses={
                "source_allocation": "agents_report.json",
                # Ce que la recommandation doit porter avec elle : le marché sur
                # lequel elle est calculée, et l'ÂGE des vues sur lesquelles
                # elle repose. Sans le second, une recommandation d'aujourd'hui
                # appuyée sur des vues d'il y a six semaines est indiscernable
                # d'une recommandation fraîche.
                "marche_arrete_le": fin,
                "fenetre_estimation": f"{debut} -> {fin}",
                "vues_datees_du": fraicheur.get("datees_du"),
                "age_des_vues_jours": fraicheur.get("age_jours"),
                "vues_hors_de_leur_horizon": fraicheur.get("hors_de_leur_horizon"),
                "mode": rapport.get("mode"),
                "horizon_vues_jours": rapport.get("horizon_jours"),
                "campagne_backtest": "v2 (horizon corrigé)",
                # ⚠️ **Pourquoi un actif est à ZÉRO doit pouvoir se lire.** Un
                # actif à 0 % se lit spontanément comme une ABSENCE — « le
                # système ne connaît pas ETH » — alors que c'est un RÉSULTAT :
                # il a été considéré, et l'optimiseur long-only n'a rien mis
                # dessus. La question a été posée en revue, et l'écran ne
                # pouvait pas y répondre. La vue de l'IA est l'entrée qui
                # l'explique le plus directement.
                #
                # Elle vient de `fraicheur`, qui est le lecteur UNIQUE des deux
                # générations de rapport (`ai_views` et `vues_consolidees`) —
                # en écrire un second ici rouvrirait exactement le défaut
                # silencieux constaté en production le 2026-08-10.
                "vues_utilisees": {
                    t: {
                        "vue": round(float(v), 6),
                        "confiance": round(
                            float((fraicheur.get("confiances") or {}).get(t, 0.0)), 4
                        ),
                    }
                    for t, v in (fraicheur.get("valeurs") or {}).items()
                },
                # ⚠️ L'identifiant de MOTEUR, stocké tel quel dans
                # `portfolio_versions.engine_version`. Sans lui, une allocation
                # sauvegardée ne se rejoue pas : on saurait QUOI a été montré,
                # jamais AVEC QUOI il a été calculé. Il porte la campagne ET les
                # deux paramètres que l'audit a désignés comme décisifs — τ et
                # le plafond de confiance — parce que les faire bouger change
                # les poids sans changer une ligne de ce fichier.
                "engine_version": etat.version_du_moteur(),
                "bareme_frais_tout_compris": etat.bareme_tout_compris(),
                # Sous leur forme CANONIQUE : c'est elle qui sera stockée et
                # comparée d'une version à l'autre. Toujours présente, même
                # vide — son absence et « aucune contrainte » sont deux choses
                # différentes pour qui relit une allocation six mois plus tard.
                "contraintes_utilisateur": contraintes.pour_journal(),
            },
            creee_le=aujourdhui,
            prices=prices,
            # L'horizon de détention DOIT changer un calcul (voir
            # `recommendation.projeter_lhorizon`). Le turnover moyen vient du
            # backtest publié, le barème des constantes du moteur — leurs
            # sources, jamais des copies.
            turnover_par_rebalancement=etat.turnover_moyen_publie(),
            bareme_tout_compris=etat.bareme_tout_compris(),
            # ⚠️ Ces phrases sont AFFICHÉES, pas journalisées : elles
            # remplissent « what this recommendation means » dans l'atelier
            # web, l'onglet Recommandation du dashboard, iOS et Android. Elles
            # sont donc en anglais, comme les quatre interfaces. Les messages
            # d'exception internes de ce module restent en français : ils
            # s'adressent à qui lit le code.
            explication=[
                "The views come from the agents; the allocation comes from "
                "Black-Litterman. No AI computes the weights.",
                "No order is executed: there is no code path to a broker "
                "anywhere in this project.",
            ] + ([
                f"Warning: the views date from {fraicheur.get('datees_du')}, "
                f"that is {fraicheur.get('age_jours')} days ago — past the "
                f"{rapport.get('horizon_jours')}-day horizon they announced. "
                + messages.VUES_HORS_HORIZON
            ] if fraicheur.get("hors_de_leur_horizon") else []) + ([
                "Your own limits were applied as BOUNDS on the optimiser, "
                "before the risk guard — the weights were recomputed under "
                "them, never edited afterwards."
            ] if not contraintes.est_vide() else []),
            contraintes=contraintes,
        )
        return ReponseJSON(recommandation.to_dict())
    except ContraintesImpossibles as exc:
        # ⚠️ 409 et non 400 : le corps est parfaitement VALIDE, c'est
        # l'ensemble demandé qui est vide. Et surtout on ne « répare » rien —
        # relâcher silencieusement l'une des bornes rendrait un portefeuille
        # que l'utilisateur n'a pas demandé, sous une étiquette prétendant le
        # contraire. Les conflits sont rendus un par un pour qu'il sache
        # LEQUEL retirer.
        # ⚠️ Les conflits entrent DANS `error`, et pas seulement à côté.
        #
        # `conflits` était rendu comme champ structuré… que AUCUN des quatre
        # clients ne lit — tous n'affichent que `error`. L'utilisateur voyait
        # donc « ces préférences ne peuvent pas être satisfaites » sans jamais
        # savoir LAQUELLE retirer, et concluait que ses préférences étaient
        # ignorées. Le champ structuré reste, pour qui voudra les présenter
        # une par une.
        return ReponseJSON(
            {
                # Les conflits portent déjà leur ponctuation : en rajouter
                # produisait « …limits.. » à l'écran.
                "error": "These preferences cannot all be satisfied at once. "
                         + " ".join(exc.conflits),
                "conflits": exc.conflits,
            },
            status_code=409,
        )
    except Exception as exc:  # noqa: BLE001 — toute erreur doit revenir au client
        journaliser_panne(exc)
        return erreur(erreur_actionnable(exc), 500)
