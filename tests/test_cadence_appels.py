"""La cadence des appels de modèle, qui a déjà tué une période de collecte.

Le bras B a échoué sur sa toute première période, avec 0 échantillon
exploitable sur 3 : cinq agents d'actif partis en parallèle contre le palier
gratuit de Groq, dont la limite porte sur les tokens consommés PAR MINUTE.

La leçon est contre-intuitive et vaut d'être verrouillée : le throttle
existant espaçait bien les DÉPARTS d'appels, mais laissait cinq requêtes se
chevaucher en vol. Espacer les départs ne borne pas le débit quand les appels
durent plus longtemps que l'espacement.

Le bras A ne rencontre pas ce mur parce qu'il est strictement séquentiel — et
c'est précisément pour ça que personne ne l'avait vu.

Aucun appel de modèle, aucune clé d'API nécessaire.
"""

import unittest

from backend.agents.config import (
    MAX_ATTEMPTS_FORMAT,
    MAX_ATTEMPTS_PER_CALL,
    MAX_ATTEMPTS_TRANSIENT,
    MAX_CONCURRENT_AGENTS,
    MIN_SECONDS_BETWEEN_CALLS,
    MODE_BACKTEST,
    MODE_LIVE,
    N_SAMPLES_PER_ASSET,
    PROVIDER_GEMINI,
    PROVIDER_GROQ,
    ProviderPolicy,
)


class TestConcurrenceParFournisseur(unittest.TestCase):

    def test_groq_est_serialise(self):
        """Un seul agent à la fois quand c'est Llama qui produit les vues.

        C'est la correction qui débloque la campagne. La relâcher sans avoir
        changé de palier chez Groq ramènerait l'échec à l'identique.
        """
        self.assertEqual(MAX_CONCURRENT_AGENTS[PROVIDER_GROQ], 1)

    def test_gemini_garde_le_parallelisme(self):
        """Sa contrainte est un quota JOURNALIER par modèle, pas un débit.

        Sérialiser Gemini ne protégerait de rien et rallongerait le mode live
        sans contrepartie.
        """
        self.assertGreater(MAX_CONCURRENT_AGENTS[PROVIDER_GEMINI], 1)

    def test_chaque_fournisseur_a_une_borne(self):
        """Un fournisseur sans borne retomberait silencieusement au parallélisme."""
        for fournisseur in (PROVIDER_GROQ, PROVIDER_GEMINI):
            self.assertIn(fournisseur, MAX_CONCURRENT_AGENTS)
            self.assertGreaterEqual(MAX_CONCURRENT_AGENTS[fournisseur], 1)

    def test_la_borne_suit_le_fournisseur_des_vues_et_non_le_mode(self):
        """C'est le fournisseur qui a une limite de débit, pas le mode.

        Écrire la règle sur le mode plutôt que sur le fournisseur la casserait
        au premier changement de la politique anti-fuite.
        """
        backtest = ProviderPolicy(MODE_BACKTEST).provider_for(produces_views=True)
        live = ProviderPolicy(MODE_LIVE).provider_for(produces_views=True)
        self.assertEqual(MAX_CONCURRENT_AGENTS[backtest], 1)
        self.assertGreater(MAX_CONCURRENT_AGENTS[live], 1)


class TestCadenceEtReessais(unittest.TestCase):

    def test_lespacement_groq_couvre_la_limite_par_minute(self):
        """2 s entre départs plafonne à 30 appels/minute, sérialisation comprise."""
        gap = MIN_SECONDS_BETWEEN_CALLS[PROVIDER_GROQ]
        self.assertGreaterEqual(gap, 2.0)
        self.assertLessEqual(60.0 / gap, 30.0)

    def test_assez_de_reessais_quand_ATTENDRE_SERT(self):
        """Une limite par minute veut dire « tu es arrivé trop tôt ».

        L'appel était bon. Abandonner ici jette un échantillon qui aurait
        abouti — et avec 3 échantillons dont 2 nécessaires à une dispersion,
        chacun compte huit fois plus que dans le bras A qui en tire 10.
        """
        self.assertGreaterEqual(MAX_ATTEMPTS_TRANSIENT, 8)

    def test_peu_de_reessais_quand_ATTENDRE_NE_SERT_A_RIEN(self):
        """Un format refusé veut dire « je ne sais pas produire cette forme ».

        Constaté six fois sur six sur `AssetView` : ce n'est pas stochastique.
        Huit tentatives donnaient huit fois le même refus — 24 appels payés par
        actif du bras C pour zéro vue. C'est là que partait le quota.
        """
        self.assertLessEqual(MAX_ATTEMPTS_FORMAT, 3)

    def test_les_deux_budgets_sont_reellement_distincts(self):
        """Sans écart, la séparation existe sur le papier et ne change rien —
        et le gaspillage revient à la première relecture qui « simplifie »."""
        self.assertLess(MAX_ATTEMPTS_FORMAT, MAX_ATTEMPTS_TRANSIENT)

    def test_la_borne_dure_de_la_boucle_encadre_les_deux(self):
        """`MAX_ATTEMPTS_PER_CALL` n'arbitre plus rien : il empêche seulement
        une erreur d'un type non reconnu de tourner sans fin. Le descendre sous
        le budget de débit couperait des réessais encore légitimes."""
        self.assertGreaterEqual(MAX_ATTEMPTS_PER_CALL, MAX_ATTEMPTS_TRANSIENT)

    def test_le_seuil_de_dispersion_reste_atteignable(self):
        """Deux échantillons au minimum : en dessous, aucun écart-type."""
        self.assertGreaterEqual(N_SAMPLES_PER_ASSET, 2)


if __name__ == "__main__":
    unittest.main()
