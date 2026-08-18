"""L'archive de marché — garder ce que le système a vu, sans rien risquer.

Elle répond à deux demandes qui se rejoignent : la rétention exige que les
données soient conservées sur la durée, et la priorité n°1 de la revue
(la provenance) est mesurée comme cassée en amont — les prix horodatés vus par
les agents sont stockés **0 fois sur 155**
(`docs/research/provenance-des-decisions.md`).

⚠️ Ce que ces tests protègent avant tout, c'est l'INNOCUITÉ. L'archive est un
effet de bord sur le chemin qui répond aux visiteurs : elle ne doit jamais
faire échouer une requête, jamais fabriquer une cotation, et jamais entrer
dans un calcul.

Aucun accès réseau : le transport est remplacé par un espion.
"""

import unittest
from unittest import mock

import numpy as np
import pandas as pd

from backend.service import archive_marche as arch


def _prix(valeurs=(100.0, 101.0, 102.5)):
    index = pd.date_range("2026-08-11", periods=len(valeurs), freq="D")
    return pd.DataFrame({"BTC-USD": list(valeurs),
                         "ETH-USD": [v / 2 for v in valeurs]}, index=index)


class TestCeQuiEstArchive(unittest.TestCase):
    """Une ligne par (date, actif) — et rien d'inventé."""

    def test_seule_la_DERNIERE_cotation_est_archivee(self):
        """Réécrire les 181 lignes de la fenêtre à chaque appel ferait 181
        écritures par jour pour en gagner UNE. La clé primaire les
        dédoublonnerait, mais le trafic serait bien réel."""
        lignes = arch.lignes_du_jour(_prix(), {"BTC-USD": 1e12}, "test")
        self.assertEqual({x["quote_date"] for x in lignes}, {"2026-08-13"})
        self.assertEqual(len(lignes), 2)

    def test_la_date_est_celle_de_la_COTATION_pas_de_la_collecte(self):
        """C'est elle qui indexe une série temporelle. Dater à la collecte
        ferait deux vérités pour un même jour de marché."""
        ligne = arch.lignes_du_jour(_prix(), None, "test")[0]
        self.assertEqual(ligne["quote_date"], "2026-08-13")

    def test_un_trou_de_cotation_nest_PAS_archive(self):
        """Un NaN n'est pas un prix : l'archiver fabriquerait une observation
        qui n'a pas eu lieu — principe n°1 du projet."""
        prix = _prix()
        prix.loc[prix.index[-1], "ETH-USD"] = np.nan
        tickers = {x["ticker"] for x in arch.lignes_du_jour(prix, None, "test")}
        self.assertEqual(tickers, {"BTC-USD"})

    def test_une_capitalisation_absente_donne_NULL_jamais_zero(self):
        """CoinGecko exige une clé ; sans elle on archive quand même les prix.
        Un zéro serait une donnée fabriquée, et il fausserait tout prior qui
        la lirait."""
        lignes = arch.lignes_du_jour(_prix(), None, "test")
        self.assertTrue(all(x["market_cap"] is None for x in lignes))

    def test_la_SOURCE_est_toujours_portee(self):
        """Sans elle, « d'où sort ce prix » n'a plus de réponse dès que la
        source change — et une archive invérifiable ne vaut rien."""
        for ligne in arch.lignes_du_jour(_prix(), None, "binance+kraken"):
            self.assertEqual(ligne["source"], "binance+kraken")

    def test_une_fenetre_vide_nemet_AUCUNE_ligne(self):
        self.assertEqual(arch.lignes_du_jour(pd.DataFrame(), None, "test"), [])
        self.assertEqual(arch.lignes_du_jour(None, None, "test"), [])


class TestLArchiveEstDESARMEEParDefaut(unittest.TestCase):
    """⚠️⚠️ Le test le plus important du fichier, et il vient d'un DÉGÂT RÉEL.

    La première version n'exigeait que `SUPABASE_URL` + `SUPABASE_SERVICE_KEY`.
    Or `backend/` charge `.env` à l'import : sur la machine de l'auteur ces
    variables SONT posées. Constaté en relisant la table de production —
    **la suite de tests hors ligne y avait écrit des fixtures**, datées
    `2099-01-01` à 110,00, à côté des vraies cotations. Dans une table dont
    l'argument est d'être une archive fiable.

    Le remède n'est pas une variable de plus : c'est le POINT D'APPEL, comme
    pour `prechauffage`. Seul `api.main()` arme.
    """

    def test_meme_avec_toutes_les_cles_larchive_est_inerte(self):
        with mock.patch.dict("os.environ", {"SUPABASE_URL": "https://x.test",
                                            "SUPABASE_SERVICE_KEY": "k"}):
            self.assertFalse(
                arch.disponible(),
                "L'archive écrit sans avoir été armée : la suite de tests "
                "repartirait dans la base de production.",
            )

    def test_une_fois_armee_elle_ecrit(self):
        """Le témoin inverse : sans lui, un `disponible()` qui rendrait
        toujours False passerait le test précédent en ne servant à rien."""
        try:
            arch.armer()
            with mock.patch.dict("os.environ", {"SUPABASE_URL": "https://x.test",
                                                "SUPABASE_SERVICE_KEY": "k"}):
                self.assertTrue(arch.disponible())
        finally:
            arch._armee = False

    def test_armee_mais_SANS_cles_elle_reste_inerte(self):
        try:
            arch.armer()
            with mock.patch.dict("os.environ", {"SUPABASE_URL": "",
                                                "SUPABASE_SERVICE_KEY": ""}):
                self.assertFalse(arch.disponible())
        finally:
            arch._armee = False

    def test_SEUL_le_point_dentree_reel_arme_larchive(self):
        import ast

        from backend import chemins

        def appels(fichier):
            with open(chemins.chemin(*fichier.split("/")), encoding="utf-8") as f:
                arbre = ast.parse(f.read())
            return {ast.unparse(n.func) for n in ast.walk(arbre)
                    if isinstance(n, ast.Call)}

        self.assertIn("archive_marche.armer", appels("backend/api.py"))
        for ailleurs in ("backend/service/app.py", "backend/service/etat.py"):
            with self.subTest(fichier=ailleurs):
                self.assertNotIn("archive_marche.armer", appels(ailleurs))


class TestLArchiveNeCassejamaisUneRequete(unittest.TestCase):
    """Elle est un effet de bord. Une panne d'archive ne doit jamais coûter
    une réponse à un visiteur — même règle que le journal des agents."""

    def test_sans_configuration_cest_un_NO_OP_silencieux(self):
        with mock.patch.object(arch, "disponible", lambda: False):
            self.assertEqual(arch.archiver([{"ticker": "BTC-USD"}]), 0)

    def test_une_panne_reseau_ne_leve_PAS(self):
        import requests
        with mock.patch.object(arch, "disponible", lambda: True), \
             mock.patch.dict("os.environ", {"SUPABASE_URL": "https://x.test",
                                            "SUPABASE_SERVICE_KEY": "k"}), \
             mock.patch.object(arch.requests, "post",
                               side_effect=requests.ConnectionError("coupé")):
            self.assertEqual(arch.archiver([{"ticker": "BTC-USD"}]), 0)

    def test_un_refus_du_serveur_ne_leve_PAS(self):
        reponse = mock.Mock(status_code=403)
        with mock.patch.object(arch, "disponible", lambda: True), \
             mock.patch.dict("os.environ", {"SUPABASE_URL": "https://x.test",
                                            "SUPABASE_SERVICE_KEY": "k"}), \
             mock.patch.object(arch.requests, "post", return_value=reponse):
            self.assertEqual(arch.archiver([{"ticker": "BTC-USD"}]), 0)

    def test_une_forme_de_donnee_INATTENDUE_ne_leve_pas_non_plus(self):
        """`archiver_instantane` est appelée depuis le chemin qui sert les
        visiteurs : elle absorbe tout."""
        self.assertEqual(arch.archiver_instantane("pas un DataFrame", None), 0)

    def test_le_corps_de_la_reponse_nest_JAMAIS_journalise(self):
        """PostgREST y renvoie des noms de colonnes, parfois un fragment de
        requête. Même règle que `budget_partage`."""
        reponse = mock.Mock(status_code=400, text="colonne secrète", )
        with mock.patch.object(arch, "disponible", lambda: True), \
             mock.patch.dict("os.environ", {"SUPABASE_URL": "https://x.test",
                                            "SUPABASE_SERVICE_KEY": "k"}), \
             mock.patch.object(arch.requests, "post", return_value=reponse), \
             mock.patch("builtins.print") as trace:
            arch.archiver([{"ticker": "BTC-USD"}])
        dit = " ".join(str(c) for c in trace.call_args_list)
        self.assertIn("400", dit)
        self.assertNotIn("colonne secrète", dit)


class TestLeTransport(unittest.TestCase):
    """L'écriture doit être REJOUABLE : deux collectes le même jour ne créent
    pas deux vérités."""

    def test_lecriture_est_un_UPSERT(self):
        reponse = mock.Mock(status_code=201)
        with mock.patch.object(arch, "disponible", lambda: True), \
             mock.patch.dict("os.environ", {"SUPABASE_URL": "https://x.test",
                                            "SUPABASE_SERVICE_KEY": "k"}), \
             mock.patch.object(arch.requests, "post", return_value=reponse) as poste:
            arch.archiver([{"ticker": "BTC-USD"}])
        entetes = poste.call_args.kwargs["headers"]
        self.assertIn("resolution=merge-duplicates", entetes["Prefer"])

    def test_la_cle_de_SERVICE_est_employee_et_jamais_la_cle_anonyme(self):
        """L'écriture est fermée à `anon` par la migration : passer la clé
        publique produirait un 401 silencieux, et l'archive serait vide sans
        que rien ne le dise."""
        reponse = mock.Mock(status_code=201)
        with mock.patch.object(arch, "disponible", lambda: True), \
             mock.patch.dict("os.environ", {"SUPABASE_URL": "https://x.test",
                                            "SUPABASE_SERVICE_KEY": "service-k",
                                            "SUPABASE_ANON_KEY": "anon-k"}), \
             mock.patch.object(arch.requests, "post", return_value=reponse) as poste:
            arch.archiver([{"ticker": "BTC-USD"}])
        entetes = poste.call_args.kwargs["headers"]
        self.assertEqual(entetes["apikey"], "service-k")
        self.assertNotIn("anon-k", str(entetes))

    def test_larchive_nentre_dans_AUCUN_calcul(self):
        """Elle écrit, elle ne lit pas. Brancher une archive en lecture le
        jour de son écriture changerait la source de chiffres affichés sans
        qu'aucune mesure ne le couvre."""
        import inspect
        import re

        source = inspect.getsource(arch)
        sans_commentaires = "\n".join(
            ligne for ligne in source.splitlines()
            if not ligne.lstrip().startswith("#")
        )
        for motif in (r"requests\.get\(", r"\bprior_de_marche\b", r"\bfetch_all_prices\b"):
            with self.subTest(motif=motif):
                self.assertIsNone(re.search(motif, sans_commentaires))


if __name__ == "__main__":
    unittest.main()
