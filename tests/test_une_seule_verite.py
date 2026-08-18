"""Deux calculs d'une même quantité — dont l'un est écrit comme faux.

## Ce que ce fichier tient

Le dépôt a une règle : **une vérité, une déclaration**. Elle est appliquée
partout (les profils viennent de `risk_guard`, les libellés de `strategies`,
les définitions du glossaire). L'audit a trouvé deux endroits où elle avait
cédé, et les deux sont instructifs parce qu'**aucun des deux ne produisait un
chiffre faux le jour de la mesure**.

1. **Le minimum d'actifs.** L'écran des préférences avertit avant soumission
   et recalculait ce minimum avec `ceil(1 / plafond_max)` — la formule que
   `contraintes.py` documente comme FAUSSE, les plafonds n'étant pas
   homogènes. Le front n'avait d'ailleurs pas le choix : la route ne servait
   pas le plafond du refuge. Mesuré sur les trois profils du jour, les deux
   formules coïncident (3, 3, 2). L'écran ne mentait donc pas — il aurait
   menti au premier ajustement de borne, en silence.

2. **Une perte affichée.** L'onglet Recommandation du dashboard écrivait
   `x || 0` : une VaR absente s'affichait « 0.00% », c'est-à-dire « aucun
   risque », sur l'écran dont c'est le sujet. Et il omettait le signe que
   l'onglet Risque, lui, posait : la même grandeur se lisait « 14.9% » d'un
   côté et « −14.9% » de l'autre.

⚠️ La leçon commune : « les deux valeurs coïncident aujourd'hui » n'est pas un
argument. Le dépôt l'a déjà écrit à propos d'un test qui comparait des
constantes au lieu d'exiger la LECTURE depuis le moteur.

Aucun réseau.
"""

import json
import math
import os
import re
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestLeMinimumDactifsEstServiEtNonRecalcule(unittest.TestCase):

    def test_le_moteur_expose_UNE_implementation(self):
        from backend.contraintes import minimum_dactifs

        # Le cas qui distingue les deux formules : des plafonds NON homogènes.
        # Deux actifs à 0,50 suffisent ; `ceil(1 / 0,50)` dirait 2 aussi, mais
        # avec un refuge plus haut le maximum ne suffit plus à conclure.
        self.assertEqual(minimum_dactifs({"a": 0.5, "b": 0.5, "c": 0.5}), 2)
        self.assertEqual(minimum_dactifs({"a": 0.35, "b": 0.35, "c": 0.5}), 3)

    def test_le_temoin_les_deux_formules_PEUVENT_diverger(self):
        """⚠️ Sans ce témoin, tout ce fichier pourrait passer au vert sur un
        jeu de plafonds où les deux formules coïncident — ce qui est
        exactement le cas des profils publiés. Le contrôle ne vaut que si la
        divergence est possible, et démontrée."""
        from backend.contraintes import minimum_dactifs

        plafonds = {"risque1": 0.35, "risque2": 0.35, "refuge": 0.50}
        exact = minimum_dactifs(plafonds)
        naif = math.ceil(1 / max(plafonds.values()))
        self.assertNotEqual(exact, naif,
                            "Le témoin ne démontre plus rien : trouver un cas "
                            "où les deux formules diffèrent.")

    def test_la_route_SERT_le_minimum(self):
        from backend.service.routes.produit import profils

        corps = json.loads(profils().body)
        for nom, p in corps["profils"].items():
            with self.subTest(profil=nom):
                self.assertIn("actifs_minimum", p)
                self.assertIsInstance(p["actifs_minimum"], int)
                self.assertGreaterEqual(p["actifs_minimum"], 1)

    def test_le_minimum_servi_est_celui_du_REFUS(self):
        """La valeur affichée avant soumission doit être celle que le message
        de refus emploiera — sinon l'écran annonce un seuil et le serveur en
        applique un autre."""
        import backend.risk_guard as rg
        from backend.contraintes import minimum_dactifs
        from backend.noyau.config import TICKERS
        from backend.service.routes.produit import profils

        corps = json.loads(profils().body)
        for nom, limites in rg.PROFILS.items():
            plafonds = {
                t: (limites.part_stablecoin_max if t.startswith("USDT")
                    else limites.poids_max_par_actif)
                for t in TICKERS
            }
            with self.subTest(profil=nom):
                self.assertEqual(corps["profils"][nom]["actifs_minimum"],
                                 minimum_dactifs(plafonds))

    def test_lecran_ne_recalcule_PLUS_le_minimum(self):
        chemin = os.path.join(RACINE, "frontend", "src", "components", "compte",
                              "preferences.tsx")
        with open(chemin, encoding="utf-8") as f:
            source = f.read()
        # Hors commentaires : le fichier EXPLIQUE la formule abandonnée.
        code = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
        code = re.sub(r"^\s*//.*$", " ", code, flags=re.MULTILINE)
        self.assertNotIn("Math.ceil(1 /", code)
        self.assertIn("actifs_minimum", code)


class TestLesParametresDuMoteurNeSontJamaisRECOPIES(unittest.TestCase):
    """⚠️ Deux copies, et la seconde faisait MENTIR une étiquette.

    1. `market_cap_sensitivity.py` — une des cinq analyses gelées — portait
       `USDT_MAX_WEIGHT = 0.30` en dur, sous un commentaire affirmant « même
       plafond que l'optimiseur du projet » : une promesse que rien ne tenait.
       Or c'est, d'après le balayage de l'expérience 16, **le paramètre le
       plus influent du système** — 26,74 points sur le net cumulé. Le jour où
       le moteur bougerait sa borne, l'analyse décrirait un optimiseur qui
       n'existe plus, sous un titre annonçant le contraire.

    2. La fenêtre d'estimation était déclarée dans `noyau/backtest.py` ET dans
       `service/etat.py`. Le pire n'est pas la redite : c'est que le CALCUL de
       l'état du jour lisait la copie, tandis que `version_du_moteur()` —
       l'étiquette estampillée sur chaque portefeuille sauvegardé — lisait le
       MOTEUR. Une fenêtre déplacée côté moteur aurait donc produit une
       étiquette annonçant une valeur qui n'a pas servi, dans une table
       append-only dont l'argument EST la reproductibilité.

    Les deux valeurs étaient identiques le jour de la mesure. C'est la marque
    de cette famille de défauts : ils ne produisent rien de faux tant que
    personne ne touche à rien.
    """

    def test_lanalyse_LIT_les_bornes_du_moteur(self):
        from backend import market_cap_sensitivity as mcs
        from backend.noyau import config

        self.assertIs(mcs.USDT_MAX_WEIGHT, config.USDT_MAX_WEIGHT)
        self.assertIs(mcs.CRYPTO_RISK_FREE_RATE, config.CRYPTO_RISK_FREE_RATE)

    def test_lanalyse_ne_REDECLARE_plus_ces_constantes(self):
        """`assertIs` ci-dessus passerait encore si quelqu'un réécrivait
        `USDT_MAX_WEIGHT = 0.30` — les petits flottants ne sont pas internés,
        mais l'égalité d'identité tiendrait par accident sur certaines
        valeurs. On interdit donc l'AFFECTATION, hors commentaires."""
        chemin = os.path.join(RACINE, "backend", "market_cap_sensitivity.py")
        with open(chemin, encoding="utf-8") as f:
            source = f.read()
        code = re.sub(r"^\s*#.*$", " ", source, flags=re.MULTILINE)
        for constante in ("USDT_MAX_WEIGHT", "CRYPTO_RISK_FREE_RATE"):
            with self.subTest(constante=constante):
                self.assertNotRegex(code, rf"^{constante}\s*=", )
        self.assertIn("from .noyau.config import", code)

    def test_la_fenetre_destimation_a_UNE_declaration(self):
        from backend import black_litterman as bl
        from backend.noyau import config
        from backend.service import etat

        self.assertIs(etat.LOOKBACK_JOURS, config.BACKTEST_LOOKBACK_DAYS)
        self.assertIs(bl.BACKTEST_LOOKBACK_DAYS, config.BACKTEST_LOOKBACK_DAYS)

    def test_aucun_module_ne_REAFFECTE_la_fenetre(self):
        """Le contrôle qui porte le sens : c'est la DIVERGENCE possible qui
        était le défaut, pas la redite.

        ⚠️ **Ce test devait au départ être un témoin d'exécution** — patcher
        `config.BACKTEST_LOOKBACK_DAYS` à 240 et vérifier que l'étiquette du
        moteur suit. Il échouait, et **sur du code parfaitement correct** :
        `from .config import X` lie la VALEUR dans l'espace de noms de
        l'importateur au moment de l'import, donc patcher l'attribut du module
        source ne rebinde rien. C'est le cousin exact du piège déjà consigné
        dans ce dépôt (« patcher `sys.modules` ne suffit pas contre
        `from .. import x` »).

        La propriété se vérifie donc là où elle vit : dans la SOURCE. Une
        seule affectation dans tout `backend/`, et c'est celle de `config`.
        """
        affectations = []
        for dossier, _sous, fichiers in os.walk(os.path.join(RACINE, "backend")):
            for nom in sorted(fichiers):
                if not nom.endswith(".py"):
                    continue
                chemin = os.path.join(dossier, nom)
                with open(chemin, encoding="utf-8") as f:
                    code = re.sub(r"^\s*#.*$", " ", f.read(), flags=re.MULTILINE)
                if re.search(r"^BACKTEST_LOOKBACK_DAYS\s*=", code, re.M):
                    affectations.append(os.path.relpath(chemin, RACINE))
        self.assertEqual(affectations, ["backend/noyau/config.py"],
                         "La fenêtre d'estimation est déclarée plus d'une fois.")

    def test_letiquette_du_moteur_porte_encore_la_fenetre(self):
        from backend.service import etat

        self.assertIn("lookback=", etat.version_du_moteur())


if __name__ == "__main__":
    unittest.main()
