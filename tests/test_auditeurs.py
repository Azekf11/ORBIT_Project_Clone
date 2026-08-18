"""Les vérifications déterministes des agents auditeurs.

Principe du module audité : le contrôle appartient au code, la pédagogie au
modèle. Un LLM à qui on demande « vérifie ces données » invente des problèmes
ou en manque ; un LLM à qui on donne la liste des écarts mesurés produit une
lecture fiable.

Ces tests portent donc sur la partie code — celle qui décide s'il y a un
problème. Ce que le modèle en rédige ensuite n'est pas testable hors ligne,
et n'a pas à l'être : il ne peut rien signaler qu'on ne lui ait transmis.
"""

import unittest

import numpy as np
import pandas as pd

from backend.agents import auditors
from backend.agents.auditors import check_calculations, check_data_integrity
from backend.agents.schemas import AuditReport


def _prix(n=400, graine=7):
    rng = np.random.default_rng(graine)
    rb = rng.normal(0.001, 0.030, n)
    series = {
        "BTC-USD": rb,
        "ETH-USD": 1.3 * rb + rng.normal(0, 0.018, n),
        "SOL-USD": 1.8 * rb + rng.normal(0, 0.030, n),
        "USDT-USD": rng.normal(0, 0.0003, n),
    }
    index = pd.date_range("2025-01-01", periods=n + 1, freq="D")
    return pd.DataFrame(
        {t: 100 * np.cumprod(np.concatenate([[1.0], 1 + r])) for t, r in series.items()},
        index=index,
    )


VUES = {t: {"vue_pct": 3.0, "confiance": 0.7}
        for t in ("BTC-USD", "ETH-USD", "SOL-USD", "USDT-USD")}


def _titres(constats, severite=None):
    return [c["titre"] for c in constats if severite is None or c["severite"] == severite]


class TestAuditDesDonnees(unittest.TestCase):

    def test_des_dates_en_desordre_sont_critiques(self):
        prix = _prix(100).sort_index(ascending=False)
        constats = check_data_integrity(prix, "2025-05-01")
        self.assertIn("Dates en désordre", _titres(constats, "critique"))

    def test_un_trou_dans_la_serie_est_signale(self):
        """Les cryptos cotent 7j/7 : un jour absent est une donnée manquante,
        pas une fermeture de marché."""
        prix = _prix(100).drop(index=pd.Timestamp("2025-02-01"))
        constats = check_data_integrity(prix, "2025-05-01")
        self.assertIn("Jours manquants", _titres(constats, "avertissement"))

    def test_une_serie_propre_ne_declenche_aucune_alerte(self):
        """Symétrique indispensable : sans lui, un audit qui crie toujours
        passerait pour vigilant."""
        constats = check_data_integrity(_prix(200), "2025-07-20")
        self.assertEqual(_titres(constats, "critique"), [])

    def test_un_decrochage_du_stablecoin_est_signale(self):
        prix = _prix(200)
        prix.loc[prix.index[50], "USDT-USD"] = 0.90     # −10 % de parité
        constats = check_data_integrity(prix, "2025-07-20")
        self.assertIn("Décrochage de l'USDT", _titres(constats, "avertissement"))

    def test_des_donnees_en_retard_sont_signalees(self):
        prix = _prix(100)
        constats = check_data_integrity(prix, "2026-01-01")
        self.assertIn("Données en retard", _titres(constats, "avertissement"))


class TestAuditDesCalculs(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.prix = _prix()

    def test_une_somme_de_poids_fausse_est_critique(self):
        constats = check_calculations(
            weights={"BTC-USD": 0.5, "ETH-USD": 0.2}, consolidated_views=VUES,
            prices=self.prix, horizon_days=30, usdt_max_weight=0.30,
        )
        self.assertIn("Somme des poids incorrecte", _titres(constats, "critique"))

    def test_un_poids_negatif_est_critique(self):
        constats = check_calculations(
            weights={"BTC-USD": 1.2, "ETH-USD": -0.2}, consolidated_views=VUES,
            prices=self.prix, horizon_days=30, usdt_max_weight=0.30,
        )
        self.assertIn("Poids négatifs", _titres(constats, "critique"))

    def test_le_plafond_usdt_est_verifie(self):
        constats = check_calculations(
            weights={"BTC-USD": 0.5, "USDT-USD": 0.5}, consolidated_views=VUES,
            prices=self.prix, horizon_days=30, usdt_max_weight=0.30,
        )
        self.assertIn("Plafond USDT dépassé", _titres(constats, "critique"))


class TestBornesDeRisqueDansLaudit(unittest.TestCase):
    """L'audit vérifiait la forme ; il vérifie désormais aussi le fond.

    Sans ce branchement, l'auditeur contrôlait la somme des poids pendant
    qu'un portefeuille très au-delà des limites de volatilité ou de perte de
    scénario passait sans la moindre remarque.
    """

    @classmethod
    def setUpClass(cls):
        cls.prix = _prix()

    def _constats(self, poids, profil):
        return check_calculations(
            weights=poids, consolidated_views=VUES, prices=self.prix,
            horizon_days=30, usdt_max_weight=0.30, profil_risque=profil,
        )

    def test_sans_profil_aucune_borne_de_risque_nest_verifiee(self):
        """Rétro-compatibilité : l'ancien appel doit continuer de fonctionner."""
        constats = check_calculations(
            weights={"BTC-USD": 0.9, "ETH-USD": 0.1}, consolidated_views=VUES,
            prices=self.prix, horizon_days=30, usdt_max_weight=0.30,
        )
        self.assertFalse(any("Limite de risque" in t for t in _titres(constats)))

    def test_un_portefeuille_hors_limites_produit_des_constats_critiques(self):
        constats = self._constats(
            {"BTC-USD": 0.90, "ETH-USD": 0.05, "SOL-USD": 0.03, "USDT-USD": 0.02},
            "prudent",
        )
        critiques = _titres(constats, "critique")
        self.assertTrue(
            any("Limite de risque" in t for t in critiques),
            f"Aucune borne signalée : {critiques}",
        )

    def test_une_borne_franchie_est_critique_pas_un_avertissement(self):
        """C'est précisément ce que le garde-fou existe pour empêcher."""
        constats = self._constats({"BTC-USD": 1.0}, "prudent")
        bornes = [c for c in constats if "Limite de risque" in c["titre"]]
        self.assertTrue(bornes)
        for c in bornes:
            self.assertEqual(c["severite"], "critique", c["titre"])

    def test_un_portefeuille_conforme_est_annonce_comme_tel(self):
        # Refuge à 15 % : sous le plafond de 20 % du profil offensif. Une
        # première version testait 25 %, ce qui violait justement cette borne
        # — l'audit avait raison, la fixture avait tort.
        constats = self._constats(
            {"BTC-USD": 0.45, "ETH-USD": 0.25, "SOL-USD": 0.15, "USDT-USD": 0.15},
            "offensif",
        )
        self.assertIn("Bornes de risque respectées", _titres(constats, "info"))
        self.assertFalse(any("Limite de risque" in t for t in _titres(constats, "critique")))

    def test_un_profil_inconnu_est_signale_sans_faire_tomber_laudit(self):
        constats = self._constats({"BTC-USD": 0.5, "USDT-USD": 0.5}, "temeraire")
        self.assertIn("Profil de risque inconnu", _titres(constats, "avertissement"))
        # Les contrôles structurels doivent avoir tourné malgré tout.
        self.assertTrue(any("Plafond USDT" in t for t in _titres(constats)))

    def test_le_profil_change_le_verdict_sur_la_meme_allocation(self):
        """La preuve que le profil est bien pris en compte, et pas décoratif."""
        poids = {"BTC-USD": 0.42, "ETH-USD": 0.25, "SOL-USD": 0.13, "USDT-USD": 0.20}
        strictes = [c for c in self._constats(poids, "prudent") if c["severite"] == "critique"]
        larges = [c for c in self._constats(poids, "offensif") if c["severite"] == "critique"]
        self.assertGreater(len(strictes), len(larges))


class TestVerdictBorneParLesConstats(unittest.TestCase):
    """Le verdict ne peut PAS être plus grave que ce que les constats montrent.

    **Défaut constaté sur une vraie collecte, le 2026-08-05.** L'auditeur des
    calculs a rendu « non_conforme » sur onze périodes d'affilée. Rejoué hors
    ligne sur les allocations du log : six périodes sur six, les contrôles
    déterministes ne produisaient QUE des constats `info` — poids sommant à
    1,000000, USDT sous son plafond, aucune vue extrême, aucune concentration
    au-delà de 80 %.

    Le verdict était donc une opinion du modèle sur une liste où rien ne
    l'appuyait, alors même que son prompt lui interdit d'inventer un constat.
    C'est la faute que le projet a déjà corrigée sur l'agent mère : le modèle
    explique, il ne décide pas de ce que le code peut décider.
    """

    def test_que_des_info_donne_conforme(self):
        constats = [{"severite": "info", "titre": "x", "detail": "y"}] * 4
        self.assertEqual(auditors.verdict_deterministe(constats), "conforme")

    def test_un_avertissement_plafonne_a_conforme_avec_reserves(self):
        constats = [
            {"severite": "info", "titre": "x", "detail": "y"},
            {"severite": "avertissement", "titre": "z", "detail": "w"},
        ]
        self.assertEqual(auditors.verdict_deterministe(constats),
                         "conforme_avec_reserves")

    def test_un_critique_donne_non_conforme(self):
        """La pire sévérité gagne, quel que soit l'ordre : un critique noyé
        dans des info reste un critique."""
        constats = [
            {"severite": "info", "titre": "x", "detail": "y"},
            {"severite": "critique", "titre": "z", "detail": "w"},
            {"severite": "avertissement", "titre": "a", "detail": "b"},
        ]
        self.assertEqual(auditors.verdict_deterministe(constats), "non_conforme")

    def test_le_verdict_du_modele_est_RAMENE_a_celui_des_constats(self):
        """Le cas réel : que des `info`, et le modèle qui crie au loup."""
        rapport = AuditReport(verdict="non_conforme", synthese="s", constats=[])
        constats = [{"severite": "info", "titre": "x", "detail": "y"}]
        borne = auditors._verdict_borne(rapport, constats, "auditeur_calculs")
        self.assertEqual(borne.verdict, "conforme")
        # La synthèse du modèle est CONSERVÉE : c'est la seule chose qu'il
        # apporte, et elle ne se calcule pas.
        self.assertEqual(borne.synthese, "s")

    def test_un_verdict_trop_INDULGENT_est_aussi_corrige(self):
        """La borne joue dans les deux sens.

        Un modèle qui répondrait « conforme » devant un constat critique
        cacherait exactement ce que l'audit existe pour montrer — c'est plus
        grave que l'excès de zèle, pas moins.
        """
        rapport = AuditReport(verdict="conforme", synthese="s", constats=[])
        constats = [{"severite": "critique", "titre": "x", "detail": "y"}]
        borne = auditors._verdict_borne(rapport, constats, "auditeur_calculs")
        self.assertEqual(borne.verdict, "non_conforme")

    def test_les_deux_auditeurs_bornent_leur_verdict(self):
        """Contrôle de CÂBLAGE : la fonction peut exister sans être appelée.

        C'est le mode de panne le plus probable ici — les tests ci-dessus
        passeraient tous pendant que la chaîne continuerait d'afficher le
        verdict brut du modèle.
        """
        import inspect
        for fonction in (auditors.run_data_auditor, auditors.run_calculation_auditor):
            with self.subTest(fonction=fonction.__name__):
                self.assertIn("_verdict_borne", inspect.getsource(fonction))


if __name__ == "__main__":
    unittest.main()
