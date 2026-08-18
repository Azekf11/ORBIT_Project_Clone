"""Le produit ne demande JAMAIS à un visiteur d'ouvrir un terminal.

## D'où vient ce fichier

Signalé par l'auteur, lu sur le site déployé :

    « No run on record yet. Start the chain above, or from the command line:
      python3 -m backend.agents.run_agents --journal »

Le mécanisme : **le champ `error` de l'API est transporté jusqu'à l'écran**
par `frontend/src/lib/api.ts`. Un message d'absence qui portait la commande à
lancer devenait donc une instruction de terminal servie à quelqu'un qui visite
une page. Quatre autres chaînes étaient écrites en dur dans le front.

## Pourquoi le contrôle est GLOBAL et non écran par écran

Une règle qu'il faut se rappeler d'appliquer à chaque nouveau message finit
par ne pas l'être. Ce fichier balaie **toutes** les chaînes destinées à
l'écran — celles que le backend produit et celles que le front écrit — donc
il attrape aussi le message qu'on ajoutera dans six mois sans y penser.

⚠️ La leçon payée en l'écrivant : **un garde ne protège que ce qu'il
regarde**, et ce qu'il regarde doit être vérifié par un témoin. D'où
`test_le_balayage_trouve_reellement_des_fichiers` : sans lui, un dossier
déplacé rendrait le contrôle vert en ne vérifiant rien.

⚠️ Il vise les VALEURS montrées, pas la source brute : `service/messages.py`
cite le défaut dans sa docstring pour l'expliquer, et un balayage naïf le
prendrait pour le défaut lui-même. C'est le piège de la citation, payé cinq
fois dans ce dépôt.
"""

import pathlib
import re
import unittest

from backend import chemins
from backend.service import messages

# Ce qu'un visiteur ne doit jamais lire. Les motifs sont des FRAGMENTS
# d'instruction technique, pas des mots interdits en soi : « terminal » peut
# légitimement apparaître dans une page de recherche.
INTERDITS = (
    "python3 -m",
    "python -m",
    "backend.agents",
    "backend.api",
    "run_agents",
    "demarrer.sh",
    "npm run",
    "localhost:8787",
    "127.0.0.1:8787",
    "from the command line",
    "in the project folder",
)

WEB = pathlib.Path(chemins.chemin("frontend", "src"))


def _sans_commentaires(source: str) -> str:
    """Retire les commentaires TS/JSX — un commentaire n'atteint aucun écran.

    ⚠️ `/*` est traité prudemment : une chaîne du dépôt cite « /backend/* »,
    et un découpeur naïf ouvrirait un commentaire de bloc dessus puis
    avalerait la fin du fichier — donc du code réel cesserait d'être vérifié,
    en silence. On ne coupe un bloc que si son `/*` ouvre une LIGNE : c'est
    toujours vrai d'un vrai commentaire, et jamais d'un `/*` au milieu d'une
    chaîne.

    ⚠️ La première version ne coupait que `/**` (JSDoc) et laissait passer
    les blocs `/*` simples : le test accusait alors un commentaire. Un
    découpeur trop étroit produit des faux positifs, un découpeur trop large
    des faux négatifs — et seul le second est dangereux.
    """
    source = re.sub(r"^[ \t]*/\*.*?\*/", " ", source, flags=re.S | re.MULTILINE)
    return re.sub(r"^\s*(//|\*).*$", " ", source, flags=re.MULTILINE)


class TestLesMessagesDeLAPI(unittest.TestCase):
    """Tout ce qui peut atterrir dans un corps `{"error": …}`."""

    def test_aucun_message_dabsence_ne_porte_de_commande(self):
        for label in list(messages._ABSENCE) + ["fichier_inconnu.json"]:
            with self.subTest(label=label):
                texte = messages.absence(label)
                for interdit in INTERDITS:
                    self.assertNotIn(interdit, texte,
                                     f"« {texte} » contient « {interdit} »")

    def test_les_messages_de_vues_nen_portent_pas_non_plus(self):
        for nom in ("VUES_JAMAIS_PRODUITES", "VUES_HORS_HORIZON",
                    "VUES_A_RAFRAICHIR"):
            with self.subTest(message=nom):
                texte = getattr(messages, nom)
                for interdit in INTERDITS:
                    self.assertNotIn(interdit, texte)

    def test_chaque_message_dit_ce_quon_PEUT_faire(self):
        """Un état vide qui constate sans orienter est une impasse.

        ⚠️ Sans ce contrôle, remplacer tous les messages par « Error »
        passerait les tests ci-dessus en supprimant toute aide.
        """
        for label in ("agents_report.json", "agents_run_progress.json"):
            texte = messages.absence(label).lower()
            with self.subTest(label=label):
                self.assertTrue(
                    any(mot in texte for mot in ("run", "start", "analysis")),
                    f"« {texte} » ne dit pas quoi faire.")

    def test_le_journal_du_serveur_GARDE_la_commande(self):
        """Le symétrique : on n'a pas supprimé l'aide, on l'a déplacée.

        Sans ce test, retirer purement et simplement la commande passerait
        tout le reste — et un développeur devant un 404 n'aurait plus rien.
        """
        from unittest import mock
        with mock.patch("builtins.print") as trace:
            messages.journaliser_absence("agents_report.json",
                                         "-m backend.agents.run_agents")
        dit = " ".join(str(c) for c in trace.call_args_list)
        self.assertIn("python3 -m backend.agents.run_agents", dit)


class TestLesChainesDuFront(unittest.TestCase):
    """Ce que le front écrit lui-même, hors commentaires."""

    @classmethod
    def setUpClass(cls):
        cls.fichiers = sorted(
            p for p in WEB.rglob("*")
            if p.suffix in (".tsx", ".ts") and "node_modules" not in str(p)
        )

    def test_le_balayage_trouve_reellement_des_fichiers(self):
        """Un balayage vide passerait au vert sans rien vérifier — le défaut
        exact trouvé dans `test_registre_experiences` cette semaine."""
        self.assertGreater(len(self.fichiers), 50)

    def test_aucun_ecran_ne_donne_de_commande(self):
        coupables = []
        for fichier in self.fichiers:
            source = _sans_commentaires(fichier.read_text(encoding="utf-8"))
            for interdit in INTERDITS:
                if interdit in source:
                    # `api.ts` porte le message du poste LOCAL, choisi par
                    # `messageApiMuette()` sur le nom d'hôte : il n'atteint
                    # jamais un visiteur du site déployé, et
                    # `test_produit_web` prouve ce choix.
                    if fichier.name == "api.ts" and interdit in (
                            "python3 -m", "demarrer.sh", "backend.api",
                            "in the project folder"):
                        continue
                    coupables.append(
                        f"{fichier.relative_to(WEB)} : « {interdit} »")
        self.assertEqual(coupables, [], "\n  ".join([""] + coupables))

    def test_le_message_LOCAL_dapi_ts_reste_la_seule_exception(self):
        """L'exception ci-dessus est bornée à UN fichier et à UN mécanisme.

        Si un second fichier avait besoin de la même dérogation, ce serait le
        signe que le message local a fuité hors de son unique décideur.
        """
        avec_commande = [
            f.relative_to(WEB) for f in self.fichiers
            if "python3 -m" in _sans_commentaires(f.read_text(encoding="utf-8"))
        ]
        self.assertEqual([str(x) for x in avec_commande], ["lib/api.ts"])


class TestLesCORPS_DERREUR(unittest.TestCase):
    """⚠️ **Le second angle mort, et le plus insidieux.**

    Le garde n'interrogeait que `messages._ABSENCE` et trois constantes. Or la
    fonction qui compose le corps des **500** — `erreur_actionnable` — nommait
    une variable d'environnement, `.env`, `.env.example` et le pare-feu de
    l'utilisateur. Ce corps est transporté jusqu'à l'écran par `api.ts` sur six
    routes : un visiteur lisait une consigne de maintenance portant sur une
    machine qui n'est pas la sienne.

    On interroge donc les VALEURS produites, sur des exceptions témoins, et
    plus seulement les constantes qu'on avait pensé à lister.
    """

    # Des pannes réelles, telles que `strict_mode` les fait lever.
    TEMOINS = (
        "[strict] Echec CoinGecko : statut 401",
        "[strict] Binance failed for BTC-USD (BTCUSDT)",
        "[strict] Echec Kraken pour ETH-USD",
        "HTTPSConnectionPool(host='api.binance.com'): Read timed out",
        "ProxyError('Tunnel connection failed: 403 Forbidden')",
        "division by zero",
        "agents_report.json is missing",
    )

    # Ce qui n'a rien à faire dans un corps de réponse, en plus des INTERDITS :
    # ce sont des consignes de MAINTENANCE, pas des commandes.
    CONSIGNES = (".env", "COINGECKO_API_KEY", "firewall", "VPN", "proxy",
                 "api.binance.com", "api.kraken.com")

    def test_aucun_corps_derreur_ne_porte_de_commande_ni_de_consigne(self):
        from backend.service import reponses

        for temoin in self.TEMOINS:
            corps = reponses.erreur_actionnable(RuntimeError(temoin))
            for interdit in INTERDITS + self.CONSIGNES:
                with self.subTest(temoin=temoin[:40], interdit=interdit):
                    self.assertNotIn(interdit, corps)

    def test_chaque_corps_derreur_dit_ce_quon_PEUT_faire(self):
        """Un 500 qui constate sans orienter est une impasse. Sans ce
        contrôle, tout remplacer par « Error » passerait au vert."""
        from backend.service import reponses

        for temoin in self.TEMOINS:
            corps = reponses.erreur_actionnable(RuntimeError(temoin)).lower()
            with self.subTest(temoin=temoin[:40]):
                self.assertIn("try again", corps)

    def test_le_diagnostic_nest_pas_PERDU_il_est_journalise(self):
        """Le témoin inverse : sans lui, tout supprimer passerait au vert.

        La piste d'exploitation reste écrite — au journal du serveur, là où un
        développeur regarde déjà, et plus complète qu'avant puisqu'elle porte
        aussi la classe de l'exception.
        """
        import contextlib
        import io as _io

        from backend.service import reponses

        tampon = _io.StringIO()
        with contextlib.redirect_stdout(tampon):
            reponses.journaliser_panne(
                RuntimeError("[strict] Echec CoinGecko : statut 401"))
        journal = tampon.getvalue()
        self.assertIn("COINGECKO_API_KEY", journal)
        self.assertIn("RuntimeError", journal)


if __name__ == "__main__":
    unittest.main()
