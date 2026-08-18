"""Le harnais d'ablation multi-agents, testé AVANT que la campagne arrive.

Le bras C coûte deux à trois jours de quota Groq. Découvrir un défaut de
format une fois la collecte finie imposerait de tout recommencer — c'est
exactement ce que les confiances absentes de la campagne v1 ont déjà coûté.

Le test central est `test_D_egale_C_quand_lagent_mere_na_rien_attenue` : si
l'agent mère laisse passer les vues des spécialistes sans les toucher, les
bras C et D doivent produire des poids IDENTIQUES. C'est un invariant à
réponse connue, qui valide d'un coup toute la chaîne de reconstruction — la
conversion d'unités, la lecture de la covariance stockée, les capitalisations
et l'optimiseur. Sans lui, on ne saurait pas distinguer un bras D correct d'un
bras D subtilement faux.

Aucun appel de modèle, aucun accès réseau.
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
import warnings

import numpy as np
import pandas as pd

from backend import ablation_agents as ablation
from backend import black_litterman as bl
from backend.market_cap_sensitivity import allocation_pour

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]
CAPS = dict(zip(TICKERS, [1.2e12, 2.2e11, 4.2e10, 6.6e10, 1.8e11], strict=True))
DATES = [("2024-01-01", "2024-01-31"), ("2024-01-31", "2024-03-01"),
         ("2024-03-01", "2024-03-31")]


def _covariance():
    """Matrice plausible : USDT quasi décorrélé et peu volatil, le reste lié."""
    # USDT à 1 % et non 0,1 % : un stablecoin bouge un peu sur 30 jours, et
    # une variance quasi nulle rend la matrice mal conditionnée — le solveur
    # avertit alors « solution may be inaccurate » à chaque appel.
    sigma = np.array([0.14, 0.18, 0.25, 0.20, 0.01])
    correl = np.full((5, 5), 0.4)
    np.fill_diagonal(correl, 1.0)
    correl[4, :] = correl[:, 4] = 0.01
    correl[4, 4] = 1.0
    return pd.DataFrame(np.outer(sigma, sigma) * correl, index=TICKERS, columns=TICKERS)


COV = _covariance()
COV_JSON = {a: {b: float(COV.loc[a, b]) for b in TICKERS} for a in TICKERS}


def _diagnostics():
    return {
        "risk_aversion_delta": 2.5,
        "horizon_days": 30,
        "covariance": COV_JSON,
        "per_asset": {
            t: {"market_cap": CAPS[t], "volatility": float(np.sqrt(COV.loc[t, t]))}
            for t in TICKERS
        },
    }


def _vues_specialistes(base_pct):
    """Vues des spécialistes, en POINTS DE POURCENTAGE comme la vraie chaîne.

    Volontairement NON rondes (+3,17 ; +4,17 …) : c'est ce qui rend mesurable
    l'arrondi de l'agent mère par comparaison.
    """
    return {
        t: {"vue_pct": base_pct + i + 0.17, "dispersion_pct": 0.5, "confiance": 0.7,
            "echantillons_pct": [base_pct + i] * 3, "n_echantillons_reussis": 3,
            "signal_majoritaire": "haussier", "modele": "llama-3.1-8b"}
        for i, t in enumerate(TICKERS)
    }


def _periode_c(rebalance, suivante, base_pct=3.0, attenuation=1.0,
               confiance_appliquee=1.0, arrondir=False):
    """Une période du bras C, au format exact de `extraire_periode`.

    `attenuation` = 1,0 signifie que l'agent mère n'a rien touché : c'est le
    cas qui doit rendre les bras C et D identiques.
    """
    specialistes = _vues_specialistes(base_pct)
    consolidees_pct = {t: specialistes[t]["vue_pct"] * attenuation for t in TICKERS}
    if arrondir:
        # Motif observé sur la vraie collecte : l'agent mère rend des vues
        # tombant sur un demi-point (+2,00 ; −1,00) là où ses spécialistes
        # donnent des valeurs quelconques (+2,67 ; −1,67).
        consolidees_pct = {t: round(v * 2) / 2 for t, v in consolidees_pct.items()}
    confiances = {t: specialistes[t]["confiance"] for t in TICKERS}

    poids = allocation_pour(
        CAPS, COV,
        {t: consolidees_pct[t] / 100.0 for t in TICKERS},
        confiances, 2.5,
    )
    return {
        "rebalance_date": rebalance,
        "next_date": suivante,
        "lookback_days": 180,
        "horizon_days": 30,
        "naive_views": {t: 0.01 for t in TICKERS},
        "weights": {t: float(poids.get(t, 0.0)) for t in TICKERS},
        "ai_views": {t: consolidees_pct[t] / 100.0 for t in TICKERS},
        "ai_confidences": {t: confiances[t] * confiance_appliquee for t in TICKERS},
        "vues_par_specialiste": specialistes,
        "arbitrage_agent_mere": {
            t: {"vue_appliquee_pct": consolidees_pct[t],
                "vue_proposee_pct": consolidees_pct[t],
                "vue_specialiste_pct": specialistes[t]["vue_pct"],
                "attenuation": attenuation,
                "source": "arbitrage agent mère"}
            for t in TICKERS
        },
        "bl_diagnostics": _diagnostics(),
    }


class TestReconstructionDuBrasD(unittest.TestCase):
    """Le bras D se déduit du bras C, sans un seul appel de modèle."""

    def setUp(self):
        self.periode = _periode_c(*DATES[0], attenuation=0.5)

    def test_les_vues_sont_converties_en_decimal(self):
        """LE piège d'unités du projet.

        La chaîne d'agents parle en points de %, Black-Litterman en décimaux.
        Oublier la division donne des vues cent fois trop grandes — et une
        allocation absurde qu'on ne diagnostique qu'après coup.
        """
        vues, _ = ablation.vues_des_specialistes(self.periode, TICKERS)
        self.assertAlmostEqual(vues["BTC-USD"], 0.0317, places=9)
        self.assertAlmostEqual(vues["ETH-USD"], 0.0417, places=9)

    def test_les_confiances_ne_sont_PAS_converties(self):
        """Elles sont déjà dans [0,1] des deux côtés : les diviser les
        écraserait à ~0,007 et le prior mangerait toutes les vues."""
        _, confiances = ablation.vues_des_specialistes(self.periode, TICKERS)
        for t in TICKERS:
            self.assertAlmostEqual(confiances[t], 0.7, places=9)

    def test_le_bras_D_ignore_larbitrage_de_lagent_mere(self):
        """Avec une atténuation de 0,5, les vues du bras D valent le double
        de celles du bras C. C'est toute la définition du bras."""
        vues_d, _ = ablation.vues_des_specialistes(self.periode, TICKERS)
        for t in TICKERS:
            self.assertAlmostEqual(vues_d[t], self.periode["ai_views"][t] * 2, places=9)

    def test_les_entrees_du_modele_sont_relues_correctement(self):
        caps, cov, delta = ablation.entrees_du_modele(self.periode, TICKERS)
        self.assertAlmostEqual(delta, 2.5)
        self.assertEqual(list(cov.columns), TICKERS)
        for t in TICKERS:
            self.assertAlmostEqual(caps[t], CAPS[t])
            self.assertAlmostEqual(cov.loc[t, t], COV.loc[t, t], places=12)

    def test_une_periode_sans_diagnostics_est_refusee_avec_sa_date(self):
        """Le message doit nommer la période : sinon le diagnostic est à
        refaire sur 31 périodes."""
        amputee = dict(self.periode)
        amputee.pop("bl_diagnostics")
        with self.assertRaises(ablation.DonneesIndisponibles) as ctx:
            ablation.entrees_du_modele(amputee, TICKERS)
        self.assertIn("2024-01-01", str(ctx.exception))


class TestInvariantCentral(unittest.TestCase):

    def test_D_egale_C_quand_lagent_mere_na_rien_attenue(self):
        """L'invariant à réponse connue qui valide toute la chaîne.

        Si l'agent mère laisse passer les vues des spécialistes telles quelles,
        les deux bras résolvent le MÊME problème et doivent sortir les mêmes
        poids. Une erreur d'unité, une covariance mal relue, des
        capitalisations inversées : n'importe laquelle casserait cette égalité.
        """
        periode = _periode_c(*DATES[0], attenuation=1.0)
        vues, confiances = ablation.vues_des_specialistes(periode, TICKERS)
        caps, cov, delta = ablation.entrees_du_modele(periode, TICKERS)
        poids_d = allocation_pour(caps, cov, vues, confiances, delta)

        for t in TICKERS:
            self.assertAlmostEqual(
                poids_d[t], periode["weights"][t], places=4,
                msg=f"{t} : le bras D diverge du bras C alors que l'agent mère "
                    "n'a rien atténué — la reconstruction est fausse.",
            )

    def test_D_differe_de_C_quand_lagent_mere_a_attenue(self):
        """Le contrôle inverse : sans lui, un bras D qui recopierait bêtement
        les poids du bras C passerait le test précédent."""
        periode = _periode_c(*DATES[0], attenuation=0.2)
        vues, confiances = ablation.vues_des_specialistes(periode, TICKERS)
        caps, cov, delta = ablation.entrees_du_modele(periode, TICKERS)
        poids_d = allocation_pour(caps, cov, vues, confiances, delta)

        ecart = sum(abs(poids_d[t] - periode["weights"][t]) for t in TICKERS)
        self.assertGreater(ecart, 1e-3,
                           "Le bras D est identique au bras C malgré une "
                           "atténuation de 0,8 : il ne mesure rien.")


class TestProfilDeLAgentMere(unittest.TestCase):
    """Ce que fait l'agent mère, mesuré plutôt que raconté.

    Motif repéré en regardant défiler la vraie collecte : ses vues arbitrées
    tombent presque toujours sur un demi-point (+2,00 ; −1,00 ; +5,00) là où
    celles des spécialistes sont quelconques (+2,67 ; −1,67 ; +5,17). Sur les
    8 premières périodes, 13 vues sur 14 étaient rondes côté agent mère,
    contre 2 sur 14 côté spécialistes.

    Si ça se confirme sur 31 périodes, la conclusion est forte : l'agent mère
    se comporte comme un opérateur de shrinkage déterministe, pas comme un
    raisonnement. Encore faut-il le MESURER — l'affirmer sur une impression
    serait exactement ce que ce projet s'interdit.
    """

    def _profil(self, **kwargs):
        # Le profil ne lit que les vues ; les poids que la fixture calcule au
        # passage sont sans objet ici, et le cas « toutes vues à zéro » fait
        # légitimement râler le solveur.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            periodes = [_periode_c(d, s, **kwargs) for d, s in DATES]
        return ablation.profil_agent_mere(periodes, TICKERS)

    def test_larrondi_est_detecte(self):
        profil = self._profil(arrondir=True)
        self.assertGreater(profil["part_vues_arrondies"], 0.9)
        self.assertLess(profil["part_vues_specialistes_arrondies"], 0.2,
                        "Les vues de référence doivent être NON rondes, sinon "
                        "la comparaison ne mesure rien.")

    def test_labsence_darrondi_est_detectee_aussi(self):
        """Le contrôle inverse : sans lui, une mesure qui renverrait toujours
        « arrondi » passerait le test précédent."""
        profil = self._profil(arrondir=False)
        self.assertLess(profil["part_vues_arrondies"], 0.2)

    def test_lattenuation_est_mesuree(self):
        profil = self._profil(attenuation=0.5)
        self.assertAlmostEqual(profil["attenuation_mediane"], 0.5, places=6)

    def test_labaissement_de_confiance_est_mesure(self):
        """L'agent mère abaisse systématiquement les confiances : c'est ce qui
        place le bras C dans un régime de confiance différent du bras B."""
        profil = self._profil(confiance_appliquee=0.8)
        attendu = 0.7 * 0.8 - 0.7  # −0,14
        self.assertAlmostEqual(profil["variation_mediane_confiance"], attendu, places=6)

    def test_aucun_relevement_de_confiance_dans_des_donnees_conformes(self):
        """L'invariant du principe n°4 : l'agent mère ne peut qu'atténuer."""
        for attenuation in (1.0, 0.5, 0.2):
            profil = self._profil(attenuation=attenuation)
            self.assertEqual(profil["n_relevements_de_confiance"], 0)

    def test_un_relevement_de_confiance_SERAIT_detecte(self):
        """Le compteur est un canari : il ne sert que s'il chante.

        Vérifier qu'il vaut zéro sur des données conformes ne prouve rien —
        un compteur câblé à zéro passerait aussi. On fabrique donc des données
        qui violent la garantie, et on exige qu'il les voie.

        Ce cas ne peut pas se produire dans la vraie chaîne : `chief_agent.py`
        interdit de relever une confiance. Si ce compteur devenait non nul sur
        une campagne réelle, ce serait le signe que la garantie a sauté.
        """
        profil = self._profil(confiance_appliquee=1.2)
        self.assertEqual(profil["n_relevements_de_confiance"],
                         len(TICKERS) * len(DATES))
        self.assertGreater(profil["variation_mediane_confiance"], 0)

    def test_les_mises_a_zero_sont_comptees(self):
        profil = self._profil(attenuation=0.0)
        self.assertEqual(profil["n_vues_mises_a_zero"], len(TICKERS) * len(DATES))

    def test_sans_bras_C_le_profil_se_declare_non_mesurable(self):
        """Mieux vaut « non mesurable » qu'un zéro qu'on lirait comme un
        résultat."""
        self.assertFalse(ablation.profil_agent_mere([], TICKERS)["mesurable"])


class TestGardeFous(unittest.TestCase):
    """Le harnais doit refuser de produire un tableau faux."""

    def _charger_c_silencieux(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return ablation.charger_bras_c()

    def test_une_campagne_partielle_est_ecartee(self):
        """Évaluer 4 périodes contre 31 comparerait deux fenêtres
        différentes — l'écart parlerait du calendrier, pas de l'architecture."""
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "campagne.json")
            with open(chemin, "w") as f:
                json.dump([_periode_c(*DATES[0])], f)
            original = ablation.CAMPAGNE_C
            try:
                ablation.CAMPAGNE_C = chemin
                self.assertIsNone(self._charger_c_silencieux())
            finally:
                ablation.CAMPAGNE_C = original

    def test_une_campagne_absente_nest_pas_une_erreur(self):
        """C'est l'état normal pendant les deux à trois jours de collecte."""
        original = ablation.CAMPAGNE_C
        try:
            ablation.CAMPAGNE_C = "/nexiste/pas.json"
            self.assertIsNone(self._charger_c_silencieux())
        finally:
            ablation.CAMPAGNE_C = original

    def test_le_controle_refuse_une_comptabilite_fausse(self):
        """Le garde-fou qui protège tout le reste : un bras B qui ne
        reproduit pas les chiffres publiés invalide les bras C et D qu'on
        calculerait avec la même comptabilité."""
        faux = {"B_analyste_unique": np.array([0.5, 0.5])}
        publie = {"metrics_by_strategy": {"ia": {
            "cumulative_return": 0.3237, "gross_cumulative_return": 0.3606}}}
        with self.assertRaises(ablation.ModeleDivergent):
            ablation.controler(faux, faux, publie)


class TestCheminComplet(unittest.TestCase):
    """Le harnais de bout en bout, sur une campagne du bras C fabriquée.

    Les tests unitaires ci-dessus valident chaque pièce séparément, et c'est
    insuffisant : deux mutations les traversaient sans les faire échouer —
    un bras D qui recopie les poids du bras C, et le contrôle de reproduction
    purement et simplement retiré de `comparer`. Ces deux-là ne se voient que
    par le chemin complet.
    """

    @classmethod
    def setUpClass(cls):
        with open(ablation.PROGRESS_A_B) as f:
            dates = [(p["rebalance_date"], p["next_date"])
                     for p in sorted(json.load(f), key=lambda p: p["rebalance_date"])]
        # Atténuation franche : l'agent mère divise les vues par cinq, donc
        # les bras C et D ne peuvent pas coïncider par accident.
        cls.campagne = [_periode_c(d, s, base_pct=3.0 + i % 4, attenuation=0.2)
                        for i, (d, s) in enumerate(dates)]
        cls.dossier = tempfile.TemporaryDirectory()
        cls.chemin = os.path.join(cls.dossier.name, "campagne.json")
        with open(cls.chemin, "w") as f:
            json.dump(cls.campagne, f)

    @classmethod
    def tearDownClass(cls):
        cls.dossier.cleanup()

    def setUp(self):
        self._original = ablation.CAMPAGNE_C
        ablation.CAMPAGNE_C = self.chemin

    def tearDown(self):
        ablation.CAMPAGNE_C = self._original

    def _bras(self):
        with contextlib.redirect_stdout(io.StringIO()):
            bras, details, tickers = ablation.construire_les_bras()
        return bras, details, tickers

    def test_les_quatre_bras_sont_construits(self):
        bras, _, _ = self._bras()
        self.assertIn("B_analyste_unique", bras)
        self.assertIn("C_agents_mere", bras)
        self.assertIn("D_agents_sans_mere", bras)
        self.assertTrue(any(n.startswith("A_naif") for n in bras))

    def test_le_bras_D_nest_pas_une_copie_du_bras_C(self):
        """La mutation qui passait : `bras["D"] = bras["C"]`.

        Si D recopiait C, l'ablation « l'agent mère apporte-t-il quelque
        chose ? » répondrait toujours « rien », et le tableau aurait l'air
        parfaitement crédible.
        """
        bras, _, tickers = self._bras()
        ecart = sum(
            abs(d[t] - c[t])
            for c, d in zip(bras["C_agents_mere"], bras["D_agents_sans_mere"], strict=True)
            for t in tickers
        )
        self.assertGreater(ecart, 1e-2,
                           "Le bras D est indiscernable du bras C : il ne "
                           "mesure pas l'apport de l'agent mère.")

    def test_le_bras_A_depend_de_la_confiance_qu_on_lui_donne(self):
        """C'est pourquoi on balaie plusieurs valeurs au lieu d'en choisir
        une : une baseline dont le classement dépendrait d'un paramètre libre
        ne serait pas une baseline."""
        bras, _, tickers = self._bras()
        faible = bras[f"A_naif_c{min(ablation.CONFIANCES_BRAS_A):.2f}"]
        forte = bras[f"A_naif_c{max(ablation.CONFIANCES_BRAS_A):.2f}"]
        ecart = sum(abs(a[t] - b[t]) for a, b in zip(faible, forte, strict=True) for t in tickers)
        self.assertGreater(ecart, 1e-3)

    def test_des_dates_differentes_sont_refusees(self):
        """Deux bras sur des calendriers différents ne se comparent pas :
        l'écart mesuré parlerait du calendrier, pas de l'architecture."""
        decalee = [dict(p) for p in self.campagne]
        decalee[0]["rebalance_date"] = "2023-12-01"
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "decalee.json")
            with open(chemin, "w") as f:
                json.dump(decalee, f)
            ablation.CAMPAGNE_C = chemin
            with self.assertRaises(ablation.DonneesIndisponibles) as ctx:
                self._bras()
            self.assertIn("dates", str(ctx.exception))

    def test_comparer_refuse_de_produire_un_tableau_si_le_bras_B_diverge(self):
        """La mutation qui passait : le contrôle retiré de `comparer`.

        Vérifier que `controler` sait lever ne prouve rien s'il n'est jamais
        appelé. On fausse donc le barème de frais et on exige que la
        comparaison entière refuse de sortir.
        """
        original = bl.TRANSACTION_FEE_RATE
        try:
            bl.TRANSACTION_FEE_RATE = original * 3
            with self.assertRaises(ablation.ModeleDivergent):
                with contextlib.redirect_stdout(io.StringIO()):
                    ablation.comparer()
        finally:
            bl.TRANSACTION_FEE_RATE = original

    def test_le_classement_couvre_tous_les_bras(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rapport = ablation.comparer()
        noms = {ligne["bras"] for ligne in rapport["classement"]}
        self.assertIn("C_agents_mere", noms)
        self.assertIn("D_agents_sans_mere", noms)


class TestComptabilite(unittest.TestCase):
    """Le bras B reproduit les chiffres du rapport, sinon rien ne vaut."""

    @classmethod
    def setUpClass(cls):
        # Une seule fois : `comparer` rejoue 31 périodes et annonce son
        # contrôle sur stdout. Cinq fois de suite, c'est du bruit qui masque
        # les vrais messages du filet.
        with contextlib.redirect_stdout(io.StringIO()):
            cls.rapport = ablation.comparer(sans_c=True)
        cls.b = next(r for r in cls.rapport["classement"]
                     if r["bras"] == "B_analyste_unique")

    def test_le_rendement_net_publie_est_retrouve(self):
        self.assertAlmostEqual(self.b["rendement_net"], 0.3237, places=4)

    def test_le_rendement_brut_publie_est_retrouve(self):
        self.assertAlmostEqual(self.b["rendement_brut"], 0.3606, places=4)

    def test_le_turnover_publie_est_retrouve(self):
        """Convention du projet : somme des écarts absolus, NON divisée par
        deux. La moitié donnerait 29,4 % et passerait pour plausible."""
        self.assertAlmostEqual(self.b["turnover_moyen"], 0.588, places=3)

    def test_le_turnover_suit_la_fonction_du_projet(self):
        """Jamais une réimplémentation : la dérive des poids est la subtilité
        qui distingue un turnover juste d'un turnover surestimé."""
        with open(ablation.RESULTS_FILE) as f:
            details = json.load(f)["period_details"]
        poids = [d["weights"]["ia"] for d in details]
        attendu = []
        precedent, realise_precedent = None, {}
        for i, d in enumerate(details):
            attendu.append(bl.compute_turnover(precedent, poids[i], realise_precedent, TICKERS))
            precedent, realise_precedent = poids[i], d["actual_returns"]
        self.assertAlmostEqual(
            ablation.turnover_moyen(poids, details, TICKERS),
            float(np.mean(attendu)), places=12,
        )

    def test_lavertissement_annonce_ce_qui_nest_pas_detectable(self):
        """Un tableau sans cette phrase serait lu comme un verdict.

        L'avertissement doit dire ce que le dispositif ne peut PAS trancher,
        pas seulement rappeler que 31 périodes c'est peu : la première
        formulation donne un chiffre, la seconde une précaution de style.
        """
        avertissement = self.rapport["avertissement"]
        self.assertIn("effet minimal détectable", avertissement)
        self.assertIn("ATTENDU", avertissement,
                      "Le lecteur doit savoir qu'un résultat nul est prévu "
                      "d'avance, sinon il le lira comme une découverte.")


class TestPuissanceDuDispositif(unittest.TestCase):
    """Ce que l'expérience ne peut PAS trancher, chiffré avant les résultats.

    Constat unanime des trois relecteurs adverses, et le plus important de la
    revue : sur 31 périodes l'effet minimal détectable vaut ~1,1 % par période
    entre deux bras partageant leurs vues — près de +14 % par an composé.
    L'écart réellement observé entre l'IA et BTC vaut 0,079 % par période,
    treize fois moins.

    Les duels renverront donc « indistinguables », et ce sera une propriété de
    la taille d'échantillon. Un rapport qui pose ce chiffre d'avance transforme
    un résultat nul prévisible en résultat honnête ; un rapport qui aligne six
    « indistinguables » sans lui se fait démonter en une question.
    """

    def test_deux_series_identiques_ont_un_seuil_nul(self):
        """Sans variance de différence, il n'y a rien à ne pas détecter."""
        serie = np.array([0.01, -0.02, 0.03, 0.00, 0.05] * 6)
        mesure = ablation.effet_minimal_detectable(serie, serie)
        self.assertAlmostEqual(mesure["ecart_type_difference_log"], 0.0, places=12)
        self.assertAlmostEqual(mesure["effet_minimal_detectable_par_periode"], 0.0, places=12)

    def test_le_seuil_decroit_avec_la_taille_dechantillon(self):
        """En 1/racine(n) : c'est ce qui rend 31 périodes insuffisantes."""
        rng = np.random.default_rng(20260803)
        longue_a = rng.normal(0.01, 0.05, 400)
        longue_b = rng.normal(0.01, 0.05, 400)
        courte = ablation.effet_minimal_detectable(longue_a[:31], longue_b[:31])
        longue = ablation.effet_minimal_detectable(longue_a, longue_b)
        self.assertGreater(courte["effet_minimal_detectable_par_periode"],
                           2 * longue["effet_minimal_detectable_par_periode"])

    def test_un_ecart_sous_le_seuil_est_declare_indetectable(self):
        """Le cas réel : deux bras BRUYANTS dont les moyennes diffèrent peu.

        Piège évité en écrivant ce test — ajouter une CONSTANTE à une série
        rend la différence quasi déterministe, donc d'écart-type nul : c'est
        le cas de forte puissance, l'inverse de ce qu'on veut éprouver. Il
        faut deux sources de bruit indépendantes, comme deux bras le sont.
        """
        rng = np.random.default_rng(20260803)
        a = rng.normal(0.010, 0.04, 31)
        b = rng.normal(0.012, 0.04, 31)   # +0,2 pt de moyenne, noyé dans 4 %
        mesure = ablation.effet_minimal_detectable(a, b)
        self.assertGreater(mesure["effet_minimal_detectable_par_periode"],
                           abs(mesure["ecart_observe_log_par_periode"]))
        self.assertFalse(mesure["observe_depasse_le_seuil"])

    def test_un_ecart_franc_depasse_le_seuil(self):
        """Le contrôle inverse : une mesure qui dirait toujours « trop petit »
        passerait le test précédent."""
        serie = np.array([0.01] * 31)
        mesure = ablation.effet_minimal_detectable(serie, serie - 0.20)
        self.assertTrue(mesure["observe_depasse_le_seuil"])

    def test_des_series_de_longueurs_differentes_sont_refusees(self):
        with self.assertRaises(ablation.DonneesIndisponibles):
            ablation.effet_minimal_detectable(np.zeros(31), np.zeros(20))

    def test_le_seuil_reel_du_projet_depasse_lecart_observe(self):
        """LE chiffre du rapport, calculé sur les vraies séries publiées.

        Si ce test devenait faux, c'est que le dispositif aurait gagné en
        puissance — et il faudrait revoir tout le discours sur les résultats
        nuls attendus.
        """
        with contextlib.redirect_stdout(io.StringIO()):
            bras, details, tickers = ablation.construire_les_bras(sans_c=True)
        taux = bl.TRANSACTION_FEE_RATE + bl.SLIPPAGE_RATE
        _, nets = ablation.series(bras, details, tickers, taux)

        with open(ablation.RESULTS_FILE) as f:
            details_bruts = json.load(f)["period_details"]
        partiel, precedent, realise_precedent = [], None, {}
        for d in details_bruts:
            poids = d["weights"]["ia_partial"]
            realise = d["actual_returns"]
            brut = sum(poids.get(t, 0.0) * realise[t] for t in tickers)
            tv = bl.compute_turnover(precedent, poids, realise_precedent, tickers)
            partiel.append(brut - tv * taux)
            precedent, realise_precedent = poids, realise

        # `ia` et `ia_partial` partagent EXACTEMENT les mêmes vues : c'est la
        # borne basse réaliste de l'écart-type inter-bras, donc le seuil de
        # détection le plus favorable qu'on puisse espérer.
        mesure = ablation.effet_minimal_detectable(
            nets["B_analyste_unique"], np.array(partiel))
        self.assertGreater(mesure["effet_minimal_detectable_par_periode"], 0.005,
                           "Le seuil est devenu suspicieusement bas.")
        self.assertGreater(mesure["effet_minimal_detectable_annualise"], 0.08)


class TestModeDegrade(unittest.TestCase):
    """Le bras C peut contenir des périodes qui SONT le bras D.

    `agents/graph.py` retombe sur les vues des spécialistes si l'agent mère
    échoue, en marquant la source. La collecte accepte et stocke sans regarder
    ce champ. Sur ces périodes C ≡ D exactement, ce qui contracte l'écart
    mesuré vers zéro — c'est-à-dire vers ce que le préenregistrement prédit.

    Un confondant qui pousse dans le sens attendu est le plus dangereux de
    tous : on ne le cherche pas, parce que le résultat paraît normal.
    """

    def _degradee(self, n_actifs=2):
        periode = _periode_c(*DATES[0], attenuation=0.5)
        for ticker in TICKERS[:n_actifs]:
            periode["arbitrage_agent_mere"][ticker]["source"] = \
                "specialiste (agent mère indisponible)"
        return periode

    def test_une_periode_saine_nest_pas_signalee(self):
        propre = _periode_c(*DATES[0], attenuation=0.5)
        compte = ablation.periodes_en_mode_degrade([propre], TICKERS)
        self.assertEqual(compte["n_periodes_touchees"], 0)

    def test_une_periode_degradee_est_comptee(self):
        compte = ablation.periodes_en_mode_degrade([self._degradee()], TICKERS)
        self.assertEqual(compte["n_periodes_touchees"], 1)
        self.assertEqual(compte["n_couples_actif_periode"], 2)

    def test_la_date_fautive_est_nommee(self):
        """Sans la date, il faudrait rouvrir 31 périodes à la main."""
        compte = ablation.periodes_en_mode_degrade([self._degradee()], TICKERS)
        self.assertEqual(compte["periodes"][0]["rebalance_date"], DATES[0][0])

    def test_le_profil_de_lagent_mere_ignore_les_couples_degrades(self):
        """Les compter gonflerait le taux d'accord : sur ces couples, la
        « vue appliquée » EST celle du spécialiste, par construction."""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            degradee = self._degradee(n_actifs=len(TICKERS))
        profil = ablation.profil_agent_mere([degradee], TICKERS)
        self.assertFalse(profil["mesurable"],
                         "Une période entièrement dégradée a été profilée "
                         "comme si l'agent mère avait arbitré.")


if __name__ == "__main__":
    unittest.main()


class TestDetailParPeriodeEtDuels(unittest.TestCase):
    """Ce que le rapport doit contenir pour qu'un écart soit EXPLICABLE.

    Un tableau de scores finaux ne s'explique pas. « C fait +41 %, D fait
    +34 % » ne dit ni quand l'écart s'est creusé, ni s'il tient à deux
    périodes sur trente et une — et le jackknife a déjà montré, sur le bras
    publié, que douze périodes sur trente et une suffisent à inverser un
    signe.

    Les séries ci-dessous sont CONSTRUITES : rien n'est publié, on vérifie de
    l'arithmétique et une forme de sortie.
    """

    def _bras_synthetiques(self, n=31):
        rng = np.random.default_rng(3)
        marche = rng.normal(0.01, 0.06, n)
        return {
            "B_analyste_unique": marche + rng.normal(0, 0.01, n),
            # +3 % par période : un effet ÉNORME, très au-dessus du seuil.
            "C_agents_mere": marche + rng.normal(0, 0.01, n) + 0.03,
            "D_agents_sans_mere": marche + rng.normal(0, 0.01, n),
            "B_prime_rejoue": marche + rng.normal(0, 0.01, n),
        }

    def test_chaque_paire_de_bras_donne_un_duel(self):
        duels = ablation.duels_entre_bras(self._bras_synthetiques())
        self.assertEqual(len(duels), 6, "4 bras = 6 paires.")

    def test_chaque_duel_porte_ecart_intervalle_et_seuil(self):
        """Publier un classement sans ces trois nombres serait la faute que
        tout le reste du dépôt combat."""
        duels = ablation.duels_entre_bras(self._bras_synthetiques())
        for cle, duel in duels.items():
            with self.subTest(duel=cle):
                for champ in ("avantage_log_par_periode", "avantage_log_ic95_bas",
                              "avantage_log_ic95_haut", "probabilite_a_bat_b",
                              "effet_minimal_detectable_par_periode",
                              "depasse_le_seuil"):
                    self.assertIn(champ, duel)

    def test_un_effet_enorme_est_detecte_un_effet_nul_ne_lest_pas(self):
        """Le contrôle qui donne du mordant aux précédents : sans lui, un
        `depasse_le_seuil` toujours faux passerait tous les tests de forme."""
        duels = ablation.duels_entre_bras(self._bras_synthetiques())
        self.assertTrue(duels["B_analyste_unique vs C_agents_mere"]["depasse_le_seuil"])
        self.assertFalse(duels["B_analyste_unique vs B_prime_rejoue"]["depasse_le_seuil"])

    def test_le_duel_ne_reimplemente_aucune_statistique(self):
        """Le bootstrap vient de `robustness_analysis`, le seuil de
        `effet_minimal_detectable`. Deux implémentations de la même mesure
        finissent par donner deux chiffres."""
        import backend.robustness_analysis as rob

        nets = self._bras_synthetiques()
        duels = ablation.duels_entre_bras(nets)
        attendu = rob.duel(nets, "B_analyste_unique", "C_agents_mere")
        obtenu = duels["B_analyste_unique vs C_agents_mere"]
        self.assertAlmostEqual(
            obtenu["avantage_log_par_periode"],
            attendu["avantage_log_par_periode"], places=12,
        )

    def test_le_turnover_par_periode_redonne_le_turnover_moyen(self):
        """Le contrôle qui a attrapé une vraie faute.

        Une première version comparait deux poids CIBLES successifs, ce qui
        ignore la dérive des poids avec les cours et SURESTIME le turnover —
        donc les frais. Le chiffre serait parti dans le livrable sans qu'aucun
        test ne bronche. La moyenne du détail doit reproduire exactement le
        turnover moyen du classement.
        """
        with open(os.path.join(ablation.PROJECT_DIR, "ablation_agents.json")) as f:
            rapport = json.load(f)
        detail = rapport.get("detail_par_periode")
        self.assertTrue(detail, "Le rapport ne porte plus le détail par période.")

        for ligne in rapport["classement"]:
            nom = ligne["bras"]
            with self.subTest(bras=nom):
                par_periode = [p["bras"][nom]["turnover"] for p in detail]
                self.assertAlmostEqual(
                    float(np.mean(par_periode)), ligne["turnover_moyen"], places=12,
                    msg="Le turnover du détail ne suit pas la convention du "
                        "backtest : il ignore probablement la dérive des poids.",
                )

    def test_le_detail_porte_une_ligne_par_periode_et_par_bras(self):
        with open(os.path.join(ablation.PROJECT_DIR, "ablation_agents.json")) as f:
            rapport = json.load(f)
        detail = rapport["detail_par_periode"]
        self.assertEqual(len(detail), rapport["n_periodes"])
        for ligne in detail:
            self.assertIn("rebalance_date", ligne)
            self.assertEqual(sorted(ligne["bras"]), sorted(rapport["bras_disponibles"]))
            for bloc in ligne["bras"].values():
                for champ in ("rendement_brut", "rendement_net", "turnover", "poids"):
                    self.assertIn(champ, bloc)


class TestLeRapportNePeutPlusSappauvrir(unittest.TestCase):
    """Le chemin de perte de données le plus court du projet.

    Tant que `agents_campaign_progress.json` était hors versionnement, **un
    clone frais ne l'avait jamais**. Sur une telle machine,
    `python3 -m backend.ablation_agents` construisait le seul bras B et
    écrasait tranquillement un rapport à cinq bras — plusieurs jours de quota
    Groq — sans un message, avec un code de sortie 0. Le fichier est versionné
    aujourd'hui ; le garde reste, parce qu'un conteneur d'exécution ne
    l'embarque pas et qu'une reprise de collecte peut le rendre incomplet.

    Ce n'est pas un cas tordu : c'est le comportement par défaut de toute
    machine qui n'a pas fait la collecte, y compris celle d'un relecteur qui
    voudrait rejouer l'analyse.
    """

    def _rapport(self, bras):
        return {"bras_disponibles": list(bras), "classement": [], "n_periodes": 31}

    def test_ecrire_moins_de_bras_est_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = os.path.join(tmp, "ablation_agents.json")
            ablation.enregistrer(
                self._rapport(["A_naif_c0.50", "B_analyste_unique", "C_agents_mere"]),
                chemin,
            )
            with self.assertRaises(ablation.RapportAppauvri) as capture:
                ablation.enregistrer(self._rapport(["B_analyste_unique"]), chemin)

            message = str(capture.exception)
            self.assertIn("C_agents_mere", message,
                          "Le message doit NOMMER les bras qui seraient perdus.")
            self.assertIn("--statut", message,
                          "Il doit dire comment vérifier l'état de la collecte.")
            self.assertIn("--force", message,
                          "Il doit dire comment écraser volontairement.")

    def test_le_fichier_reste_intact_apres_un_refus(self):
        """Un refus qui aurait déjà écrit ne servirait à rien."""
        with tempfile.TemporaryDirectory() as tmp:
            chemin = os.path.join(tmp, "ablation_agents.json")
            riche = self._rapport(["A_naif_c0.50", "B_analyste_unique", "C_agents_mere"])
            ablation.enregistrer(riche, chemin)
            with self.assertRaises(ablation.RapportAppauvri):
                ablation.enregistrer(self._rapport(["B_analyste_unique"]), chemin)
            with open(chemin) as f:
                self.assertEqual(json.load(f)["bras_disponibles"],
                                 riche["bras_disponibles"])

    def test_force_autorise_lecrasement(self):
        """L'intention doit rester exprimable — sinon on contourne autrement."""
        with tempfile.TemporaryDirectory() as tmp:
            chemin = os.path.join(tmp, "ablation_agents.json")
            ablation.enregistrer(self._rapport(["B_analyste_unique", "C_agents_mere"]),
                                 chemin)
            ablation.enregistrer(self._rapport(["B_analyste_unique"]), chemin, force=True)
            with open(chemin) as f:
                self.assertEqual(json.load(f)["bras_disponibles"], ["B_analyste_unique"])

    def test_ajouter_des_bras_passe_sans_force(self):
        """Le cas normal après la collecte : on ENRICHIT, rien n'est perdu."""
        with tempfile.TemporaryDirectory() as tmp:
            chemin = os.path.join(tmp, "ablation_agents.json")
            ablation.enregistrer(self._rapport(["B_analyste_unique"]), chemin)
            ablation.enregistrer(
                self._rapport(["A_naif_c0.50", "B_analyste_unique", "B_prime_rejoue",
                               "C_agents_mere", "D_agents_sans_mere"]),
                chemin,
            )
            with open(chemin) as f:
                self.assertEqual(len(json.load(f)["bras_disponibles"]), 5)

    def test_un_fichier_illisible_ne_bloque_pas_lecriture(self):
        """Un JSON corrompu ne doit pas rendre le script inutilisable : on ne
        sait pas ce qu'il contenait, donc on ne peut rien perdre de connu."""
        with tempfile.TemporaryDirectory() as tmp:
            chemin = os.path.join(tmp, "ablation_agents.json")
            with open(chemin, "w") as f:
                f.write("{ceci n'est pas du JSON")
            ablation.enregistrer(self._rapport(["B_analyste_unique"]), chemin)
            with open(chemin) as f:
                self.assertEqual(json.load(f)["bras_disponibles"], ["B_analyste_unique"])


class TestLeRapportDitCombienDeBrasIlPorte(unittest.TestCase):
    """Un rapport à un seul bras sous un titre « ablation multi-agents » se
    lit comme un résultat d'ablation. C'est ce que le relecteur du projet a
    effectivement lu."""

    def test_laffichage_annonce_le_nombre_de_bras(self):
        rapport = {
            "bras_disponibles": ["B_analyste_unique"],
            "n_periodes": 31,
            "taux_tout_compris": 0.0015,
            "classement": [{"bras": "B_analyste_unique", "libelle": "B",
                            "rendement_net": 0.32, "rendement_brut": 0.36,
                            "turnover_moyen": 0.58}],
            "avertissement": "—",
            "profil_agent_mere": {"mesurable": False},
        }
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            ablation.afficher(rapport)
        sortie = tampon.getvalue()
        self.assertIn("1 bras", sortie)
        self.assertIn("UN SEUL BRAS", sortie)
        self.assertNotIn("ABLATION MULTI-AGENTS", sortie)
