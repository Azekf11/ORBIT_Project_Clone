"""L'expérience 19 — les bornes du garde-fou, et ce qu'elles laissent passer.

Fiche : `experiments/preenregistrements/19-bornes-du-garde-fou.md`.
Note : [`docs/research/bornes-du-garde-fou.md`](../docs/research/bornes-du-garde-fou.md).

Ce fichier épingle trois choses, et la première est de loin la plus importante :

1. **les trois profils sont mutuellement satisfiables.** C'est la propriété qui
   garantit qu'une recommandation « modérée » ne sort jamais en violant le
   profil qu'elle affiche. Elle n'était protégée par RIEN, et le commentaire de
   `RiskLimits` s'appuie désormais dessus ;
2. **les contrôles du module refusent de produire un chiffre** quand la
   comptabilité dérive ou quand le témoin n'en est plus un ;
3. **le produit ne se tait pas** sur ce que le garde-fou n'a pas pu corriger.

Aucun accès réseau, aucun appel de modèle.
"""

import dataclasses
import unittest

from backend import garde_fou_sensitivity as gf
from backend import recommendation
from backend import risk_guard as rg

TICKERS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "USDT-USD"]


class TestLesTroisProfilsSontSatisfiables(unittest.TestCase):
    """Q2 de la fiche — et la moitié « produit » de la priorité n°5.

    ⚠️ Balayage EXHAUSTIF, jamais un échantillon. La question est « existe-t-il
    une allocation qui… » : un tirage aléatoire ne peut pas y répondre par non,
    et les coins du simplexe — un actif à 100 %, deux à 50 % — sont précisément
    les cas où un garde-fou casse.
    """

    @classmethod
    def setUpClass(cls):
        cls.resultat = gf.auto_coherence(TICKERS, gf.PAS_DU_SIMPLEXE)

    def test_aucune_allocation_ne_ressort_en_violation(self):
        for nom, bloc in self.resultat.items():
            with self.subTest(profil=nom):
                self.assertGreater(bloc["allocations_testees"], 10_000)
                self.assertEqual(
                    bloc["contre_exemples"], [],
                    f"Le profil « {nom} » laisse sortir une allocation qui le "
                    "viole : /api/recommend afficherait un portefeuille "
                    "démentant l'étiquette qu'il porte.",
                )

    def test_les_marges_tiennent_les_bornes_du_profil(self):
        """Le booléen « conforme » cache la marge ; c'est elle qui prévient.

        Le profil « prudent » tient son minimum d'actifs effectifs à **0,032
        près**. Une borne déplacée d'un cran le rendrait insatisfiable — et
        ce test le dirait avant que le produit ne le montre.
        """
        for nom, bloc in self.resultat.items():
            limits = rg.PROFILS[nom]
            m = bloc["marges_les_plus_serrees"]
            with self.subTest(profil=nom):
                self.assertLessEqual(m["poids_max_actif_risque"],
                                     limits.poids_max_par_actif + rg.EPSILON)
                self.assertLessEqual(m["part_stablecoins"],
                                     limits.part_stablecoin_max + rg.EPSILON)
                self.assertGreaterEqual(m["nombre_effectif_actifs_min_atteint"],
                                        limits.nombre_effectif_actifs_min - rg.EPSILON)

    def test_un_profil_INSATISFIABLE_est_bien_detecte(self):
        """Le témoin inverse, sans lequel les deux tests ci-dessus ne valent rien.

        Si le balayage rendait « aucun contre-exemple » quoi qu'on lui donne, il
        ne mesurerait rien. On lui soumet donc un profil dont les plafonds ne
        peuvent pas remplir le portefeuille — quatre actifs risqués à 15 % plus
        30 % de refuge font 90 % — et il DOIT le voir.
        """
        impossible = dataclasses.replace(rg.PROFILS["modere"], poids_max_par_actif=0.15)
        poids = dict.fromkeys(TICKERS, 0.2)
        verdict = rg.enforce(poids, impossible)["verdict"]
        self.assertFalse(verdict["conforme"])
        self.assertIn("poids_max_par_actif",
                      {v["contrainte"] for v in verdict["violations"]})


class TestLesControlesRefusentDeProduire(unittest.TestCase):
    """Un module d'expérience qui produit un chiffre faux est pire qu'aucun."""

    @classmethod
    def setUpClass(cls):
        cls.details, cls.tickers, cls.publie, cls.taux = gf.entrees()
        cls.bruts = gf.poids_publies(cls.details, cls.tickers)

    def test_le_rejeu_reproduit_les_chiffres_publies(self):
        mesures = gf.comptabiliser({"p": self.bruts}, self.details,
                                   self.tickers, self.taux)["p"]
        ecarts = gf.controle_de_fidelite(mesures, self.publie)
        self.assertLessEqual(max(ecarts.values()), gf.TOLERANCE)

    def test_une_comptabilite_qui_derive_LEVE(self):
        mesures = gf.comptabiliser({"p": self.bruts}, self.details,
                                   self.tickers, self.taux)["p"]
        fausse = dict(mesures, rendement_net=mesures["rendement_net"] + 0.01)
        with self.assertRaises(gf.ModeleDivergent):
            gf.controle_de_fidelite(fausse, self.publie)

    def test_le_temoin_a_plafond_ouvert_ne_corrige_RIEN(self):
        """Plafond à 1,00 = garde-fou structurel désactivé.

        S'il corrige ne serait-ce qu'une période, ce n'est plus un témoin et
        tout le balayage se compare à une référence qui a bougé.
        """
        ouvert = dataclasses.replace(rg.PROFILS["modere"], poids_max_par_actif=1.0)
        _, sorties = gf.sous_garde_fou(self.bruts, ouvert)
        self.assertEqual(sum(1 for s in sorties if s["modifie"]), 0)

    def test_un_temoin_qui_corrige_est_REFUSE(self):
        balayage = [{"poids_max_par_actif": 1.0, "rendement_net":
                     self.publie["cumulative_return"], "periodes_modifiees": 3}]
        with self.assertRaises(gf.ModeleDivergent):
            gf.controle_du_temoin(balayage, self.publie)


class TestLaRenormalisationNestPasUneCorrection(unittest.TestCase):
    """Le défaut trouvé dans la première version de la mesure.

    Les poids publiés somment à 1 ± 1e-5 (`clean_weights` arrondit à cinq
    décimales) et `enforce` les renormalise d'entrée. Compter les corrections
    en comparant sa sortie aux poids PUBLIÉS annonçait 7 corrections là où il
    n'y en avait aucune : l'écart de renormalisation dépasse `EPSILON`.
    """

    def test_les_poids_publies_ne_somment_pas_exactement_a_un(self):
        details, tickers, _, _ = gf.entrees()
        sommes = [sum(p.values()) for p in gf.poids_publies(details, tickers)]
        self.assertTrue(any(abs(s - 1.0) > rg.EPSILON for s in sommes),
                        "Sans cet écart d'arrondi, ce test ne protège plus rien.")

    def test_le_comptage_suit_enforce_et_pas_les_poids_bruts(self):
        details, tickers, _, _ = gf.entrees()
        bruts = gf.poids_publies(details, tickers)
        ouvert = dataclasses.replace(rg.PROFILS["modere"], poids_max_par_actif=1.0)
        corriges, sorties = gf.sous_garde_fou(bruts, ouvert)

        naif = sum(1 for avant, apres in zip(bruts, corriges, strict=True)
                   if any(abs(apres[t] - avant[t]) > rg.EPSILON for t in tickers))
        selon_enforce = sum(1 for s in sorties if s["modifie"])
        self.assertGreater(naif, 0, "L'écart de renormalisation a disparu.")
        self.assertEqual(selon_enforce, 0)


class TestCeQueLaMesureAffirme(unittest.TestCase):
    """Les faits que la note et le commentaire de `RiskLimits` citent.

    ⚠️ On épingle des ENTIERS et des SIGNES, jamais un rendement au centième :
    les cinq analyses gelées se rejouent déjà au bruit flottant près, et un
    test qui casse sur 1e-15 finit ignoré.
    """

    @classmethod
    def setUpClass(cls):
        cls.details, cls.tickers, cls.publie, cls.taux = gf.entrees()
        cls.bruts = gf.poids_publies(cls.details, cls.tickers)

    def test_la_strategie_publiee_viole_le_profil_modere_27_fois(self):
        """Le chiffre de l'audit (entrée C-5), recalculé au lieu d'être recopié."""
        avant = gf.violations_avant_garde_fou(self.bruts)
        self.assertEqual(avant["modere"]["periodes_non_conformes"], 27)
        self.assertEqual(avant["modere"]["poids_max_par_actif"], 27)

    def test_le_rapport_par_profil_compte_les_VRAIES_corrections(self):
        """⚠️ Test renforcé après une mutation SURVIVANTE.

        `TestLaRenormalisationNestPasUneCorrection` interroge `sous_garde_fou`
        — la couche du dessous. Remplacer le comptage de `mesurer_les_profils`
        par « toutes les périodes » restait donc invisible, alors que c'est CE
        nombre que la note et le registre citent. On interroge la fonction qui
        porte le chiffre publié, pas seulement celle qui le calcule.
        """
        par_profil = gf.mesurer_les_profils(self.bruts, self.details,
                                            self.tickers, self.taux)
        attendus = {"prudent": 30, "modere": 27, "offensif": 26}
        for nom, attendu in attendus.items():
            with self.subTest(profil=nom):
                self.assertEqual(par_profil[nom]["periodes_modifiees"], attendu)
                self.assertLess(par_profil[nom]["periodes_modifiees"], len(self.details),
                                "Toutes les périodes corrigées : le comptage a "
                                "cessé de distinguer.")
                self.assertEqual(par_profil[nom]["verdicts_non_conformes"], 0)

    def test_le_balayage_reel_passe_son_propre_controle_de_temoin(self):
        """Les deux fonctions ensemble, sur les vraies données.

        Le test du témoin refusé travaille sur un balayage fabriqué ; celui-ci
        vérifie que le balayage RÉEL produit bien un témoin qui ne corrige
        rien — sinon le contrôle protégerait un chemin que personne n'emprunte.
        """
        balayage = gf.balayer_le_plafond(self.bruts, self.details,
                                         self.tickers, self.taux)
        temoin = gf.controle_du_temoin(balayage, self.publie)
        self.assertLess(temoin["ecart_au_publie"], 1e-4)

    def test_le_signe_de_lecart_ne_survit_PAS_au_retrait_de_trois_periodes(self):
        """Le résultat qui interdit de lire l'écart comme une qualité.

        Appliquer le garde-fou ajoute des points sur ce chemin — et rendre
        leurs poids publiés aux trois périodes les plus influentes inverse le
        signe. C'est la même leçon que le bootstrap du projet, sur un autre
        objet : l'écart est le résidu de quelques grosses périodes.
        """
        for nom in rg.PROFILS:
            corriges, _ = gf.sous_garde_fou(self.bruts, rg.PROFILS[nom])
            j = gf.jackknife_de_leffet(self.bruts, corriges, self.details,
                                       self.tickers, self.taux)
            with self.subTest(profil=nom):
                self.assertGreater(j["ecart_total"], 0.0)
                self.assertLess(j["ecart_sans_les_3_plus_influentes"], 0.0)
                self.assertFalse(j["le_signe_survit_au_retrait_des_3"])

    def test_le_prorata_porte_une_ligne_marginale_jusquau_plafond(self):
        """Le MÉCANISME, pas le résultat du jour.

        Quand les lignes encore sous leur plafond sont presque toutes à zéro,
        le prorata a un dénominateur minuscule et l'excédent part presque
        entièrement sur la seule ligne non nulle.
        """
        _, sorties = gf.sous_garde_fou(self.bruts, rg.PROFILS["modere"])
        amp = gf.amplification_de_la_redistribution(sorties)
        self.assertGreaterEqual(amp["lignes_sous_5pct_portees_au_dessus_de_30pct"], 1)
        exemple = amp["exemples"][0]
        self.assertLess(exemple["avant"], 0.05)
        self.assertGreater(exemple["apres"], 0.30)

    def test_45_nest_pas_un_maximum_local_du_balayage(self):
        """La réponse à « pourquoi 45 % ? », dans sa forme défendable.

        On n'affirme pas que 45 est la bonne valeur — on établit qu'elle n'a
        pas été posée sur le sommet de la courbe, donc qu'elle n'a pas été
        réglée sur ces données.
        """
        balayage = gf.balayer_le_plafond(self.bruts, self.details,
                                         self.tickers, self.taux)
        nets = [ligne["rendement_net"] for ligne in balayage]
        plafonds = [ligne["poids_max_par_actif"] for ligne in balayage]
        i = plafonds.index(0.45)
        self.assertLess(nets[i], max(nets[i - 1], nets[i + 1]))


class TestLeProduitNeSeTaitPas(unittest.TestCase):
    """La moitié « produit » de la priorité n°5.

    `enforce` corrige puis réévalue. Jusqu'au 2026-08-13, seule la
    désensibilisation savait déclarer son échec ; toute contrainte qu'elle ne
    VISE pas — `cvar_95_horizon_max` est dans ce cas — pouvait rester violée
    sans qu'une phrase le dise.
    """

    def test_une_violation_residuelle_produit_une_PHRASE(self):
        impossible = dataclasses.replace(rg.PROFILS["modere"], poids_max_par_actif=0.15)
        garde = rg.enforce(dict.fromkeys(TICKERS, 0.2), impossible)
        self.assertFalse(garde["verdict"]["conforme"],
                         "Sans violation résiduelle, ce test ne mesure rien.")

        lignes = recommendation._explication_garde_fou(garde)
        alerte = [ligne for ligne in lignes if "still breaches" in ligne]
        self.assertEqual(len(alerte), 1, f"Aucune alerte dans : {lignes}")
        self.assertIn("modere", alerte[0])

    def test_une_allocation_conforme_najoute_AUCUNE_alerte(self):
        garde = rg.enforce({"BTC-USD": 0.4, "ETH-USD": 0.3, "SOL-USD": 0.2,
                            "XRP-USD": 0.05, "USDT-USD": 0.05},
                           rg.PROFILS["modere"])
        self.assertTrue(garde["verdict"]["conforme"])
        lignes = recommendation._explication_garde_fou(garde)
        self.assertEqual([ligne for ligne in lignes if "still breaches" in ligne], [])

    def test_la_contrainte_deja_declaree_NEST_PAS_repetee(self):
        """Une alerte dite deux fois apprend à ne plus les lire.

        `contrainte_non_resoluble` nomme déjà ce que la désensibilisation n'a
        pas pu régler ; la nouvelle phrase ne doit couvrir que le RESTE.
        """
        garde = {
            "journal": [],
            "profil": "modere",
            "contrainte_non_resoluble": {
                "contraintes": ["volatilite_annualisee_max"],
                "explication": "Profile constraints incompatible on this market.",
            },
            "verdict": {
                "conforme": False,
                "violations": [{
                    "contrainte": "volatilite_annualisee_max",
                    "mesure": 0.9, "limite": 0.65,
                    "message": "Annualised volatility 90.0%, cap 65%.",
                }],
            },
        }
        lignes = recommendation._explication_garde_fou(garde)
        self.assertEqual(len([ligne for ligne in lignes if "Warning" in ligne]), 1)
        self.assertEqual([ligne for ligne in lignes if "still breaches" in ligne], [])


if __name__ == "__main__":
    unittest.main()
