"""La démo publique de la chaîne d'agents — le budget d'un inconnu, borné.

`POST /api/agents/run` est la seule route du projet qui dépense le quota de
modèle du propriétaire. Jusqu'ici, deux postures existaient : ouverte (local —
son quota, son clic) ou verrouillée par jeton (déploiement). Ce module ajoute
la troisième : **ouverte au public, mais bornée** — un visiteur peut voir la
vraie chaîne tourner, sans pouvoir transformer la page en robinet à quota.

## Les bornes, et d'où elles viennent

- **N lancements par adresse et par fenêtre glissante** (défaut : 2 par 24 h).
  Assez pour voir la démo et la remontrer à quelqu'un, pas assez pour peser.
- **Un délai entre deux lancements de la même adresse** (défaut : 5 min) : la
  chaîne dure 2 à 3 minutes, relancer plus vite n'a aucun usage légitime.
- **Une seule exécution à la fois, globalement.** Cette borne n'est PAS
  configurable, et ce n'est pas un oubli : elle est STRUCTURELLE. Deux chaînes
  simultanées écriraient dans le même `agents_run_progress.json` et
  l'interface montrerait un mélange des deux — c'est le verrou
  `etat.verrou_execution` qui l'applique depuis toujours, ce module n'en
  ajoute pas un second. Une variable « MAX_CONCURRENT » qui accepterait 2
  serait un bouton menteur.

## Ce que le visiteur ne peut PAS faire, par construction

La route ne prend AUCUN paramètre : ni prompt, ni modèle, ni nombre d'agents,
ni horizon. Le visiteur déclenche exactement le pipeline prédéfini du projet,
en mode `live` — rien d'autre n'est atteignable depuis l'extérieur, donc rien
n'est à valider ici.

## L'adresse, et ses limites assumées

L'adresse vient de `X-Forwarded-For` (premier maillon) comme dans le limiteur
de débit existant — derrière le proxy d'un hébergeur, `client.host` est
l'adresse DU PROXY et tous les visiteurs partageraient un seul budget. On fait
donc confiance à l'en-tête posé par le proxy de l'hébergeur, comme le fait
déjà `LIMITE_REQUETES_PAR_MINUTE` : même hypothèse, écrite une seule fois.
Un client direct (pas de proxy) peut forger cet en-tête et changer d'identité
— c'est une limite connue de ce niveau de protection ; le plafond global d'une
exécution à la fois borne de toute façon le débit TOTAL, quelle que soit la
quantité d'adresses inventées.

## Le budget GLOBAL — la fermeture du trou de la rotation d'adresses

L'audit du 2026-08-10 a chiffré ce que la rotation d'adresses laissait
ouvert : le quota par adresse contourné, il ne restait que « une exécution à
la fois » — soit, en enchaînant des lancements de 2-3 minutes, plusieurs
CENTAINES d'exécutions par jour, des milliers d'appels de modèle sur le quota
du propriétaire. D'où un **budget global glissant, toutes adresses
confondues** (défaut : 12 par fenêtre de 24 h). C'est LA borne robuste : elle
ne dépend d'aucune identité, donc aucune rotation ne la contourne.

**Pourquoi pas un identifiant de visiteur signé (cookie).** Il a été
considéré et écarté : un robot JETTE le cookie et redevient neuf, donc il ne
ferme pas la rotation — seul le budget global la ferme. Il n'apporterait que
du raffinement contre les NAT partagés, au prix d'un identifiant persistant
que la page privacy devrait ensuite expliquer. Le projet ne pose aucun
cookie ; ça reste vrai.

Épuiser le budget global met la démo en pause pour tout le monde — c'est un
déni de service de la DÉMO, pas du quota, et c'est l'ordre de priorité voulu :
le quota du propriétaire est la ressource à protéger, la disponibilité de la
démo passe après. Le porteur du jeton propriétaire n'est jamais compté.

Les adresses ne sont jamais journalisées, et ne servent qu'à cette
comptabilité de courte durée. Elles n'y entrent pas en clair : voir juste
en dessous ce que la comptabilité conserve réellement.

## ⚠️ Où vit la comptabilité — corrigé le 2026-08-14

Ce paragraphe a décrit le monde d'AVANT la migration `0005` pendant deux
jours, et il l'affirmait avec assurance : « en mémoire seulement », « passer à
plusieurs instances casserait les deux », « un stockage partagé — pas
aujourd'hui ». Le stockage partagé A été construit entre-temps
(`budget_partage.py` + `reserver_creneau_demo`), et ce module l'appelle
depuis. Un commentaire qui garantit à tort fait écrire le suivant en
confiance — c'est le mode de panne, pas la formulation.

L'état réel, et il dépend de la CONFIGURATION :

- **Supabase configuré** (la production) : la décision est prise dans
  Postgres, en une instruction, donc atomique entre instances. Ce qui est
  écrit dans `demo_runs` est une **empreinte HMAC** de l'adresse
  (`budget_partage.empreinte`), jamais l'adresse — la table ne nomme
  personne et ne peut se joindre à rien. Les lignes au-delà de la fenêtre
  sont supprimées par la fonction elle-même, à chaque réservation ;
- **Supabase absent** (poste de développement, suite hors ligne, Docker sans
  `.env`) : repli en mémoire de processus, comportement historique inchangé.
  Un redémarrage remet alors les compteurs à zéro.

⚠️ Ce qui reste vrai du paragraphe d'origine : le verrou d'exécution, lui,
demeure un état de PROCESSUS — il est borné par l'unicité du fichier journal,
pas par la base.
"""

import os
import threading
import time
from collections import deque

from . import budget_partage

# Toute la configuration est lue À CHAQUE APPEL, jamais figée à l'import : les
# tests posent et retirent ces variables, et un module qui capturerait leur
# valeur au premier import rendrait l'ordre des tests significatif.
VAR_ACTIF = "AGENTS_PUBLIC_DEMO"
VAR_LANCEMENTS = "AGENTS_PUBLIC_RUNS_PER_IP"
VAR_FENETRE = "AGENTS_PUBLIC_WINDOW_SECONDS"
VAR_ATTENTE = "AGENTS_PUBLIC_COOLDOWN_SECONDS"
VAR_GLOBAL = "AGENTS_PUBLIC_GLOBAL_RUNS"

# ⚠️ LE MODÈLE DE MENACE, ET LE CHIFFRE QUI LE DÉCIDE — mesuré le 2026-08-10.
#
# Une exécution complète de la chaîne = **20 appels de modèle**, répartis sur
# cinq modèles Gemini (journal réel : 3.5-flash ×5, 3.6-flash ×4,
# 3-flash-preview ×4, 3.1-flash-lite ×4, 3.5-flash-lite ×3). Le palier
# gratuit donne **20 requêtes par jour ET PAR MODÈLE** : le modèle le plus
# sollicité est donc épuisé après **4 exécutions**, la chaîne de repli en
# achetant une ou deux de plus.
#
# Conséquence qui décide des deux nombres ci-dessous :
#
#  - le plafond PAR VISITEUR (10) est une borne de politique. Il est
#    volontairement au-dessus de ce qu'un visiteur seul pourra obtenir : il
#    ne devient mordant que le jour où le budget global monte (palier payant).
#  - le budget GLOBAL (6) est la borne qui COMPTE, et il est calé sous le
#    plafond du fournisseur. C'est ce qui fait que la démo se refuse
#    PROPREMENT — un 429 qui explique — au lieu de partir dans une chaîne qui
#    échouera à mi-parcours sur un quota fournisseur, en laissant l'écran sur
#    des agents tombés que personne ne saura expliquer.
#
# Ce que ces bornes ne prétendent PAS faire : identifier un visiteur. Une
# rotation d'adresses contourne le plafond par visiteur — c'est admis, et
# c'est précisément pourquoi le budget global existe et ne dépend d'aucune
# identité. Cookies, `localStorage` et compteurs de navigateur ne sont
# consultés nulle part : ils seraient jetés par le premier robot venu.
DEFAUT_LANCEMENTS = 10
DEFAUT_FENETRE = 86_400
DEFAUT_ATTENTE = 300
DEFAUT_GLOBAL = 6

# {adresse: horodatages de lancements ACCEPTÉS}. Même borne brutale que le
# limiteur de débit : un balayage d'adresses ne doit pas transformer la
# comptabilité en fuite mémoire.
_lancements: "dict[str, deque[float]]" = {}
# Les lancements acceptés TOUTES adresses confondues — le budget global, la
# seule borne qu'aucune rotation d'adresses ne contourne.
_lancements_globaux: "deque[float]" = deque()
_verrou = threading.Lock()
_BORNE_ADRESSES = 10_000


def actif() -> bool:
    """La démo publique est-elle ouverte ? Absente ou fausse = non.

    Seules « true » et « 1 » activent : une valeur inattendue laisse la route
    dans sa posture la plus sûre, fermée au public.
    """
    return os.environ.get(VAR_ACTIF, "").strip().lower() in ("true", "1")


def _entier(variable: str, defaut: int) -> int:
    brut = os.environ.get(variable)
    if not brut:
        return defaut
    try:
        valeur = int(brut)
    except ValueError:
        return defaut
    return valeur if valeur > 0 else defaut


def contrat() -> dict:
    """Le contrat public, tel que l'interface peut l'afficher sans mentir.

    Les nombres viennent des mêmes lectures d'environnement que les contrôles :
    une interface qui écrirait « 2 lancements par jour » en dur divergerait au
    premier réglage de la variable.
    """
    return {
        "actif": actif(),
        "lancements_par_adresse": _entier(VAR_LANCEMENTS, DEFAUT_LANCEMENTS),
        "fenetre_secondes": _entier(VAR_FENETRE, DEFAUT_FENETRE),
        "attente_entre_lancements_secondes": _entier(VAR_ATTENTE, DEFAUT_ATTENTE),
        # Le budget global est un fait PUBLIC assumé : le cacher n'empêcherait
        # pas de l'épuiser (l'épuisement se constate), et l'afficher permet à
        # l'interface d'expliquer une pause au lieu de la faire passer pour
        # une panne.
        "lancements_globaux_par_fenetre": _entier(VAR_GLOBAL, DEFAUT_GLOBAL),
    }


def adresse_client(en_tete_transmis: str | None, hote_direct: str | None) -> str:
    """L'adresse à créditer : le premier maillon de `X-Forwarded-For`, sinon
    l'hôte direct. Même règle que le limiteur de débit — c'est la MÊME
    confiance envers le même proxy, et elle doit rester écrite à un endroit."""
    transmis = (en_tete_transmis or "").split(",")[0].strip()
    return transmis or (hote_direct or "inconnue")


def _purger(fenetre: "deque[float]", horizon: float) -> None:
    while fenetre and fenetre[0] < horizon:
        fenetre.popleft()


def refus_ou_reservation(adresse: str) -> "tuple[str, int] | None":
    """Vérifie ET réserve en un seul geste atomique. `None` = accepté.

    Sinon, rend `(message, retry_after_secondes)` pour un 429.

    **Pourquoi une seule fonction.** Une paire « vérifier puis consommer »
    laisse une fenêtre entre les deux : deux requêtes simultanées de la même
    adresse passent toutes deux le contrôle « il reste 1 lancement », et le
    budget de 2 en paie 3. Ici le verrou couvre la lecture et l'écriture — le
    deuxième arrivant voit le compteur déjà incrémenté.

    **Quand appeler.** Au moment précis où le serveur ACCEPTE le lancement —
    après le contrôle « une exécution à la fois », jamais avant. Une requête
    refusée parce qu'une exécution tourne ne doit pas entamer le budget du
    visiteur : il n'a rien obtenu. En cas d'échec APRÈS réservation (le
    démarrage du fil lève), `annuler` rend le jeton.
    """
    maintenant = time.monotonic()
    plafond = _entier(VAR_LANCEMENTS, DEFAUT_LANCEMENTS)
    fenetre_s = _entier(VAR_FENETRE, DEFAUT_FENETRE)
    attente_s = _entier(VAR_ATTENTE, DEFAUT_ATTENTE)
    plafond_global = _entier(VAR_GLOBAL, DEFAUT_GLOBAL)

    # ── Budget PARTAGÉ quand Supabase est configuré ──
    #
    # ⚠️ Les compteurs ci-dessous vivent dans la mémoire du processus, donc
    # deux instances Render doubleraient le budget en silence — sur un plafond
    # fournisseur qui, lui, ne double pas. Quand la base est là, c'est ELLE
    # qui tranche, en une instruction atomique.
    if budget_partage.disponible():
        try:
            # ⚠️ L'adresse est HACHÉE avant de quitter le processus. La
            # comptabilité en mémoire pouvait la garder en clair — elle ne
            # survivait à rien ; une ligne de base de données, si. Sans ce
            # passage, un compteur de budget devient un journal de visites
            # persistant, et trois affirmations du dépôt deviennent fausses
            # (voir `budget_partage.empreinte`).
            return budget_partage.reserver(
                budget_partage.empreinte(adresse),
                plafond_global, plafond, fenetre_s, attente_s)
        except budget_partage.BudgetIndisponible:
            # ⚠️ On REFUSE, on n'autorise pas. Le budget protège un quota
            # fournisseur qu'on ne peut pas récupérer ; un refus temporaire ne
            # coûte qu'un message. Le défaut sûr penche du côté du refus —
            # et surtout, on ne retombe PAS sur les compteurs mémoire, qui
            # rouvriraient exactement la faille qu'on vient de fermer.
            return ("The public demo is temporarily unavailable: its shared "
                    "budget cannot be checked right now. Try again shortly.",
                    60)

    with _verrou:
        if len(_lancements) > _BORNE_ADRESSES:
            _lancements.clear()

        # Le budget GLOBAL se vérifie en premier : c'est la borne que la
        # rotation d'adresses ne contourne pas, donc celle qui protège
        # réellement le quota. Le contrôle par adresse ne raffine qu'ensuite.
        _purger(_lancements_globaux, maintenant - fenetre_s)
        if len(_lancements_globaux) >= plafond_global:
            restant = int(_lancements_globaux[0] + fenetre_s - maintenant) + 1
            heures = max(1, restant // 3600)
            return (
                "The public demo has reached its global budget for this "
                f"window ({plafond_global} runs across all visitors). It "
                f"opens again in about {heures} hour(s).", restant)

        fenetre = _lancements.setdefault(adresse, deque())
        _purger(fenetre, maintenant - fenetre_s)

        if fenetre and (maintenant - fenetre[-1]) < attente_s:
            restant = int(attente_s - (maintenant - fenetre[-1])) + 1
            return (
                "The demo just ran from your address. Please wait "
                f"{restant} seconds before launching it again.", restant)

        if len(fenetre) >= plafond:
            restant = int(fenetre[0] + fenetre_s - maintenant) + 1
            heures = max(1, restant // 3600)
            return (
                f"The public demo is limited to {plafond} runs per visitor "
                f"per {max(1, fenetre_s // 3600)} hours, and this address "
                f"has used them. It opens again in about {heures} hour(s).",
                restant)

        fenetre.append(maintenant)
        _lancements_globaux.append(maintenant)
        return None


def annuler(adresse: str) -> None:
    """Rend le jeton réservé si le lancement n'a finalement pas eu lieu.

    Appelée dans le `except` du démarrage : entre la réservation et le départ
    du fil, il reste deux instructions qui peuvent lever (l'armement du
    journal, la création du fil). Sans ce remboursement, un serveur en panne
    de disque compterait chaque tentative échouée comme un lancement réussi.
    """
    if budget_partage.disponible():
        # Le remboursement ne doit JAMAIS lever : il est appelé depuis un
        # `except`, et une exception ici masquerait la panne d'origine.
        try:
            budget_partage.annuler(budget_partage.empreinte(adresse))
        except budget_partage.BudgetIndisponible:
            pass
        return
    with _verrou:
        fenetre = _lancements.get(adresse)
        if fenetre:
            fenetre.pop()
        # Le remboursement vaut pour les DEUX comptabilités : oublier le
        # budget global ferait qu'un serveur en panne de disque épuise la
        # démo pour tout le monde sans avoir lancé une seule chaîne.
        if _lancements_globaux:
            _lancements_globaux.pop()


def _reinitialiser() -> None:
    """Pour les tests uniquement : repartir d'une comptabilité vierge."""
    with _verrou:
        _lancements.clear()
        _lancements_globaux.clear()
