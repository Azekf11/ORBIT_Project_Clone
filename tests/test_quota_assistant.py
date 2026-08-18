"""Le quota de l'assistant : 5 questions par jour, et le compte est VRAI.

Deux propriétés distinctes, qu'il ne faut pas confondre :

1. **la RÈGLE** — elle est appliquée par le serveur, avant l'appel de modèle,
   et rien côté client ne peut la contourner : ni un rechargement, ni un
   second onglet, ni une déconnexion, ni un `localStorage.clear()`, ni un
   appel direct à l'API. C'est `refus_ou_reservation` ;
2. **l'AFFICHAGE** — « 4 questions remaining today ». C'est une information,
   comptée elle aussi par le serveur. Un compteur tenu par le navigateur
   informerait faux exactement quand quelqu'un cherche à le contourner.

⚠️ Un échec ne consomme rien. Une question refusée par le budget n'a rien
coûté au fournisseur ; une panne de modèle est remboursée. Facturer une panne
à l'utilisateur serait lui faire payer ce qui n'est pas de son fait.

Aucun accès réseau : le chemin mémoire est exercé, `SUPABASE_URL` vidée.
"""

import os
import threading
import unittest
from unittest import mock

from backend.service import budget_assistant as budget


class _BudgetEnMemoire(unittest.TestCase):
    """⚠️ `backend/` charge `.env` à l'import : sur la machine de l'auteur les
    clés Supabase SONT posées, et le budget basculerait sur Postgres — donc
    sur le réseau. Le piège a déjà coûté 15 s de suite et une table de
    production polluée. On vide les variables ICI, dans le test."""

    def setUp(self):
        self._env = mock.patch.dict(
            os.environ,
            {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": "",
             "ASSISTANT_ATTENTE_SECONDES": "0"},
        )
        self._env.start()
        self.addCleanup(self._env.stop)
        budget._messages.clear()
        budget._messages_globaux.clear()
        self.addCleanup(budget._messages.clear)
        self.addCleanup(budget._messages_globaux.clear)


class TestLeCompteAffiche(_BudgetEnMemoire):

    def test_avant_toute_question_le_restant_est_le_plafond(self):
        self.assertEqual(budget.restants("alice"), 5)

    def test_le_restant_decroit_de_UN_par_question_acceptee(self):
        vus = []
        for _ in range(5):
            self.assertIsNone(budget.refus_ou_reservation("alice"))
            vus.append(budget.restants("alice"))
        self.assertEqual(vus, [4, 3, 2, 1, 0])

    def test_la_SIXIEME_est_refusee(self):
        for _ in range(5):
            budget.refus_ou_reservation("alice")
        refus = budget.refus_ou_reservation("alice")
        self.assertIsNotNone(refus)
        message, _s = refus
        self.assertIn("5", message)
        self.assertEqual(budget.restants("alice"), 0)

    def test_une_question_REFUSEE_ne_consomme_rien(self):
        """Sinon le sixième refus fermerait aussi le septième jour."""
        for _ in range(5):
            budget.refus_ou_reservation("alice")
        for _ in range(3):
            budget.refus_ou_reservation("alice")
        # Toujours 5 lignes, pas 8 : les refus n'ont rien écrit.
        self.assertEqual(len(budget._messages["alice"]), 5)

    def test_une_panne_de_modele_est_REMBOURSEE(self):
        budget.refus_ou_reservation("alice")
        self.assertEqual(budget.restants("alice"), 4)
        budget.annuler("alice")
        self.assertEqual(budget.restants("alice"), 5)

    def test_deux_utilisateurs_ont_des_quotas_INDEPENDANTS(self):
        for _ in range(5):
            budget.refus_ou_reservation("alice")
        self.assertEqual(budget.restants("alice"), 0)
        self.assertEqual(budget.restants("bob"), 5)
        self.assertIsNone(budget.refus_ou_reservation("bob"))


class TestLaRegleEstINCONTOURNABLE(_BudgetEnMemoire):
    """Ce que le client peut faire ne change rien au compte.

    Le quota est indexé par l'identifiant de l'utilisateur VÉRIFIÉ (le `sub`
    du jeton), jamais par une adresse ni par un état de navigateur. Se
    déconnecter, recharger, ouvrir un onglet ou vider le stockage local ne
    touche donc à rien : le serveur n'a jamais lu ces choses-là.
    """

    def test_le_compte_ne_depend_daucun_etat_de_client(self):
        for _ in range(3):
            budget.refus_ou_reservation("alice")
        # Le « rechargement » : un nouvel appel, sans mémoire côté client.
        self.assertEqual(budget.restants("alice"), 2)

    def test_des_appels_SIMULTANES_ne_depassent_pas_le_plafond(self):
        """Cinq crédits, douze fils : exactement cinq passent.

        ⚠️ Sans verrou, deux fils lisent « il reste un crédit » avant que l'un
        d'eux n'écrive — et le plafond est franchi sans qu'aucune ligne de
        code n'ait l'air fausse."""
        acceptes = []
        verrou = threading.Lock()

        def demander():
            if budget.refus_ou_reservation("alice") is None:
                with verrou:
                    acceptes.append(1)

        fils = [threading.Thread(target=demander) for _ in range(12)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        self.assertEqual(len(acceptes), 5)
        self.assertEqual(budget.restants("alice"), 0)

    def test_le_plafond_annonce_est_celui_qui_sapplique(self):
        """Le contrat sert l'interface ; s'il annonçait autre chose que la
        règle, l'écran mentirait sans qu'aucun chiffre soit faux."""
        annonce = budget.contrat()["messages_par_utilisateur"]
        for _ in range(annonce):
            self.assertIsNone(budget.refus_ou_reservation("carol"))
        self.assertIsNotNone(budget.refus_ou_reservation("carol"))


class TestLaRouteRENDLeRestant(unittest.TestCase):
    """L'écran ne compte pas : il lit ce que le serveur lui dit."""

    def test_la_reponse_porte_le_restant(self):
        import ast

        from backend import chemins

        with open(chemins.chemin("backend", "service", "routes",
                                 "assistant.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertIn("questions_restantes", source)
        # Et il vient bien de la fonction serveur, pas d'un calcul local.
        arbre = ast.parse(source)
        appels = {ast.unparse(n.func) for n in ast.walk(arbre)
                  if isinstance(n, ast.Call)}
        self.assertIn("budget_assistant.restants", appels)

    def test_le_front_ne_DECREMENTE_jamais_lui_meme(self):
        """⚠️ La propriété qui compte. Un `restantes - 1` côté React donnerait
        un compte faux au rechargement, dans un second onglet, ou après un
        échec remboursé — et il serait faux exactement là où l'on regarde."""
        import re

        from backend import chemins

        with open(chemins.chemin("frontend", "src", "components", "assistant",
                                 "dock-assistant.tsx"), encoding="utf-8") as f:
            source = f.read()
        sans_commentaires = re.sub(r"^\s*(//|\*|/\*).*$", " ", source,
                                   flags=re.MULTILINE)
        for interdit in ("restantes - 1", "restantes-1", "restantes--",
                         "setRestantes((", "localStorage"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, sans_commentaires)
        # Le seul écrivain est la réponse du serveur.
        self.assertIn("setRestantes(reponse.questions_restantes)",
                      sans_commentaires)


if __name__ == "__main__":
    unittest.main()
