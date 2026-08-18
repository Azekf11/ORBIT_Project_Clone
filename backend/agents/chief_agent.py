"""
================================================================================
AGENT MERE — agents/chief_agent.py
================================================================================

L'agent mère (le "chef d'orchestre") est le seul à voir l'ensemble du
tableau : la note macro ET les six rapports d'agents spécialisés, avec
leurs dispersions et leurs risques identifiés. Son travail n'est pas de
recalculer les vues — les spécialistes ont déjà fait ce travail avec des
données que lui n'a pas vues en détail — mais d'ARBITRER :

  - repérer les contradictions (un agent très haussier alors que le régime
    macro est risk-off, deux actifs très corrélés avec des vues opposées) ;
  - pondérer la conviction : une vue à forte dispersion mérite d'être
    ramenée vers la prudence, même si sa moyenne est spectaculaire ;
  - assumer une lecture d'ensemble que l'humain peut lire et contester.

Il ne calcule AUCUN poids de portefeuille : ses vues arbitrées partent
ensuite dans le modèle Black-Litterman (mathématique pure, dans
black_litterman.py), qui décide seul de l'allocation. Cette séparation est
volontaire — c'est exactement ce que demande le sujet de stage :
l'agent forme des vues explicites et pondérées par une confiance, le modèle
quantitatif fait l'allocation.
"""

from __future__ import annotations

from typing import Dict, List

from .config import AUDIT_TEMPERATURE, ProviderPolicy
from .llm import call_structured
from .schemas import AssetAgentReport, ChiefDecision, MacroBrief

# =============================================================================
# LA RÈGLE D'ARBITRAGE : l'agent mère atténue, il n'invente pas
# =============================================================================
#
# Version précédente : l'agent mère pouvait retenir n'importe quelle vue, et
# le code la ramenait dans une bande de ±10 points autour du spécialiste.
# Cette borne laissait passer deux choses qu'elle n'aurait pas dû :
#
#   - un CHANGEMENT DE SIGNE (spécialiste +4 %, agent mère −6 %), c'est-à-dire
#     une opinion inverse formée sans avoir vu les données détaillées ;
#   - une AMPLIFICATION (spécialiste +4 %, agent mère +14 %), c'est-à-dire
#     plus de conviction que celui qui a fait le travail.
#
# Nouvelle règle, appliquée par le code : la vue finale vaut
#
#       vue_finale = λ × vue_du_spécialiste,   avec λ ∈ [0, 1]
#
# L'agent mère ne peut donc que **rapprocher une vue de zéro**. Trois choses
# deviennent structurellement impossibles : inverser un signe, dépasser un
# spécialiste sur son propre actif, et relever une confiance au-dessus de ce
# que la dispersion mesurée justifie.
#
# L'asymétrie est volontaire et c'est le point intéressant : ramener +50 % à
# 0 % est autorisé alors que porter +10 % à +15 % ne l'est pas. Ce n'est pas
# incohérent — atténuer va vers le prior de marché, direction toujours
# défendable pour qui n'a pas vu le détail ; amplifier ou inverser fabrique
# une information que personne n'a produite.
#
# Effet de bord utile : la consigne « USDT est un stablecoin, sa vue doit
# rester proche de zéro » était jusqu'ici une phrase dans le prompt, donc une
# espérance. Elle devient une garantie — une vue de spécialiste quasi nulle ne
# peut plus être écartée de zéro par personne.

# En dessous de ce seuil, la vue du spécialiste est traitée comme nulle et
# l'agent mère ne peut plus l'écarter du tout : appliquer un facteur à un
# nombre proche de zéro n'a pas de sens, et c'est justement le cas d'USDT.
SEUIL_VUE_NULLE_PTS = 0.5


def _format_reports_for_prompt(reports: List[AssetAgentReport]) -> str:
    blocks = []
    for r in reports:
        blocks.append(
            f"--- {r.agent} ({r.ticker}) — spécialité : {r.specialite}\n"
            f"    Vue moyenne : {r.vue_moyenne_pct:+.2f}%  |  dispersion sur "
            f"{r.n_echantillons_reussis} échantillons : {r.dispersion_pct:.2f} pts  |  "
            f"confiance mesurée : {r.confiance:.2f}  |  signal : {r.signal_majoritaire}\n"
            f"    Echantillons bruts : {r.echantillons_pct}\n"
            f"    Raisonnement : {r.raisonnement}\n"
            f"    Risque principal identifié : {r.risque_principal}"
        )
    return "\n".join(blocks)


def run_chief_agent(
    *,
    policy: ProviderPolicy,
    macro: MacroBrief,
    reports: List[AssetAgentReport],
    as_of_date: str,
    horizon_days: int,
) -> ChiefDecision:
    """
    Fait arbitrer l'agent mère et renvoie sa décision consolidée.

    produces_views=True : ses arbitrages deviennent les vues injectées dans
    Black-Litterman, donc il est soumis à la règle anti-fuite du futur au
    même titre que les agents d'actif.
    """
    print("[Agent Mère] Arbitrage des vues des agents spécialisés...")

    prompt = (
        "Tu es le gérant en chef d'une équipe de gestion de portefeuille crypto. "
        f"Tu te places à la date du {as_of_date} et tu ignores tout de ce qui s'est passé "
        "après. Tes analystes spécialisés viennent de te remettre leurs vues ; ton rôle "
        "est d'arbitrer, pas de tout refaire.\n\n"
        f"NOTE DE CONJONCTURE (agent macro, régime : {macro.regime})\n{macro.synthese}\n"
        f"  Facteurs favorables : {'; '.join(macro.facteurs_favorables) or 'aucun'}\n"
        f"  Facteurs défavorables : {'; '.join(macro.facteurs_defavorables) or 'aucun'}\n\n"
        f"RAPPORTS DES ANALYSTES (horizon : {horizon_days} jours)\n"
        f"{_format_reports_for_prompt(reports)}\n\n"
        "MISSION\n"
        "1. Donne ta lecture d'ensemble : que racontent ces vues prises ensemble ?\n"
        "2. Pour CHAQUE actif, dans l'ordre où ils te sont présentés, retiens une vue "
        "finale en points de pourcentage et une confiance entre 0 et 1.\n"
        "   - Ton seul levier est l'ATTÉNUATION. Tu pars de la vue du spécialiste — "
        "c'est lui qui a vu les données détaillées — et tu peux la rapprocher de zéro, "
        "partiellement ou totalement, si tu la juges fragile.\n"
        "   - Tu ne peux NI inverser son signe, NI la dépasser en ampleur. Une vue à "
        "+4 % peut devenir +4 %, +2 % ou 0 %, jamais +6 % ni −1 %. Le code applique "
        "cette règle : une vue hors de cet intervalle sera ramenée dedans, et ton "
        "arbitrage perdra simplement son effet.\n"
        "   - Une vue à forte dispersion est une vue peu fiable : atténue-la et baisse "
        "sa confiance, même si sa moyenne est séduisante.\n"
        "   - Ta confiance ne peut pas dépasser celle mesurée par le spécialiste : elle "
        "vient d'une dispersion mesurée, pas d'une impression.\n"
        "3. Signale explicitement les désaccords notables entre analystes, ou entre un "
        "analyste et la macro. S'il n'y en a pas, renvoie une liste vide.\n"
        "4. Donne ton niveau de conviction global."
    )

    decision = call_structured(
        prompt=prompt,
        schema=ChiefDecision,
        policy=policy,
        produces_views=True,
        agent_name="agent_mere",
        temperature=AUDIT_TEMPERATURE,
    )
    print(
        f"[Agent Mère] Conviction {decision.niveau_de_conviction}, "
        f"{len(decision.desaccords_notables)} désaccord(s) signalé(s)"
    )
    return decision


def consolidate_views(
    *,
    decision: ChiefDecision,
    reports: List[AssetAgentReport],
) -> Dict[str, Dict[str, float]]:
    """
    Traduit la décision de l'agent mère en vues exploitables par
    Black-Litterman, en faisant respecter la règle d'atténuation côté CODE
    plutôt qu'en faisant confiance au modèle (voir l'en-tête du module).

    Quatre protections, toutes tracées :
      - un actif oublié par l'agent mère retombe sur la vue de son
        spécialiste, jamais sur une valeur inventée ;
      - la vue retenue est projetée sur [0, vue du spécialiste] : ni
        inversion de signe, ni amplification ;
      - une vue de spécialiste quasi nulle est intouchable — c'est ce qui
        garantit qu'USDT reste à zéro sans dépendre d'une consigne ;
      - la confiance ne peut que baisser, et reste dans [0.01, 1.0],
        intervalle attendu par l'implémentation d'Idzorek dans PyPortfolioOpt.

    Renvoie, par ticker : la vue appliquée, la confiance, la source, la vue du
    spécialiste, ce que l'agent mère avait PROPOSÉ et le facteur d'atténuation
    effectivement retenu. Garder la proposition à côté du résultat est ce qui
    rend l'arbitrage auditable : on voit ce que le modèle voulait faire, et ce
    que le code a laissé passer.
    """
    by_ticker = {r.ticker: r for r in reports}
    arbitrages = {a.ticker: a for a in decision.arbitrages}
    consolidated: Dict[str, Dict[str, float]] = {}

    for ticker, report in by_ticker.items():
        specialiste = float(report.vue_moyenne_pct)
        arb = arbitrages.get(ticker)

        if arb is None:
            print(f"   [Consolidation] {ticker} absent des arbitrages -> vue du spécialiste conservée.")
            consolidated[ticker] = {
                "vue_pct": round(specialiste, 3),
                "confiance": round(min(max(float(report.confiance), 0.01), 1.0), 4),
                "source": "specialiste (non arbitré)",
                "vue_specialiste_pct": specialiste,
                "vue_proposee_pct": None,
                "attenuation": 1.0,
            }
            continue

        propose = float(arb.vue_retenue_pct)

        # Vue de spécialiste quasi nulle : aucun facteur multiplicatif n'a de
        # sens, et c'est précisément le cas du stablecoin. On la fige.
        if abs(specialiste) < SEUIL_VUE_NULLE_PTS:
            if abs(propose - specialiste) > 1e-9:
                print(
                    f"   [Consolidation] {ticker} : vue du spécialiste quasi nulle "
                    f"({specialiste:+.2f}%), l'arbitrage à {propose:+.2f}% est ignoré."
                )
            vue, attenuation = specialiste, 1.0
            source = "specialiste (vue quasi nulle, arbitrage sans effet)"
        else:
            # Facteur implicitement demandé par l'agent mère, puis projeté sur
            # [0, 1] : en dessous de 0 il inverserait le signe, au-dessus de 1
            # il dépasserait le spécialiste.
            attenuation_demandee = propose / specialiste
            attenuation = min(max(attenuation_demandee, 0.0), 1.0)
            vue = attenuation * specialiste
            # 0 × une vue négative donne -0.0, qui s'affiche « -0.00% » dans
            # le journal et se lit comme une micro-conviction baissière.
            vue = vue + 0.0 if vue else 0.0

            if abs(attenuation - attenuation_demandee) > 1e-9:
                motif = ("inversion de signe" if attenuation_demandee < 0
                         else "amplification au-delà du spécialiste")
                print(
                    f"   [Consolidation] {ticker} : {motif} refusée — "
                    f"arbitrage {propose:+.2f}% ramené à {vue:+.2f}% "
                    f"(spécialiste {specialiste:+.2f}%)."
                )
                source = f"arbitrage agent mère (projeté : {motif} refusée)"
            elif abs(attenuation - 1.0) > 1e-9:
                source = "arbitrage agent mère (atténuation)"
            else:
                source = "arbitrage agent mère (vue du spécialiste conservée)"

        # La confiance ne peut que baisser : elle vient d'une dispersion
        # mesurée sur N réponses, et l'agent mère n'a mesuré rien du tout.
        confiance = min(float(arb.confiance_retenue), float(report.confiance))
        if float(arb.confiance_retenue) > float(report.confiance) + 1e-9:
            # Trois décimales, pas deux. À deux, un dépassement de 0.004
            # imprimait « confiance 0.95 au-dessus de la mesure (0.95) » — un
            # nombre au-dessus de lui-même. Le plafonnement était juste, le
            # message le faisait passer pour un bug ; constaté trois fois dans
            # le journal d'une vraie collecte avant d'être compris.
            print(
                f"   [Consolidation] {ticker} : confiance déclarée "
                f"{float(arb.confiance_retenue):.3f} > mesure du spécialiste "
                f"{float(report.confiance):.3f}, ramenée à la mesure."
            )

        consolidated[ticker] = {
            "vue_pct": round(float(vue), 3),
            "confiance": round(min(max(confiance, 0.01), 1.0), 4),
            "source": source,
            "vue_specialiste_pct": specialiste,
            "vue_proposee_pct": round(propose, 3),
            "attenuation": round(float(attenuation), 4),
        }

    return consolidated
