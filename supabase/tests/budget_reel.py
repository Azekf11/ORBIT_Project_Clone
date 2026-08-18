"""Le budget partagé, prouvé contre le vrai Supabase.

⚠️ **Ce que ce fichier prouve et qu'aucun test hors ligne ne peut prouver** :
que deux INSTANCES ne peuvent pas dépasser le budget. Le test simule ce que
Render ferait avec plusieurs conteneurs — des appels concurrents qui ne
partagent aucune mémoire — et vérifie que la base tranche pour tout le monde.

Le nettoyage est en `finally` : un budget de démo laissé consommé fermerait la
démo publique pour de vrai.
"""

import os
import pathlib
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

RACINE = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))


def _env() -> dict:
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

from backend.service import budget_partage, demo_publique  # noqa: E402

echecs = 0


def reserver(adresse: str, plafond_global: int, plafond_client: int,
             attente: int = 0):
    """Passe par le module de PRODUCTION, jamais par un appel RPC écrit ici.

    ⚠️ Correction d'une faiblesse de la première version : elle appelait
    `budget_partage.reserver` directement, donc elle n'exerçait pas
    `demo_publique` — et surtout pas le hachage de l'adresse, qui vit là.
    Résultat mesuré : la base recevait les adresses EN CLAIR pendant que ce
    fichier annonçait dix contrôles verts. Un test qui reconstruit la requête
    ne mesure que sa propre copie.
    """
    os.environ[demo_publique.VAR_GLOBAL] = str(plafond_global)
    os.environ[demo_publique.VAR_LANCEMENTS] = str(plafond_client)
    os.environ[demo_publique.VAR_FENETRE] = "3600"
    # `_entier` retombe sur son défaut à 0 : pour neutraliser l'attente sans
    # toucher au code de production, on passe une seconde.
    os.environ[demo_publique.VAR_ATTENTE] = str(attente or 1)
    return demo_publique.refus_ou_reservation(adresse)


def verdict(ok: bool, quoi: str, detail: str = "") -> None:
    global echecs
    if not ok:
        echecs += 1
    print(f"  {'OK   ' if ok else 'ÉCHEC'} {quoi}" + (f"  [{detail}]" if detail else ""))


def nettoyer(adresses: list) -> None:
    """⚠️ On purge par EMPREINTE, pas par l'adresse envoyée.

    Le module hache l'identité avant qu'elle atteigne la base : nettoyer sur
    la valeur d'origine ne supprimait plus rien, et le budget global montait
    d'un cran à chaque exécution de ce fichier. Défaut silencieux — les
    contrôles restaient verts, seule la « base » affichée grandissait.
    """
    for adresse in adresses:
        empreinte = budget_partage.empreinte(adresse)
        requests.delete(f"{BASE}/rest/v1/demo_runs?client_hash=eq.{empreinte}",
                        headers=ADMIN, timeout=20)


def main() -> int:
    # Des empreintes uniques par exécution : le test ne doit jamais compter
    # les créneaux d'un vrai visiteur, ni lui prendre les siens.
    marque = uuid.uuid4().hex[:8]
    a, b = f"test-{marque}-a", f"test-{marque}-b"
    # Huit adresses DISTINCTES pour l'épreuve de concurrence : c'est le budget
    # GLOBAL qu'on met à l'épreuve, la seule borne qu'aucune rotation
    # d'adresses ne contourne — et huit visiteurs différents sont exactement
    # ce que plusieurs instances servent en même temps.
    concurrents = [f"test-{marque}-c{i}" for i in range(8)]
    d = f"test-{marque}-d"
    empreintes = [a, b, d, *concurrents]
    try:
        verdict(budget_partage.disponible(), "le budget partagé est configuré")

        # ── Le plafond PAR CLIENT ──
        # ⚠️ Une pause d'une seconde entre les appels : l'ATTENTE entre deux
        # lancements est contrôlée avant le plafond, donc sans elle le second
        # appel serait refusé pour la mauvaise raison et le test verrait un
        # plafond là où il y a un délai.
        r1 = reserver(a, 100, 2)
        time.sleep(1.2)
        r2 = reserver(a, 100, 2)
        time.sleep(1.2)
        r3 = reserver(a, 100, 2)
        verdict(r1 is None and r2 is None, "les deux premiers créneaux passent")
        verdict(r3 is not None, "le troisième est REFUSÉ", str(r3 and r3[0])[:40])
        verdict(bool(r3) and r3[1] > 0, "le refus porte un délai de réessai")

        # ── Le plafond GLOBAL vaut toutes adresses confondues ──
        rb = reserver(b, 2, 100)
        verdict(rb is not None,
                "une AUTRE adresse est refusée par le budget global",
                str(rb and rb[0])[:40])

        # ── Le remboursement ──
        demo_publique.annuler(a)
        time.sleep(1.2)
        r4 = reserver(a, 100, 2)
        verdict(r4 is None, "annuler rend le créneau")

        # ── ⚠️ LA CONCURRENCE : ce que la mémoire de processus ne peut pas
        # tenir. Huit appels simultanés sur un budget global de 3 — comme huit
        # requêtes réparties sur plusieurs instances Render. Sans atomicité,
        # plusieurs lisent « il reste de la place » avant que les autres
        # n'insèrent, et le budget est dépassé.
        #
        # ⚠️ Le budget global compte TOUTES les lignes de la fenêtre — celles
        # de ce test comme celles d'un vrai visiteur. Ma première version
        # fixait `plafond_global=3` sans tenir compte des créneaux que les
        # sous-tests précédents venaient d'insérer, et concluait « 1 accepté
        # au lieu de 3 » sur un code parfaitement correct : il refusait à bon
        # droit. On mesure donc la ligne de base et on vise base + 3.
        base_actuelle = requests.get(
            f"{BASE}/rest/v1/demo_runs?select=id",
            headers={**ADMIN, "Prefer": "count=exact", "Range": "0-0"},
            timeout=20).headers.get("content-range", "*/0").split("/")[-1]
        base_actuelle = int(base_actuelle) if base_actuelle.isdigit() else 0
        plafond = base_actuelle + 3
        with ThreadPoolExecutor(max_workers=8) as pool:
            resultats = list(pool.map(
                lambda adresse: reserver(adresse, plafond, 100), concurrents))
        acceptes = sum(1 for x in resultats if x is None)
        verdict(acceptes == 3,
                "8 appels SIMULTANÉS sur 3 créneaux → exactement 3 acceptés",
                f"{acceptes} acceptés, base {base_actuelle}")

        # ── Le délai entre deux lancements ──
        reserver(d, 100, 100, attente=600)
        rd = reserver(d, 100, 100, attente=600)
        verdict(rd is not None and "wait" in rd[0].lower(),
                "le délai entre deux lancements est tenu")

        # ── ⚠️ L'ADRESSE N'ATTEINT PAS LA BASE EN CLAIR ──
        #
        # La colonne s'appelle `client_hash` depuis la migration 0001 et son
        # commentaire promet « une empreinte, JAMAIS l'adresse » — l'appelant y
        # écrivait pourtant l'adresse telle quelle. Un compteur de budget était
        # devenu un journal de visites persistant, et ce fichier annonçait dix
        # contrôles verts sans le voir.
        lignes = requests.get(
            f"{BASE}/rest/v1/demo_runs?select=client_hash&limit=200",
            headers=ADMIN, timeout=20).json()
        stockees = {ligne["client_hash"] for ligne in lignes}
        verdict(not any(x in stockees for x in [a, b, d, *concurrents]),
                "aucune adresse n'est stockée en clair")
        verdict(budget_partage.empreinte(d) in stockees,
                "c'est bien l'empreinte qui est stockée")

        # ── La table reste fermée aux clients (migration 0003) ──
        anon = env["SUPABASE_ANON_KEY"]
        r = requests.get(f"{BASE}/rest/v1/demo_runs?select=client_hash",
                         headers={"apikey": anon}, timeout=20)
        verdict(r.status_code >= 400,
                "demo_runs reste REFUSÉE à un client", f"HTTP {r.status_code}")

        # ── Et la fonction n'est pas appelable par un anonyme : elle est
        # SECURITY DEFINER, donc l'exposer serait une porte dérobée vers une
        # table volontairement fermée.
        r = requests.post(f"{BASE}/rest/v1/rpc/reserver_creneau_demo",
                          headers={"apikey": anon,
                                   "Content-Type": "application/json"},
                          json={"empreinte_client": "x", "plafond_global": 99,
                                "plafond_par_client": 99, "fenetre_s": 60,
                                "attente_s": 0}, timeout=20)
        verdict(r.status_code >= 400,
                "un anonyme ne peut pas APPELER la fonction",
                f"HTTP {r.status_code}")
    finally:
        nettoyer(empreintes)
        print(f"  ({len(empreintes)} empreintes de test purgées)")

    print()
    if echecs:
        print(f"{echecs} ÉCHEC(S).")
        return 1
    print("Budget partagé : atomique entre instances, vérifié en réel.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
