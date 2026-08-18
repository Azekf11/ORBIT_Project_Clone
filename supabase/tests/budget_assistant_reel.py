"""Le budget de l'assistant, prouvé contre le vrai Supabase.

⚠️ **Ce qu'aucun test hors ligne ne peut prouver** : que deux INSTANCES ne
peuvent pas dépasser le budget. Le contrôle qui compte est donc celui des
appels SIMULTANÉS — des requêtes qui ne partagent aucune mémoire, comme deux
conteneurs Render, et une base qui tranche pour tout le monde.

Le second contrôle qui compte est neuf : **l'identité ne doit jamais atteindre
la base en clair.** La colonne s'appelle `client_hash` depuis le premier jour,
et le budget de la démo y écrivait pourtant l'adresse telle quelle — un
compteur devenu journal de visites sans que personne l'écrive.

Le nettoyage est en `finally` : un budget laissé consommé fermerait
l'assistant pour de vrai.
"""

import os
import pathlib
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

RACINE = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))


def _env() -> dict:
    """⚠️ Le `.env` vit à la racine du DÉPÔT PRINCIPAL, pas du worktree — on
    remonte l'arborescence plutôt que de dupliquer des clés par worktree."""
    for dossier in [RACINE, *RACINE.parents]:
        f = dossier / ".env"
        if not f.exists():
            continue
        trouve = {}
        for ligne in f.read_text().splitlines():
            if ligne.startswith("SUPABASE_") and "=" in ligne:
                k, _, v = ligne.partition("=")
                trouve[k.strip()] = v.strip().strip('"').strip("'")
        if trouve.get("SUPABASE_URL"):
            return trouve
    raise SystemExit("Variables SUPABASE_* absentes.")


env = _env()
os.environ.update({k: v for k, v in env.items() if k.startswith("SUPABASE_")})
BASE = env["SUPABASE_URL"].rstrip("/")
SVC = env["SUPABASE_SERVICE_KEY"]
ADMIN = {"apikey": SVC, "Authorization": f"Bearer {SVC}",
         "Content-Type": "application/json"}

from backend.service import budget_assistant, budget_partage  # noqa: E402

echecs = 0


def verdict(ok: bool, quoi: str, detail: str = "") -> None:
    global echecs
    if not ok:
        echecs += 1
    print(f"  {'OK   ' if ok else 'ÉCHEC'} {quoi}" + (f"  [{detail}]" if detail else ""))


def nettoyer(empreintes: list) -> None:
    for e in empreintes:
        requests.delete(f"{BASE}/rest/v1/assistant_calls?client_hash=eq.{e}",
                        headers=ADMIN, timeout=20)


def reserver(identite, plafond_global, plafond_client, attente=0):
    """Passe par le module de production, pas par un appel RPC écrit ici.

    Un test qui reconstruirait la requête mesurerait sa propre copie ; celui-ci
    exerce le chemin que la route emprunte réellement, empreinte comprise.
    """
    os.environ["ASSISTANT_MESSAGES_GLOBAUX"] = str(plafond_global)
    os.environ["ASSISTANT_MESSAGES_PAR_UTILISATEUR"] = str(plafond_client)
    os.environ["ASSISTANT_ATTENTE_SECONDES"] = str(attente)
    os.environ["ASSISTANT_FENETRE_SECONDES"] = "3600"
    return budget_assistant.refus_ou_reservation(identite)


def main() -> int:
    marque = uuid.uuid4().hex[:8]
    a, b, c, d = (f"utilisateur-{marque}-{x}" for x in "abcd")
    empreintes = [budget_partage.empreinte(x) for x in (a, b, c, d)]
    try:
        verdict(budget_partage.disponible(), "le budget partagé est configuré")

        # ── Le plafond PAR UTILISATEUR ──
        r1 = reserver(a, 100, 2)
        r2 = reserver(a, 100, 2)
        r3 = reserver(a, 100, 2)
        verdict(r1 is None and r2 is None, "les deux premiers messages passent")
        verdict(r3 is not None, "le troisième est REFUSÉ", str(r3 and r3[0])[:44])
        verdict(bool(r3) and r3[1] > 0, "le refus porte un délai de réessai")

        # ── Le plafond GLOBAL vaut tous utilisateurs confondus ──
        rb = reserver(b, 2, 100)
        verdict(rb is not None,
                "un AUTRE utilisateur est refusé par le budget global",
                str(rb and rb[0])[:44])

        # ── Le remboursement ──
        budget_assistant.annuler(a)
        r4 = reserver(a, 100, 2)
        verdict(r4 is None, "annuler rend le crédit")

        # ── ⚠️ LA CONCURRENCE, ce que la mémoire de processus ne peut pas
        # tenir. Huit appels simultanés sur trois crédits.
        #
        # ⚠️ Le budget global compte TOUTES les lignes de la fenêtre, celles
        # des sous-tests précédents comprises : fixer « 3 » sans mesurer la
        # ligne de base accuserait un code parfaitement correct de n'accepter
        # qu'un seul appel. On vise base + 3.
        base_actuelle = requests.get(
            f"{BASE}/rest/v1/assistant_calls?select=id",
            headers={**ADMIN, "Prefer": "count=exact", "Range": "0-0"},
            timeout=20).headers.get("content-range", "*/0").split("/")[-1]
        base_actuelle = int(base_actuelle) if base_actuelle.isdigit() else 0
        plafond = base_actuelle + 3
        with ThreadPoolExecutor(max_workers=8) as pool:
            resultats = list(pool.map(
                lambda _: reserver(c, plafond, 100), range(8)))
        acceptes = sum(1 for x in resultats if x is None)
        verdict(acceptes == 3,
                "8 appels SIMULTANÉS sur 3 crédits → exactement 3 acceptés",
                f"{acceptes} acceptés, base {base_actuelle}")

        # ── L'attente entre deux messages ──
        reserver(d, 100, 100, attente=600)
        rd = reserver(d, 100, 100, attente=600)
        verdict(rd is not None and "wait" in rd[0].lower(),
                "l'attente entre deux messages est tenue")

        # ── ⚠️ L'IDENTITÉ N'ATTEINT PAS LA BASE EN CLAIR ──
        lignes = requests.get(
            f"{BASE}/rest/v1/assistant_calls?select=client_hash&limit=200",
            headers=ADMIN, timeout=20).json()
        stockees = {ligne["client_hash"] for ligne in lignes}
        verdict(not any(x in stockees for x in (a, b, c, d)),
                "aucun identifiant d'utilisateur n'est stocké en clair")
        verdict(budget_partage.empreinte(a) in stockees,
                "c'est bien l'empreinte qui est stockée")

        # ── La table reste fermée aux clients ──
        anon = env["SUPABASE_ANON_KEY"]
        r = requests.get(f"{BASE}/rest/v1/assistant_calls?select=client_hash",
                         headers={"apikey": anon}, timeout=20)
        verdict(r.status_code >= 400,
                "assistant_calls reste REFUSÉE à un client", f"HTTP {r.status_code}")

        # ── Et la fonction n'est pas appelable par un anonyme : SECURITY
        # DEFINER, donc l'exposer serait une porte dérobée vers ce qu'elle
        # protège. `REVOKE ... FROM PUBLIC` est ce qui ferme réellement — la
        # leçon payée sur la migration 0005.
        r = requests.post(f"{BASE}/rest/v1/rpc/reserver_creneau_assistant",
                          headers={"apikey": anon,
                                   "Content-Type": "application/json"},
                          json={"empreinte_client": "x", "plafond_global": 99,
                                "plafond_par_client": 99, "fenetre_s": 60,
                                "attente_s": 0}, timeout=20)
        verdict(r.status_code >= 400,
                "un anonyme ne peut pas APPELER la fonction",
                f"HTTP {r.status_code}")

        # ── Les deux compteurs sont INDÉPENDANTS ──
        #
        # Six messages de chat ne doivent pas fermer la démo publique, et un
        # lancement de chaîne ne doit pas consommer l'assistant : ce sont deux
        # ressources dont les coûts unitaires diffèrent d'un facteur vingt.
        avant_demo = requests.get(
            f"{BASE}/rest/v1/demo_runs?select=id",
            headers={**ADMIN, "Prefer": "count=exact", "Range": "0-0"},
            timeout=20).headers.get("content-range", "*/0").split("/")[-1]
        reserver(d, 100, 100)
        apres_demo = requests.get(
            f"{BASE}/rest/v1/demo_runs?select=id",
            headers={**ADMIN, "Prefer": "count=exact", "Range": "0-0"},
            timeout=20).headers.get("content-range", "*/0").split("/")[-1]
        verdict(avant_demo == apres_demo,
                "un message d'assistant ne touche PAS le budget de la démo",
                f"demo_runs {avant_demo} → {apres_demo}")
    finally:
        nettoyer(empreintes)
        print(f"  ({len(empreintes)} empreintes de test purgées)")

    print()
    if echecs:
        print(f"{echecs} ÉCHEC(S).")
        return 1
    print("Budget de l'assistant : atomique entre instances, empreintes seules.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
