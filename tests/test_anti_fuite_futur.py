"""Le principe non négociable n°2, vérifié plutôt que promis.

Un backtest sur 2024-2026 dont les vues viennent d'un modèle qui connaît
déjà cette période ne prédit rien : il se souvient. Tout le projet ne vaut
alors plus rien — pas un test, le projet.

La règle est écrite en code (`ProviderPolicy` dans `agents/config.py`) plutôt
que laissée à la vigilance humaine. Ces tests vérifient qu'elle mord encore,
parce qu'une règle appliquée par du code peut être désactivée par du code.

Aucun appel de modèle, aucune clé d'API nécessaire.
"""

import unittest

from backend.agents.config import (
    MODE_BACKTEST,
    MODE_LIVE,
    PROVIDER_GEMINI,
    PROVIDER_GROQ,
    FutureLeakError,
    ProviderPolicy,
)


class TestRegleAntiFuite(unittest.TestCase):

    def test_en_backtest_les_vues_viennent_obligatoirement_de_llama(self):
        # Llama 3.1 8B a une coupure de connaissances fin 2023 : sur une
        # période testée en 2024+, il est réellement à l'aveugle.
        politique = ProviderPolicy(MODE_BACKTEST)
        self.assertEqual(politique.provider_for(produces_views=True), PROVIDER_GROQ)

    def test_gemini_est_refuse_pour_produire_des_vues_en_backtest(self):
        """Le test le plus important du dépôt.

        Gemini connaît 2024-2026. S'il produisait des vues sur une période
        passée, le backtest serait silencieusement invalide — et rien dans
        les chiffres ne le signalerait.
        """
        politique = ProviderPolicy(MODE_BACKTEST)
        with self.assertRaises(FutureLeakError):
            politique.assert_allowed(PROVIDER_GEMINI, produces_views=True)

    def test_les_auditeurs_gardent_gemini_dans_les_deux_modes(self):
        # Ils ne produisent aucune vue : ils constatent, ils ne décident pas.
        # Rien ne peut donc fuiter d'eux vers une allocation.
        for mode in (MODE_LIVE, MODE_BACKTEST):
            politique = ProviderPolicy(mode)
            self.assertEqual(politique.provider_for(produces_views=False), PROVIDER_GEMINI)
            politique.assert_allowed(PROVIDER_GEMINI, produces_views=False)

    def test_en_live_gemini_est_autorise_pour_les_vues(self):
        # Le futur n'est connu de personne : aucune fuite possible.
        politique = ProviderPolicy(MODE_LIVE)
        self.assertEqual(politique.provider_for(produces_views=True), PROVIDER_GEMINI)
        politique.assert_allowed(PROVIDER_GEMINI, produces_views=True)

    def test_un_mode_inconnu_est_refuse_a_la_construction(self):
        # Mieux vaut refuser de démarrer que de choisir un défaut silencieux :
        # un mode mal orthographié ne doit pas retomber sur le mode live.
        with self.assertRaises(ValueError):
            ProviderPolicy("bakctest")

    def test_le_message_derreur_dit_ou_regarder(self):
        # Une exception qui n'oriente pas vers la règle fait perdre le temps
        # qu'elle est censée faire gagner.
        politique = ProviderPolicy(MODE_BACKTEST)
        try:
            politique.assert_allowed(PROVIDER_GEMINI, produces_views=True)
        except FutureLeakError as exc:
            message = str(exc)
            self.assertIn("config.py", message)
            self.assertIn(PROVIDER_GROQ, message)
        else:
            self.fail("FutureLeakError attendue.")


if __name__ == "__main__":
    unittest.main()
