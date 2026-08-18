"""L'isolation prouvée à travers la PILE RÉELLE de Supabase.

`isolation.sql` prouve les politiques contre un Postgres nu, avec un
`auth.uid()` que J'AI écrit. C'est un calque : utile, rapide, hors ligne — et
il ne dit rien de la vraie fonction de Supabase, du vrai rôle `authenticated`,
ni de la façon dont PostgREST transporte les claims. Supposer que les deux
coïncident serait exactement le genre d'hypothèse jamais écrite qui a déjà
coûté une soirée à ce projet (la position réseau et Binance).

Ce fichier exerce donc le chemin COMPLET, comme le fera le produit :

    signup/signin (GoTrue) → JWT signé ES256 → PostgREST → RLS → Postgres

Deux utilisateurs éphémères sont créés, leurs jetons obtenus, puis A tente
tout ce qu'il ne doit pas pouvoir faire sur les données de B. Les comptes sont
supprimés à la fin, en `finally` — un script interrompu ne doit pas laisser
des utilisateurs de test dans une base de développement.

Aucun secret n'est imprimé. Lancement :

    python3 -m supabase.tests.isolation_reelle      (depuis la racine)
"""

import os
import pathlib
import secrets
import sys

import requests

RACINE = pathlib.Path(__file__).resolve().parents[2]
TEMPS_MAX = 20


def _charger_env() -> dict:
    """Lit `.env` sans dépendre de python-dotenv ni polluer l'environnement.

    Le premier fichier qui déclare `SUPABASE_URL` gagne. Ce script est un
    outil de vérification lancé à la main contre un vrai projet Supabase : il
    ne fait pas partie de la suite hors ligne et n'a aucune raison de tirer
    une dépendance pour lire quatre lignes.
    """
    valeurs = {}
    for dossier in [RACINE, *RACINE.parents]:
        fichier = dossier / ".env"
        if not fichier.exists():
            continue
        trouvees = {}
        for ligne in fichier.read_text().splitlines():
            if ligne.startswith("SUPABASE_") and "=" in ligne:
                cle, _, val = ligne.partition("=")
                trouvees[cle.strip()] = val.strip().strip('"').strip("'")
        if trouvees.get("SUPABASE_URL"):
            valeurs = trouvees
            break
    for cle in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_KEY"):
        valeurs.setdefault(cle, os.environ.get(cle, ""))
    manquantes = [c for c, v in valeurs.items() if not v]
    if manquantes:
        raise SystemExit(f"Variables absentes : {', '.join(sorted(manquantes))}")
    return valeurs


class Verdicts:
    """Compte les contrôles. Un contrôle sans verdict n'est PAS un succès —
    la leçon des tests SQL : l'absence de verdict n'est pas un verdict."""

    def __init__(self):
        self.echecs = 0
        self.total = 0

    def __call__(self, condition: bool, libelle: str):
        self.total += 1
        if condition:
            print(f"  OK    {libelle}")
        else:
            self.echecs += 1
            print(f"  ÉCHEC {libelle}")


def main() -> int:
    env = _charger_env()
    base = env["SUPABASE_URL"].rstrip("/")
    anon, service = env["SUPABASE_ANON_KEY"], env["SUPABASE_SERVICE_KEY"]
    admin = {"apikey": service, "Authorization": f"Bearer {service}"}
    v = Verdicts()
    crees: list = []

    def creer(nom: str) -> tuple:
        """Crée un utilisateur confirmé puis récupère son VRAI jeton.

        `email_confirm: true` évite d'attendre un courriel — c'est la seule
        concession, et elle ne touche pas ce qu'on mesure (l'autorisation).
        """
        courriel = f"orbit-test-{nom}-{secrets.token_hex(4)}@example.test"
        motdepasse = secrets.token_urlsafe(18)
        r = requests.post(f"{base}/auth/v1/admin/users", headers=admin, timeout=TEMPS_MAX,
                          json={"email": courriel, "password": motdepasse,
                                "email_confirm": True})
        r.raise_for_status()
        uid = r.json()["id"]
        crees.append(uid)
        j = requests.post(f"{base}/auth/v1/token?grant_type=password",
                          headers={"apikey": anon}, timeout=TEMPS_MAX,
                          json={"email": courriel, "password": motdepasse})
        j.raise_for_status()
        return uid, j.json()["access_token"]

    def entete(jeton: str) -> dict:
        return {"apikey": anon, "Authorization": f"Bearer {jeton}",
                "Content-Type": "application/json"}

    try:
        uid_a, jeton_a = creer("a")
        uid_b, jeton_b = creer("b")
        v(uid_a != uid_b, "deux utilisateurs distincts, jetons obtenus")

        # ── B se constitue des données ──
        r = requests.post(f"{base}/rest/v1/portfolios",
                          headers={**entete(jeton_b), "Prefer": "return=representation"},
                          json={"user_id": uid_b, "name": "Portefeuille de B"},
                          timeout=TEMPS_MAX)
        v(r.status_code in (200, 201), f"B crée son portefeuille (HTTP {r.status_code})")
        portefeuille_b = r.json()[0]["id"] if r.status_code in (200, 201) else None

        r = requests.post(f"{base}/rest/v1/portfolio_versions",
                          headers={**entete(jeton_b), "Prefer": "return=representation"},
                          json={"portfolio_id": portefeuille_b, "user_id": uid_b,
                                "version": 1, "risk_profile": "modere",
                                "horizon_days": 180, "market_date": "2026-08-12",
                                "engine_version": "v2",
                                "allocation": {"BTC-USD": 0.6, "USDT-USD": 0.4}},
                          timeout=TEMPS_MAX)
        v(r.status_code in (200, 201), f"B enregistre une version (HTTP {r.status_code})")

        # ── A chez lui : le produit doit MARCHER ──
        r = requests.post(f"{base}/rest/v1/portfolios",
                          headers={**entete(jeton_a), "Prefer": "return=representation"},
                          json={"user_id": uid_a, "name": "Portefeuille de A"},
                          timeout=TEMPS_MAX)
        v(r.status_code in (200, 201), f"A crée le sien (HTTP {r.status_code})")
        portefeuille_a = r.json()[0]["id"] if r.status_code in (200, 201) else None

        r = requests.get(f"{base}/rest/v1/portfolios?select=id,name",
                         headers=entete(jeton_a), timeout=TEMPS_MAX)
        lignes = r.json() if r.status_code == 200 else []
        v(len(lignes) == 1 and lignes[0]["id"] == portefeuille_a,
          f"A ne voit QUE le sien ({len(lignes)} ligne(s))")

        # ── A contre B : tout doit échouer ──
        r = requests.get(f"{base}/rest/v1/portfolios?id=eq.{portefeuille_b}",
                         headers=entete(jeton_a), timeout=TEMPS_MAX)
        v(r.status_code == 200 and r.json() == [], "A ne LIT pas le portefeuille de B")

        # ⚠️ Les deux contrôles suivants se vérifient CHEZ B, pas sur le code
        # de retour de A. Sous RLS, un UPDATE ou un DELETE qui ne touche
        # aucune ligne rend 204 sans corps — indistinguable d'un succès si on
        # juge la réponse. Ma première version testait `r.content`, donc elle
        # rendait « vrai » dès que le corps était vide : une assertion vide de
        # sens sur le geste le plus important du fichier.
        requests.patch(f"{base}/rest/v1/portfolios?id=eq.{portefeuille_b}",
                       headers={**entete(jeton_a), "Prefer": "return=representation"},
                       json={"name": "volé par A"}, timeout=TEMPS_MAX)
        chez_b = requests.get(
            f"{base}/rest/v1/portfolios?select=name&id=eq.{portefeuille_b}",
            headers=entete(jeton_b), timeout=TEMPS_MAX)
        noms = ([ligne["name"] for ligne in chez_b.json()]
                if chez_b.status_code == 200 else [])
        v(noms == ["Portefeuille de B"],
          f"A ne MODIFIE pas le portefeuille de B (vérifié chez B : {noms})")

        requests.delete(f"{base}/rest/v1/portfolios?id=eq.{portefeuille_b}",
                        headers={**entete(jeton_a), "Prefer": "return=representation"},
                        timeout=TEMPS_MAX)
        chez_b = requests.get(
            f"{base}/rest/v1/portfolios?select=id&id=eq.{portefeuille_b}",
            headers=entete(jeton_b), timeout=TEMPS_MAX)
        v(chez_b.status_code == 200 and len(chez_b.json()) == 1,
          "A ne SUPPRIME pas le portefeuille de B (il est toujours là chez B)")

        r = requests.get(f"{base}/rest/v1/portfolio_versions?select=allocation",
                         headers=entete(jeton_a), timeout=TEMPS_MAX)
        v(r.status_code == 200 and r.json() == [],
          "A ne lit AUCUNE allocation de B")

        # ⚠️ L'attaque qui compte : A écrit dans le portefeuille de B.
        r = requests.post(f"{base}/rest/v1/portfolio_versions",
                          headers={**entete(jeton_a), "Prefer": "return=representation"},
                          json={"portfolio_id": portefeuille_b, "user_id": uid_a,
                                "version": 99, "risk_profile": "injecte",
                                "horizon_days": 180, "market_date": "2026-08-12",
                                "engine_version": "v2", "allocation": {"BTC-USD": 1.0}},
                          timeout=TEMPS_MAX)
        v(r.status_code >= 400, f"A n'écrit PAS chez B (HTTP {r.status_code})")

        # ⚠️ A ment sur son identité : il poste l'user_id de B chez LUI.
        # Le déclencheur doit imposer le vrai propriétaire.
        r = requests.post(f"{base}/rest/v1/portfolio_versions",
                          headers={**entete(jeton_a), "Prefer": "return=representation"},
                          json={"portfolio_id": portefeuille_a, "user_id": uid_b,
                                "version": 1, "risk_profile": "modere",
                                "horizon_days": 180, "market_date": "2026-08-12",
                                "engine_version": "v2", "allocation": {"BTC-USD": 1.0}},
                          timeout=TEMPS_MAX)
        corps = r.json() if r.status_code in (200, 201) else []
        v(bool(corps) and corps[0]["user_id"] == uid_a,
          "le user_id envoyé par le client est IGNORÉ (déclencheur)")

        # ── Append-only à travers l'API ──
        r = requests.patch(
            f"{base}/rest/v1/portfolio_versions?portfolio_id=eq.{portefeuille_a}",
            headers={**entete(jeton_a), "Prefer": "return=representation"},
            json={"allocation": {"BTC-USD": 0.99}}, timeout=TEMPS_MAX)
        inchange = requests.get(
            f"{base}/rest/v1/portfolio_versions?select=allocation"
            f"&portfolio_id=eq.{portefeuille_a}",
            headers=entete(jeton_a), timeout=TEMPS_MAX)
        alloc = inchange.json()[0]["allocation"] if inchange.status_code == 200 and inchange.json() else {}
        v(alloc.get("BTC-USD") == 1.0, "une version ne se réécrit pas")

        # ── L'anonyme ne voit rien, et ne provoque aucune erreur ──
        r = requests.get(f"{base}/rest/v1/portfolios?select=id",
                         headers={"apikey": anon}, timeout=TEMPS_MAX)
        v(r.status_code == 200 and r.json() == [],
          f"anonyme : aucune ligne, aucune erreur (HTTP {r.status_code})")

        # ── demo_runs hors de portée d'un client ──
        # Depuis 0003, le DROIT est révoqué : la réponse attendue n'est plus
        # « 200 avec zéro ligne » mais un REFUS. Une table de budget ne doit
        # pas même figurer dans le schéma exposé.
        r = requests.get(f"{base}/rest/v1/demo_runs?select=id",
                         headers=entete(jeton_a), timeout=TEMPS_MAX)
        v(r.status_code >= 400,
          f"demo_runs REFUSÉE au client, pas seulement vide (HTTP {r.status_code})")

    finally:
        # En `finally` : un script tué ne doit pas laisser des comptes de test
        # dans une base réelle. La suppression cascade sur toutes leurs données.
        for uid in crees:
            try:
                requests.delete(f"{base}/auth/v1/admin/users/{uid}",
                                headers=admin, timeout=TEMPS_MAX)
            except requests.RequestException:
                print(f"  ⚠ utilisateur {uid} NON supprimé — à retirer à la main")
        if crees:
            print(f"  ({len(crees)} utilisateurs de test supprimés)")

    print()
    if v.echecs:
        print(f"{v.echecs} ÉCHEC(S) sur {v.total} — l'isolation est rompue.")
        return 1
    print(f"{v.total} contrôles verts contre la pile RÉELLE de Supabase.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
