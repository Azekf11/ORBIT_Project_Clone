"""Les contraintes de l'utilisateur, de l'ENTRÉE HTTP jusqu'aux poids.

`test_contraintes.py` prouve le moteur de bornes. Celui-ci prouve le CÂBLE :
ce que l'API accepte, ce qu'elle refuse, et — le contrôle qui compte le plus —
qu'une requête SANS contrainte produit exactement ce qu'elle produisait avant.

Hors ligne : `market_snapshot` et le rapport d'agents sont remplacés. On teste
le transport et les bornes, pas le réseau ni les chiffres publiés.
"""

import json
import pathlib
import unittest
from unittest import mock

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from backend.service import app as module_app

ACTIFS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]
ALLOCATION = {"BTC-USD": 0.50, "ETH-USD": 0.20, "SOL-USD": 0.12,
              "XRP-USD": 0.10, "USDT-USD": 0.08}


def _prix() -> pd.DataFrame:
    index = pd.date_range(end="2026-08-12", periods=200, freq="D")
    # Des séries lisses et distinctes : le but n'est pas de simuler un marché
    # mais de donner au garde-fou de quoi calculer sans lever.
    rng = np.random.default_rng(7)
    return pd.DataFrame(
        {t: 100 * np.cumprod(1 + rng.normal(0.0004, 0.02, len(index)))
         for t in ACTIFS}, index=index)


class BaseAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(module_app.app, raise_server_exceptions=False)
        rapport = {"allocation": ALLOCATION, "genere_le": "2026-08-12",
                   "date_analyse": "2026-08-12", "horizon_jours": 30,
                   "mode": "live", "fenetre_debut": "2026-02-12",
                   "fenetre_fin": "2026-08-12"}
        # ⚠️ Un VRAI fichier, pas `mock.patch("builtins.open")` : le patch
        # global intercepte TOUTE lecture faite pendant la requête — y compris
        # celles dont la route a besoin par ailleurs — et rend des erreurs qui
        # n'ont rien à voir avec ce qu'on teste. Payé une fois ici.
        import tempfile
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        chemin = pathlib.Path(dossier.name) / "agents_report.json"
        chemin.write_text(json.dumps(rapport))
        for patcheur in (
            mock.patch("backend.service.etat.market_snapshot",
                       return_value=(_prix(), {t: 1e9 for t in ACTIFS}, 30)),
            mock.patch("backend.service.fichiers.AGENTS_FILE", str(chemin)),
        ):
            patcheur.start()
            self.addCleanup(patcheur.stop)

    def demander(self, **corps):
        base = {"capital": 10000, "profil_risque": "modere",
                "horizon_jours": 180}
        base.update(corps)
        return self.client.post("/api/recommend", json=base)


class TestLaNonRegression(BaseAPI):
    """⚠️ Le contrôle qui autorisait à toucher cette route."""

    def test_sans_contraintes_les_poids_sont_IDENTIQUES(self):
        sans = self.demander()
        nul = self.demander(contraintes=None)
        vide = self.demander(contraintes={})
        self.assertEqual(sans.status_code, 200, sans.text[:200])
        a = sans.json()["poids"]
        for autre, nom in ((nul, "contraintes=null"), (vide, "contraintes={}")):
            with self.subTest(cas=nom):
                self.assertEqual(autre.status_code, 200)
                b = autre.json()["poids"]
                self.assertEqual(set(a), set(b))
                for ticker in a:
                    self.assertAlmostEqual(a[ticker], b[ticker], places=12)

    def test_les_hypotheses_portent_TOUJOURS_les_contraintes(self):
        """Même vides : leur absence et « aucune contrainte » sont deux choses
        différentes pour qui relit une allocation des mois plus tard."""
        r = self.demander()
        self.assertIn("contraintes_utilisateur", r.json()["hypotheses"])


class TestLesBornesAgissent(BaseAPI):
    def test_un_actif_exclu_NAPPARAIT_pas(self):
        r = self.demander(contraintes={"exclus": ["USDT-USD"]})
        self.assertEqual(r.status_code, 200, r.text[:200])
        poids = r.json()["poids"]
        self.assertAlmostEqual(poids.get("USDT-USD", 0.0), 0.0, places=9)
        # Et les MONTANTS suivent : un actif exclu ne doit pas recevoir un
        # centime par arrondi — c'est ce que l'utilisateur regarde.
        montants = r.json()["montants"]
        self.assertEqual(montants.get("USDT-USD", 0), 0)

    def test_un_maximum_est_tenu(self):
        r = self.demander(contraintes={"poids_max": {"BTC-USD": 0.10}})
        self.assertEqual(r.status_code, 200, r.text[:200])
        poids = r.json()["poids"]
        self.assertLessEqual(poids["BTC-USD"], 0.10 + 1e-9)

    def test_un_minimum_est_tenu(self):
        r = self.demander(contraintes={"poids_min": {"ETH-USD": 0.30}})
        self.assertEqual(r.status_code, 200, r.text[:200])
        poids = r.json()["poids"]
        self.assertGreaterEqual(poids["ETH-USD"], 0.30 - 1e-9)

    def test_le_capital_reste_EXACT_sous_contrainte(self):
        """La somme des montants doit tomber au centime, contrainte ou pas."""
        r = self.demander(capital=10000,
                          contraintes={"exclus": ["SOL-USD", "XRP-USD"]})
        total = sum(r.json()["montants"].values())
        self.assertAlmostEqual(total, 10000, places=2)

    def test_lexplication_DIT_que_les_bornes_ont_joue(self):
        r = self.demander(contraintes={"exclus": ["USDT-USD"]})
        texte = " ".join(r.json()["explication"]).lower()
        self.assertIn("bounds", texte)


class TestLimpossibleEstDECLARE(BaseAPI):
    def test_min_superieur_a_max_rend_409_avec_ses_conflits(self):
        r = self.demander(contraintes={"poids_min": {"BTC-USD": 0.70},
                                       "poids_max": {"BTC-USD": 0.20}})
        # 409 et non 400 : le corps est valide, c'est l'ensemble qui est vide.
        self.assertEqual(r.status_code, 409, r.text[:200])
        corps = r.json()
        self.assertIn("conflits", corps)
        self.assertTrue(any("BTC-USD" in c for c in corps["conflits"]))

    def test_aucun_portefeuille_nest_rendu_en_cas_de_conflit(self):
        """⚠️ Relâcher silencieusement une borne rendrait un portefeuille que
        l'utilisateur n'a PAS demandé, sous une étiquette prétendant le
        contraire. Rien ne sort."""
        r = self.demander(contraintes={"poids_min": {"BTC-USD": 0.9},
                                       "poids_max": {"BTC-USD": 0.1}})
        self.assertNotIn("poids", r.json())
        self.assertNotIn("montants", r.json())

    def test_tout_exclure_est_un_conflit_explicite(self):
        r = self.demander(contraintes={"exclus": ACTIFS})
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.json()["conflits"])

    def test_un_actif_inconnu_est_REFUSE(self):
        r = self.demander(contraintes={"exclus": ["DOGE-USD"]})
        self.assertEqual(r.status_code, 409)
        self.assertTrue(any("DOGE-USD" in c for c in r.json()["conflits"]))


class TestLesCorpsMalFormesRendent400(BaseAPI):
    def test_valeurs_non_finies_et_hors_bornes(self):
        for mauvais in ({"poids_max": {"BTC-USD": 1.5}},
                        {"poids_min": {"BTC-USD": -0.2}},
                        {"poids_max": {"BTC-USD": "beaucoup"}},
                        {"exclus": "USDT-USD"},
                        {"poids_max": []},
                        {"poids_maximum": {"BTC-USD": 0.2}}):
            with self.subTest(corps=str(mauvais)[:40]):
                r = self.demander(contraintes=mauvais)
                self.assertEqual(r.status_code, 400, r.text[:160])

    def test_le_400_ne_fuit_aucune_trace_technique(self):
        r = self.demander(contraintes={"poids_max": {"BTC-USD": 9.9}})
        texte = r.text.lower()
        for interdit in ("traceback", "file \"", "backend/", "line "):
            self.assertNotIn(interdit, texte)


if __name__ == "__main__":
    unittest.main()


class TestUneVersionEstREJOUABLE(BaseAPI):
    """STEP 6.5 : ce qu'une recommandation doit porter pour être sauvegardée
    et comprise plus tard — « ce portefeuille a été généré avec ces
    préférences, ce jour-là, par ce moteur »."""

    def test_la_reponse_porte_de_quoi_remplir_une_version(self):
        r = self.demander(contraintes={"exclus": ["USDT-USD"]})
        self.assertEqual(r.status_code, 200, r.text[:200])
        corps = r.json()
        h = corps["hypotheses"]
        # Les colonnes de `portfolio_versions` doivent toutes trouver leur
        # source dans cette réponse, sinon la sauvegarde INVENTE une valeur.
        self.assertIn("engine_version", h)
        self.assertIn("marche_arrete_le", h)        # market_date
        self.assertIn("contraintes_utilisateur", h)  # constraints
        self.assertTrue(corps["creee_le"])           # created_at
        self.assertTrue(corps["poids"])              # allocation
        self.assertTrue(corps["montants"])           # montants en euros
        self.assertIn("journal", corps["garde_fou"])  # guard_log

    def test_la_version_du_moteur_porte_les_parametres_DECISIFS(self):
        """⚠️ τ et le plafond de confiance changent les poids sans qu'une
        ligne de la couche HTTP ne bouge : une version qui ne les nomme pas
        ne se rejoue pas."""
        from backend import black_litterman as bl
        from backend.service import etat
        v = etat.version_du_moteur()
        self.assertIn(f"{bl.TAU_BLACK_LITTERMAN:g}", v)
        self.assertIn(f"{bl.CONFIANCE_MAX:g}", v)

    def test_deux_versions_du_meme_profil_partagent_le_moteur(self):
        """Ce qui distingue deux versions est la CONTRAINTE, pas le moteur —
        sinon comparer deux allocations d'un même utilisateur ne dirait rien."""
        a = self.demander(contraintes={"exclus": ["USDT-USD"]}).json()
        b = self.demander(contraintes={"poids_max": {"BTC-USD": 0.2}}).json()
        self.assertEqual(a["hypotheses"]["engine_version"],
                         b["hypotheses"]["engine_version"])
        self.assertNotEqual(a["hypotheses"]["contraintes_utilisateur"],
                            b["hypotheses"]["contraintes_utilisateur"])
