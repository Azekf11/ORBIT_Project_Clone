"""La persistance SaaS, prouvée contre le vrai Supabase.

⚠️ **La règle de verdict de ce fichier, et elle est stricte** : un « zéro
ligne » n'est PAS une preuve de sécurité. Trois issues sont distinguées et
jamais confondues —

    RÉUSSI  : l'opération a eu lieu (lignes créées / modifiées, constaté)
    BLOQUÉ  : le serveur a REFUSÉ (statut ≥ 400)
    VIDE    : l'opération a été acceptée mais n'a touché aucune ligne

Sous RLS, une attaque se solde le plus souvent par VIDE et non par BLOQUÉ :
PostgREST filtre les lignes avant l'écriture, donc le serveur répond 204
« tout va bien » en n'ayant rien fait. C'est le bon comportement — mais un
test qui se contenterait du code de retour serait vert même si la défense
tombait. Chaque attaque est donc **vérifiée chez la victime** : ses données
ont-elles bougé ?

Deux utilisateurs éphémères, supprimés en `finally`.
"""

import os
import pathlib
import secrets
import sys

import requests

RACINE = pathlib.Path(__file__).resolve().parents[2]
TEMPS_MAX = 25


def _env() -> dict:
    valeurs: dict = {}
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
            valeurs = trouve
            break
    for c in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_KEY"):
        valeurs.setdefault(c, os.environ.get(c, ""))
    if not all(valeurs.get(c) for c in
               ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_KEY")):
        raise SystemExit("Variables SUPABASE_* absentes.")
    return valeurs


class Journal:
    def __init__(self):
        self.echecs = 0
        self.total = 0

    def __call__(self, ok: bool, libelle: str, issue: str = ""):
        self.total += 1
        marque = "OK   " if ok else "ÉCHEC"
        if not ok:
            self.echecs += 1
        print(f"  {marque} {libelle}" + (f"  [{issue}]" if issue else ""))


def issue_de(r: requests.Response) -> str:
    """Nomme l'issue réelle — jamais « ça a l'air d'aller »."""
    if r.status_code >= 400:
        return f"BLOQUÉ {r.status_code}"
    try:
        corps = r.json()
    except ValueError:
        corps = None
    if isinstance(corps, list):
        return f"RÉUSSI {len(corps)} ligne(s)" if corps else "VIDE 0 ligne"
    return f"ACCEPTÉ {r.status_code}"


def main() -> int:
    env = _env()
    base = env["SUPABASE_URL"].rstrip("/")
    anon, svc = env["SUPABASE_ANON_KEY"], env["SUPABASE_SERVICE_KEY"]
    admin = {"apikey": svc, "Authorization": f"Bearer {svc}"}
    v = Journal()
    crees: list = []

    def creer(nom: str):
        courriel = f"orbit-pers-{nom}-{secrets.token_hex(4)}@example.test"
        mdp = secrets.token_urlsafe(18)
        r = requests.post(f"{base}/auth/v1/admin/users", headers=admin,
                          timeout=TEMPS_MAX,
                          json={"email": courriel, "password": mdp,
                                "email_confirm": True})
        r.raise_for_status()
        uid = r.json()["id"]
        crees.append(uid)
        j = requests.post(f"{base}/auth/v1/token?grant_type=password",
                          headers={"apikey": anon}, timeout=TEMPS_MAX,
                          json={"email": courriel, "password": mdp})
        j.raise_for_status()
        return uid, j.json()["access_token"]

    def h(jeton: str, repr_=True) -> dict:
        e = {"apikey": anon, "Authorization": f"Bearer {jeton}",
             "Content-Type": "application/json"}
        if repr_:
            e["Prefer"] = "return=representation"
        return e

    try:
        uid_a, jeton_a = creer("a")
        uid_b, jeton_b = creer("b")

        # ── 1. Préférences : A crée les siennes ──
        prefs_a = {"exclus": ["USDT-USD"], "poids_min": {"BTC-USD": 0.2},
                   "poids_max": {}}
        r = requests.post(f"{base}/rest/v1/profiles", headers=h(jeton_a),
                          json={"id": uid_a, "display_name": "A",
                                "default_constraints": prefs_a},
                          timeout=TEMPS_MAX)
        v(r.status_code in (200, 201), "A crée SES préférences", issue_de(r))

        prefs_b = {"exclus": ["SOL-USD"], "poids_min": {}, "poids_max": {}}
        r = requests.post(f"{base}/rest/v1/profiles", headers=h(jeton_b),
                          json={"id": uid_b, "display_name": "B",
                                "default_constraints": prefs_b},
                          timeout=TEMPS_MAX)
        v(r.status_code in (200, 201), "B crée LES SIENNES", issue_de(r))

        # ── 2. A relit et modifie les siennes ──
        r = requests.get(f"{base}/rest/v1/profiles?select=default_constraints",
                         headers=h(jeton_a, False), timeout=TEMPS_MAX)
        lignes = r.json() if r.status_code == 200 else []
        v(len(lignes) == 1 and lignes[0]["default_constraints"] == prefs_a,
          "A relit SES préférences, à l'identique", issue_de(r))

        r = requests.patch(f"{base}/rest/v1/profiles?id=eq.{uid_a}",
                           headers=h(jeton_a),
                           json={"default_constraints":
                                 {"exclus": [], "poids_min": {},
                                  "poids_max": {"ETH-USD": 0.3}}},
                           timeout=TEMPS_MAX)
        v(r.status_code in (200, 204) and (not r.content or len(r.json()) == 1),
          "A MODIFIE ses préférences", issue_de(r))

        # ── 3. A contre les préférences de B ──
        r = requests.get(f"{base}/rest/v1/profiles?id=eq.{uid_b}"
                         "&select=default_constraints",
                         headers=h(jeton_a, False), timeout=TEMPS_MAX)
        v(r.status_code == 200 and r.json() == [],
          "A ne LIT pas les préférences de B", issue_de(r))

        requests.patch(f"{base}/rest/v1/profiles?id=eq.{uid_b}",
                       headers=h(jeton_a),
                       json={"default_constraints": {"exclus": ["BTC-USD"]}},
                       timeout=TEMPS_MAX)
        # ⚠️ Vérifié CHEZ B : le code de retour de A ne prouve rien.
        chez_b = requests.get(
            f"{base}/rest/v1/profiles?select=default_constraints",
            headers=h(jeton_b, False), timeout=TEMPS_MAX)
        intactes = (chez_b.status_code == 200 and chez_b.json()
                    and chez_b.json()[0]["default_constraints"] == prefs_b)
        v(bool(intactes), "A ne MODIFIE pas les préférences de B "
                          "(vérifié chez B)", issue_de(chez_b))

        requests.delete(f"{base}/rest/v1/profiles?id=eq.{uid_b}",
                        headers=h(jeton_a), timeout=TEMPS_MAX)
        chez_b = requests.get(f"{base}/rest/v1/profiles?select=id",
                              headers=h(jeton_b, False), timeout=TEMPS_MAX)
        v(chez_b.status_code == 200 and len(chez_b.json()) == 1,
          "A ne SUPPRIME pas le profil de B (il est là chez B)",
          issue_de(chez_b))

        # ── 4. Portefeuilles et versions ──
        r = requests.post(f"{base}/rest/v1/portfolios", headers=h(jeton_a),
                          json={"user_id": uid_a, "name": "Mon équilibré"},
                          timeout=TEMPS_MAX)
        v(r.status_code in (200, 201), "A crée un portefeuille", issue_de(r))
        pf_a = r.json()[0]["id"] if r.status_code in (200, 201) else None

        alloc_v1 = {"BTC-USD": 0.5, "ETH-USD": 0.3, "SOL-USD": 0.2}
        r = requests.post(f"{base}/rest/v1/portfolio_versions", headers=h(jeton_a),
                          json={"portfolio_id": pf_a, "user_id": uid_a,
                                "version": 1, "risk_profile": "modere",
                                "horizon_days": 180, "capital_cents": 1000000,
                                "market_date": "2026-08-12",
                                "engine_version": "v2",
                                "allocation": alloc_v1,
                                "constraints": prefs_a},
                          timeout=TEMPS_MAX)
        v(r.status_code in (200, 201),
          "A enregistre la version 1 AVEC ses contraintes", issue_de(r))

        # Changer d'avis crée une VERSION, ne réécrit rien.
        r = requests.post(f"{base}/rest/v1/portfolio_versions", headers=h(jeton_a),
                          json={"portfolio_id": pf_a, "user_id": uid_a,
                                "version": 2, "risk_profile": "modere",
                                "horizon_days": 180, "capital_cents": 1000000,
                                "market_date": "2026-08-12",
                                "engine_version": "v2",
                                "allocation": {"BTC-USD": 0.7, "ETH-USD": 0.3},
                                "constraints": {"exclus": ["SOL-USD"]}},
                          timeout=TEMPS_MAX)
        v(r.status_code in (200, 201), "un changement crée une VERSION 2",
          issue_de(r))

        r = requests.get(f"{base}/rest/v1/portfolio_versions"
                         f"?portfolio_id=eq.{pf_a}&select=version,allocation"
                         "&order=version", headers=h(jeton_a, False),
                         timeout=TEMPS_MAX)
        hist = r.json() if r.status_code == 200 else []
        v(len(hist) == 2, "A retrouve son HISTORIQUE (2 versions)", issue_de(r))
        v(bool(hist) and hist[0]["allocation"] == alloc_v1,
          "la version 1 est INCHANGÉE après la 2", issue_de(r))

        # ⚠️ L'immuabilité : la tentative de réécriture doit être BLOQUÉE ou
        # VIDE, et surtout la donnée doit être intacte APRÈS.
        r = requests.patch(
            f"{base}/rest/v1/portfolio_versions"
            f"?portfolio_id=eq.{pf_a}&version=eq.1",
            headers=h(jeton_a), json={"allocation": {"BTC-USD": 0.99}},
            timeout=TEMPS_MAX)
        issue_patch = issue_de(r)
        relu = requests.get(f"{base}/rest/v1/portfolio_versions"
                            f"?portfolio_id=eq.{pf_a}&version=eq.1"
                            "&select=allocation", headers=h(jeton_a, False),
                            timeout=TEMPS_MAX)
        intacte = (relu.status_code == 200 and relu.json()
                   and relu.json()[0]["allocation"] == alloc_v1)
        v(bool(intacte), "une version historique ne se RÉÉCRIT pas "
                         "(donnée relue identique)", issue_patch)

        # ── 5. A contre l'historique de B ──
        r = requests.post(f"{base}/rest/v1/portfolios", headers=h(jeton_b),
                          json={"user_id": uid_b, "name": "Celui de B"},
                          timeout=TEMPS_MAX)
        pf_b = r.json()[0]["id"] if r.status_code in (200, 201) else None
        requests.post(f"{base}/rest/v1/portfolio_versions", headers=h(jeton_b),
                      json={"portfolio_id": pf_b, "user_id": uid_b,
                            "version": 1, "risk_profile": "prudent",
                            "horizon_days": 90, "market_date": "2026-08-12",
                            "engine_version": "v2",
                            "allocation": {"USDT-USD": 1.0}},
                      timeout=TEMPS_MAX)

        r = requests.get(f"{base}/rest/v1/portfolio_versions"
                         f"?portfolio_id=eq.{pf_b}&select=allocation",
                         headers=h(jeton_a, False), timeout=TEMPS_MAX)
        v(r.status_code == 200 and r.json() == [],
          "A ne lit PAS l'historique de B", issue_de(r))

        # ⚠️ L'usurpation : A poste l'user_id de B dans SON portefeuille.
        r = requests.post(f"{base}/rest/v1/portfolio_versions", headers=h(jeton_a),
                          json={"portfolio_id": pf_a, "user_id": uid_b,
                                "version": 3, "risk_profile": "modere",
                                "horizon_days": 180, "market_date": "2026-08-12",
                                "engine_version": "v2",
                                "allocation": {"BTC-USD": 1.0}},
                          timeout=TEMPS_MAX)
        corps = r.json() if r.status_code in (200, 201) else []
        v(bool(corps) and corps[0]["user_id"] == uid_a,
          "le user_id FORGÉ est ignoré, la ligne reste à A", issue_de(r))

        # A écrit dans le portefeuille de B → doit être BLOQUÉ, pas vide.
        r = requests.post(f"{base}/rest/v1/portfolio_versions", headers=h(jeton_a),
                          json={"portfolio_id": pf_b, "user_id": uid_a,
                                "version": 42, "risk_profile": "modere",
                                "horizon_days": 180, "market_date": "2026-08-12",
                                "engine_version": "v2",
                                "allocation": {"BTC-USD": 1.0}},
                          timeout=TEMPS_MAX)
        v(r.status_code >= 400, "A n'écrit PAS dans le portefeuille de B",
          issue_de(r))

        # ── 6. L'anonyme n'atteint rien ──
        r = requests.get(f"{base}/rest/v1/profiles?select=default_constraints",
                         headers={"apikey": anon}, timeout=TEMPS_MAX)
        v(r.status_code == 200 and r.json() == [],
          "anonyme : aucune préférence, aucune erreur", issue_de(r))

    finally:
        for uid in crees:
            try:
                requests.delete(f"{base}/auth/v1/admin/users/{uid}",
                                headers=admin, timeout=TEMPS_MAX)
            except requests.RequestException:
                print(f"  ⚠ utilisateur {uid} NON supprimé")
        if crees:
            print(f"  ({len(crees)} utilisateurs de test supprimés)")

    print()
    if v.echecs:
        print(f"{v.echecs} ÉCHEC(S) sur {v.total}.")
        return 1
    print(f"{v.total} contrôles de persistance verts contre le vrai Supabase.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
