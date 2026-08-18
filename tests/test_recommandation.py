"""L'objet recommandation et le portefeuille papier.

Ces deux modules sont les seuls du projet qui produisent un chiffre destiné à
être lu par quelqu'un qui n'est pas l'auteur — un montant en euros, un ordre
d'achat. Les erreurs y sont donc d'une autre nature : pas des biais
statistiques, mais des centimes qui manquent et des conventions qui ne
coïncident pas.

Deux tests portent l'essentiel :

  - la répartition du capital doit tomber **exactement** juste ;
  - le turnover du portefeuille papier doit être dans la MÊME unité que celui
    du backtest, contrôlé contre `compute_turnover` lui-même.
"""

import unittest

import numpy as np
import pandas as pd

from backend import black_litterman as bl
from backend import paper_portfolio as pp
from backend import recommendation as reco
from backend import risk

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "USDT-USD"]


def _marche(n=400, graine=11):
    rng = np.random.default_rng(graine)
    rb = rng.normal(0.0015, 0.030, n)
    series = {
        "BTC-USD": rb,
        "ETH-USD": 1.3 * rb + rng.normal(0, 0.018, n),
        "SOL-USD": 1.8 * rb + rng.normal(0, 0.030, n),
        "USDT-USD": rng.normal(0, 0.0003, n),
    }
    index = pd.date_range("2026-01-01", periods=n + 1, freq="D")
    return pd.DataFrame(
        {t: 100 * np.cumprod(np.concatenate([[1.0], 1 + r])) for t, r in series.items()},
        index=index,
    )


CONCENTREE = {"BTC-USD": 0.83, "ETH-USD": 0.05, "SOL-USD": 0.02, "USDT-USD": 0.10}


class TestRepartitionDuCapital(unittest.TestCase):
    """Un total qui ne tombe pas juste discrédite tout l'écran."""

    def test_la_somme_est_exacte_sur_des_cas_penibles(self):
        cas = [
            ({"A": 1 / 3, "B": 1 / 3, "C": 1 / 3}, 100.0),
            ({"A": 1 / 3, "B": 1 / 3, "C": 1 / 3}, 1000.01),
            ({"A": 0.4237, "B": 0.2891, "C": 0.1934, "D": 0.0938}, 5000.0),
            ({"A": 0.9999, "B": 0.0001}, 12345.67),
            ({"A": 1.0}, 0.03),
        ]
        for poids, capital in cas:
            montants = reco.repartir_capital(poids, capital)
            self.assertAlmostEqual(
                sum(montants.values()), capital, places=9,
                msg=f"poids {poids}, capital {capital}",
            )

    def test_la_repartition_est_deterministe(self):
        poids = {"A": 1 / 3, "B": 1 / 3, "C": 1 / 3}
        a = reco.repartir_capital(poids, 100.0)
        b = reco.repartir_capital(poids, 100.0)
        self.assertEqual(a, b)

    def test_les_poids_nont_pas_besoin_de_sommer_a_un(self):
        montants = reco.repartir_capital({"A": 2.0, "B": 1.0}, 300.0)
        self.assertAlmostEqual(montants["A"], 200.0, places=6)
        self.assertAlmostEqual(montants["B"], 100.0, places=6)

    def test_un_capital_nul_est_refuse(self):
        with self.assertRaises(ValueError):
            reco.repartir_capital({"A": 1.0}, 0.0)


class TestProfilUtilisateur(unittest.TestCase):

    def test_un_horizon_plus_court_que_le_rebalancement_est_refuse(self):
        """La recommandation serait périmée avant d'avoir servi."""
        with self.assertRaises(ValueError):
            reco.UserProfile(capital=1000, horizon_jours=10, rebalancement_jours=30)

    def test_un_profil_de_risque_inconnu_est_refuse(self):
        with self.assertRaises(ValueError):
            reco.UserProfile(capital=1000, profil_risque="temeraire")

    def test_le_profil_se_traduit_en_contraintes_chiffrees(self):
        """Le seul endroit où « appétit au risque » devient des nombres."""
        profil = reco.UserProfile(capital=1000, profil_risque="prudent")
        self.assertEqual(profil.limites.nom, "prudent")
        self.assertLess(
            profil.limites.volatilite_annualisee_max,
            reco.UserProfile(capital=1000, profil_risque="offensif")
            .limites.volatilite_annualisee_max,
        )


class TestConstructionDeRecommandation(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.prix = _marche()
        cls.profil = reco.UserProfile(capital=5000, profil_risque="modere", horizon_jours=180)
        cls.reco = reco.construire(
            profil=cls.profil, poids_optimiseur=CONCENTREE,
            hypotheses={"campagne": "v2"}, creee_le="2026-01-05", prices=cls.prix,
        )

    def test_lutilisateur_ne_voit_jamais_une_allocation_non_bornee(self):
        """Le garde-fou passe AVANT l'utilisateur, jamais après."""
        limites = self.profil.limites
        for t, w in self.reco.poids.items():
            if t not in risk.STABLECOINS:
                self.assertLessEqual(w, limites.poids_max_par_actif + 1e-6, t)

    def test_les_montants_somment_au_capital(self):
        self.assertAlmostEqual(
            sum(self.reco.montants.values()), self.profil.capital, places=6
        )

    def test_les_hypotheses_sont_toujours_attachees(self):
        """L'histoire du projet est une suite de chiffres périmés qui ont
        circulé. Une recommandation lisible sans ses hypothèses répéterait
        l'erreur, cette fois devant un utilisateur."""
        for cle in ("campagne", "profil_risque", "limites_appliquees",
                    "contraintes_de_marche_verifiees", "execution_automatique"):
            self.assertIn(cle, self.reco.hypotheses)
        self.assertIs(self.reco.hypotheses["execution_automatique"], False)

    def test_le_garde_fou_est_explique_a_lutilisateur(self):
        """Un poids ramené de 83 % à 45 % doit être justifié, pas subi."""
        # Traduit avec la couche produit : ces phrases sont AFFICHÉES par les
        # quatre clients, qui sont en anglais. Ce que le test protège est
        # inchangé — une correction du garde-fou doit apparaître dans
        # l'explication, pas seulement dans un champ technique.
        self.assertTrue(any("Risk constraint applied" in e for e in self.reco.explication))

    def test_lidentifiant_est_reproductible(self):
        jumelle = reco.construire(
            profil=self.profil, poids_optimiseur=CONCENTREE,
            hypotheses={"campagne": "v2"}, creee_le="2026-01-05", prices=self.prix,
        )
        self.assertEqual(jumelle.identifiant, self.reco.identifiant)

    def test_les_actifs_non_autorises_sont_ecartes(self):
        profil = reco.UserProfile(
            capital=5000, actifs_autorises=["BTC-USD", "USDT-USD"],
        )
        r = reco.construire(
            profil=profil, poids_optimiseur=CONCENTREE,
            hypotheses={}, creee_le="2026-01-05", prices=self.prix,
        )
        self.assertEqual(set(r.poids), {"BTC-USD", "USDT-USD"})

    def test_un_filtrage_qui_ne_laisse_rien_est_refuse(self):
        profil = reco.UserProfile(capital=5000, actifs_autorises=["DOGE-USD"])
        with self.assertRaises(ValueError):
            reco.construire(profil=profil, poids_optimiseur=CONCENTREE,
                            hypotheses={}, creee_le="2026-01-05")

    def test_sans_prix_on_annonce_que_le_marche_na_pas_ete_verifie(self):
        r = reco.construire(profil=self.profil, poids_optimiseur=CONCENTREE,
                            hypotheses={}, creee_le="2026-01-05")
        self.assertFalse(r.hypotheses["contraintes_de_marche_verifiees"])
        self.assertIsNone(r.risque)


class TestCycleDeVie(unittest.TestCase):

    def _reco(self):
        return reco.construire(
            profil=reco.UserProfile(capital=1000), poids_optimiseur=CONCENTREE,
            hypotheses={}, creee_le="2026-01-05",
        )

    def test_le_chemin_normal_fonctionne(self):
        r = self._reco()
        r.transition("acceptee", horodatage="t1")
        r.transition("suivie", horodatage="t2")
        r.transition("rebalancement_du", horodatage="t3")
        self.assertEqual(r.etat, "rebalancement_du")
        self.assertEqual(len(r.historique), 3)

    def test_une_transition_interdite_leve(self):
        r = self._reco()
        r.transition("refusee", horodatage="t1")
        with self.assertRaises(reco.EtatInvalide):
            r.transition("suivie", horodatage="t2")

    def test_lexecution_nexiste_pas_comme_etat(self):
        """Ce n'est pas un oubli : le système n'exécute aucun ordre."""
        self.assertNotIn("executee", reco.ETATS)
        for cibles in reco.TRANSITIONS.values():
            self.assertNotIn("executee", cibles)

    def test_lhistorique_conserve_chaque_pas(self):
        r = self._reco()
        r.transition("acceptee", horodatage="t1", note="validée par l'utilisateur")
        self.assertEqual(r.historique[0]["de"], "en_attente")
        self.assertEqual(r.historique[0]["note"], "validée par l'utilisateur")

    def test_une_modification_est_reevaluee_par_le_garde_fou(self):
        """On n'empêche pas l'utilisateur ; on refuse de lui cacher les
        conséquences."""
        prix = _marche()
        r = reco.construire(
            profil=reco.UserProfile(capital=1000, profil_risque="prudent"),
            poids_optimiseur=CONCENTREE, hypotheses={}, creee_le="2026-01-05", prices=prix,
        )
        modifiee = reco.modifier(r, {"BTC-USD": 1.0}, horodatage="t2", prices=prix)
        self.assertEqual(modifiee.etat, "modifiee")
        self.assertLessEqual(modifiee.poids["BTC-USD"], 0.35 + 1e-6)
        self.assertEqual(modifiee.hypotheses["recommandation_initiale"], r.identifiant)


class TestPortefeuillePapier(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.prix = _marche()
        profil = reco.UserProfile(capital=10000, profil_risque="modere", horizon_jours=180)
        cls.reco = reco.construire(
            profil=profil, poids_optimiseur=CONCENTREE,
            hypotheses={"campagne": "v2"}, creee_le="2026-01-05", prices=cls.prix,
        )
        cls.reco.transition("acceptee", horodatage="2026-01-05")

    def _ouvrir(self):
        return pp.ouvrir(recommandation=self.reco, prices=self.prix, date="2026-01-05")

    def test_les_frais_dentree_sont_comptes(self):
        """Un portefeuille papier gratuit à l'ouverture flatterait la
        stratégie de la totalité de son premier turnover."""
        pf = self._ouvrir()
        self.assertAlmostEqual(pf.frais_cumules, 10000 * pp.COUT_TOTAL, places=6)

    def test_une_recommandation_non_acceptee_ne_peut_pas_ouvrir(self):
        r = reco.construire(profil=reco.UserProfile(capital=1000),
                            poids_optimiseur=CONCENTREE, hypotheses={}, creee_le="2026-01-05")
        with self.assertRaises(ValueError):
            pp.ouvrir(recommandation=r, prices=self.prix, date="2026-01-05")

    def test_a_louverture_la_derive_est_nulle(self):
        pf = self._ouvrir()
        etat = pp.evaluer(pf, self.prix, "2026-01-05")
        self.assertLess(etat["derive_totale"], 1e-9)

    def test_la_derive_apparait_ensuite_toute_seule(self):
        pf = self._ouvrir()
        etat = pp.evaluer(pf, self.prix, "2026-02-04")
        self.assertGreater(etat["derive_totale"], 0.0)

    def test_le_declencheur_est_calendaire_pas_la_derive(self):
        """La bande morte a été testée et réfutée : la ressusciter ici la
        réintroduirait en silence dans le produit."""
        pf = self._ouvrir()
        avant = pp.evaluer(pf, self.prix, "2026-01-25")     # J+20
        apres = pp.evaluer(pf, self.prix, "2026-02-04")     # J+30
        self.assertFalse(avant["rebalancement_du"])
        self.assertTrue(apres["rebalancement_du"])
        self.assertEqual(avant["jours_avant_rebalancement"], 10)

    def test_les_ordres_se_compensent(self):
        """Un rebalancement ne fait pas entrer ni sortir d'argent."""
        pf = self._ouvrir()
        ordres = pp.ordres_de_rebalancement(pf, self.prix, "2026-02-04")
        self.assertAlmostEqual(sum(ordres["ordres"].values()), 0.0, places=6)

    def test_le_turnover_est_dans_la_meme_unite_que_le_backtest(self):
        """LE contrôle de ce module.

        `compute_turnover` du backtest somme les écarts absolus SANS diviser
        par deux : les 58,8 % publiés sont dans cette unité. Rapporter ici la
        moitié ferait croire à un portefeuille deux fois plus sage que le
        backtest, à comportement identique.
        """
        pf = self._ouvrir()
        cibles = {"BTC-USD": 0.40, "ETH-USD": 0.25, "SOL-USD": 0.05, "USDT-USD": 0.30}
        ordres = pp.ordres_de_rebalancement(pf, self.prix, "2026-02-04", nouveaux_poids=cibles)
        etat = pp.evaluer(pf, self.prix, "2026-02-04")

        attendu = bl.compute_turnover(
            etat["poids_actuels"], cibles,
            {t: 0.0 for t in etat["poids_actuels"]}, list(etat["poids_actuels"]),
        )
        self.assertAlmostEqual(ordres["turnover"], attendu, places=9)

    def test_le_cout_est_celui_du_backtest(self):
        pf = self._ouvrir()
        cibles = {"BTC-USD": 0.40, "ETH-USD": 0.25, "SOL-USD": 0.05, "USDT-USD": 0.30}
        ordres = pp.ordres_de_rebalancement(pf, self.prix, "2026-02-04", nouveaux_poids=cibles)
        attendu = ordres["turnover"] * (bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE)
        self.assertAlmostEqual(ordres["cout_en_pourcentage"], attendu, places=9)

    def test_le_bareme_est_le_meme_que_celui_du_backtest(self):
        self.assertAlmostEqual(
            pp.COUT_TOTAL, bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE, places=12
        )

    def test_apres_rebalancement_la_derive_repart_de_zero(self):
        pf = self._ouvrir()
        cibles = {"BTC-USD": 0.40, "ETH-USD": 0.25, "SOL-USD": 0.05, "USDT-USD": 0.30}
        pf = pp.appliquer_rebalancement(pf, self.prix, "2026-02-04", cibles)
        etat = pp.evaluer(pf, self.prix, "2026-02-04")
        self.assertLess(etat["derive_totale"], 1e-9)
        self.assertEqual(etat["jours_avant_rebalancement"], 30)

    def test_les_frais_saccumulent(self):
        pf = self._ouvrir()
        entree = pf.frais_cumules
        pf = pp.appliquer_rebalancement(
            pf, self.prix, "2026-02-04",
            {"BTC-USD": 0.40, "ETH-USD": 0.25, "SOL-USD": 0.05, "USDT-USD": 0.30},
        )
        self.assertGreater(pf.frais_cumules, entree)

    def test_aucune_fuite_du_futur_dans_la_valorisation(self):
        """Le principe n°2 vaut aussi ici : on ne lit jamais un prix postérieur.

        On valorise à une date, puis on tronque la série juste après cette
        date : la valeur doit être identique. Si le code prenait le prix le
        plus proche, y compris postérieur, les deux différeraient.
        """
        pf = self._ouvrir()
        date = "2026-02-04"
        complet = pp.evaluer(pf, self.prix, date)
        tronque = pp.evaluer(pf, self.prix.loc[:date], date)
        self.assertAlmostEqual(complet["valeur"], tronque["valeur"], places=9)

    def test_une_date_anterieure_a_la_serie_est_refusee(self):
        pf = self._ouvrir()
        with self.assertRaises(pp.PrixIndisponible):
            pp.evaluer(pf, self.prix, "2020-01-01")


class TestProjectionDeLhorizon(unittest.TestCase):
    """L'horizon de détention doit CHANGER un calcul.

    C'est la règle écrite dans `UserProfile` — une question dont la réponse ne
    change aucun calcul est une question qu'il ne faut pas poser — et l'horizon
    la violait : demandé, validé, stocké, haché dans l'identifiant, absent de
    tout calcul. Constaté par un utilisateur : changer « 180 jours » en
    « 1 an » ne modifiait pas un chiffre à l'écran.

    Ce qu'il décide désormais : le nombre de rebalancements à venir, donc le
    coût de friction cumulé — au turnover moyen publié et au barème du projet,
    fournis par l'appelant depuis leurs sources.
    """

    def _profil(self, horizon):
        return reco.UserProfile(capital=5000, horizon_jours=horizon)

    def test_le_nombre_de_rebalancements_suit_lhorizon(self):
        for horizon, attendu in ((90, 3), (180, 6), (365, 12)):
            with self.subTest(horizon=horizon):
                p = reco.projeter_lhorizon(self._profil(horizon), 0.5, 0.0015)
                self.assertEqual(p["rebalancements_prevus"], attendu)
                self.assertEqual(p["jours"], horizon)

    def test_la_friction_est_le_produit_exact_des_trois_facteurs(self):
        p = reco.projeter_lhorizon(self._profil(180), 0.5878, 0.0015)
        self.assertAlmostEqual(p["friction_estimee"]["cout_cumule_pct"],
                               round(6 * 0.5878 * 0.0015 * 100, 3))
        # Le coût est une PERTE exprimée positive, comme la VaR : c'est à
        # l'affichage de poser le signe.
        self.assertGreater(p["friction_estimee"]["cout_cumule_pct"], 0)

    def test_sans_turnover_lestimation_est_ABSENTE_pas_nulle(self):
        """Un zéro inventé ferait passer un horizon long pour gratuit — c'est
        exactement le repli silencieux que `strict_mode` interdit partout."""
        p = reco.projeter_lhorizon(self._profil(180))
        self.assertIsNone(p["friction_estimee"])
        # Le reste de la projection survit : le nombre de rebalancements ne
        # dépend d'aucune donnée de marché.
        self.assertEqual(p["rebalancements_prevus"], 6)

    def test_ce_que_lhorizon_ne_change_pas_est_une_DONNEE(self):
        """`ne_change_pas_lallocation` voyage avec la projection : une
        interface qui oublierait de le dire le retrouve dans la réponse."""
        p = reco.projeter_lhorizon(self._profil(90), 0.5, 0.0015)
        self.assertIs(p["ne_change_pas_lallocation"], True)

    def test_construire_embarque_la_projection_dans_les_hypotheses(self):
        """La fonction peut exister sans être branchée — le mode de panne le
        plus probable, qu'aucun des tests ci-dessus ne verrait."""
        r = reco.construire(
            profil=self._profil(365),
            poids_optimiseur={"BTC-USD": 0.7, "USDT-USD": 0.3},
            hypotheses={},
            creee_le="2026-08-06",
            turnover_par_rebalancement=0.5878,
            bareme_tout_compris=0.0015,
        )
        h = r.hypotheses["horizon"]
        self.assertEqual(h["rebalancements_prevus"], 12)
        self.assertIsNotNone(h["friction_estimee"])
        # L'hypothèse voyage avec le chiffre : une estimation sans son
        # hypothèse se lit comme une mesure.
        self.assertIn("v2", h["friction_estimee"]["hypothese"])


if __name__ == "__main__":
    unittest.main()
