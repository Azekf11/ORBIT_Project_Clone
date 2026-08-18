"""Les défauts trouvés en préparant la release candidate — épinglés un par un.

Chacun de ces tests correspond à un défaut CONSTATÉ à l'exécution le
2026-08-07, jamais à une relecture : API réelle interrogée, pile Docker montée,
et le DOM lu au navigateur. Ils sont regroupés ici plutôt que dispersés parce
qu'ils partagent une cause : le passage du produit à l'anglais et la mise en
conteneur ont chacun laissé derrière eux des chemins que rien n'exerçait.

Aucun ne demande le réseau.
"""

import ast
import os
import pathlib
import re
import unittest

from fastapi.testclient import TestClient

from backend import api, recommendation
from backend.noyau.config import TICKERS

RACINE = pathlib.Path(__file__).resolve().parent.parent


class TestRecomputeRefuseUneVuePartielle(unittest.TestCase):
    """`POST /api/recompute` avec quatre actifs sur cinq rendait un 500 nu.

    Constaté : le corps entier de la réponse valait `'USDT-USD'`. Black-Litterman
    est résolu sur tous les actifs à la fois — `optimiseur.py` construit
    `{t: ai_views[t] for t in ordered_tickers}` — donc un ticker sans vue lève un
    `KeyError`. Deux fautes en une : un 500 pour une erreur d'APPELANT, et un
    message qui ne dit ni ce qui manque ni ce qu'on attendait.
    """

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def test_un_actif_manquant_donne_un_400_qui_le_NOMME(self):
        vues = {t: 1.0 for t in TICKERS if t != "USDT-USD"}
        r = self.client.post("/api/recompute", json={"views_pct": vues,
                                                     "ai_confidence_weight": 0.5})
        self.assertEqual(r.status_code, 400, r.text)
        message = r.json()["error"]
        self.assertIn("USDT-USD", message)
        # Le message doit aussi dire ce qui était attendu : sans ça, l'appelant
        # corrige à l'aveugle.
        for t in TICKERS:
            self.assertIn(t, message)

    def test_un_actif_inconnu_donne_un_400(self):
        vues = {t: 1.0 for t in TICKERS}
        vues["DOGE-USD"] = 1.0
        r = self.client.post("/api/recompute", json={"views_pct": vues,
                                                     "ai_confidence_weight": 0.5})
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("DOGE-USD", r.json()["error"])

    def test_le_refus_ne_coute_AUCUN_appel_reseau(self):
        """Le contrôle est posé avant `market_snapshot()`, et ça se vérifie.

        Si la validation passait après l'instantané de marché, ce test partirait
        chercher des prix chez Binance — donc échouerait hors ligne, ce qui est
        précisément la propriété qu'on veut garantir.
        """
        appels = []

        from backend.service import etat

        vrai = etat.market_snapshot
        etat.market_snapshot = lambda *a, **k: appels.append(1) or vrai(*a, **k)
        try:
            self.client.post("/api/recompute",
                             json={"views_pct": {"BTC-USD": 1.0}})
        finally:
            etat.market_snapshot = vrai
        self.assertEqual(appels, [], "la validation doit précéder tout réseau")


class TestPlafondDeLHorizon(unittest.TestCase):
    """`horizon_jours` n'avait aucune borne haute.

    Constaté sur l'API réelle : `horizon_jours = 99999` répondait 200 avec
    `cout_cumule_pct = 293.868` — une friction supérieure au capital, servie
    sans réserve par la seule route du projet qui produise des euros.
    """

    def test_un_horizon_delirant_est_refuse(self):
        with self.assertRaises(ValueError) as ctx:
            recommendation.UserProfile(capital=1000, horizon_jours=99999)
        self.assertIn(str(recommendation.HORIZON_MAX_JOURS), str(ctx.exception))

    def test_le_plafond_lui_meme_reste_accepte(self):
        profil = recommendation.UserProfile(
            capital=1000, horizon_jours=recommendation.HORIZON_MAX_JOURS)
        self.assertEqual(profil.horizon_jours, recommendation.HORIZON_MAX_JOURS)

    def test_les_horizons_du_produit_passent_toujours(self):
        """90 j, 180 j, 1 an : ce que l'atelier propose réellement."""
        for jours in (30, 90, 180, 365, 730):
            recommendation.UserProfile(capital=1000, horizon_jours=jours)


class TestDiagnosticDesClesEnConteneur(unittest.TestCase):
    """Le bilan de démarrage annonçait « clé CoinGecko manquante » à tort.

    Il testait l'existence d'un FICHIER `.env`. Or `docker compose` injecte les
    variables via `env_file` sans jamais créer ce fichier dans le conteneur, et
    Render les pose depuis son tableau de bord. Constaté : `docker compose up`
    affichait l'avertissement pendant que `/api/today` répondait 200 avec les
    vraies clés. Un avertissement qui crie au loup fait chercher une panne de
    configuration qui n'existe pas.
    """

    def _etat_des_lieux(self) -> str:
        import io
        from contextlib import redirect_stdout

        tampon = io.StringIO()
        with redirect_stdout(tampon):
            api._etat_des_lieux()
        return tampon.getvalue()

    def test_la_cle_dans_lENVIRONNEMENT_suffit_sans_fichier_env(self):
        avant = os.environ.get("COINGECKO_API_KEY")
        os.environ["COINGECKO_API_KEY"] = "clé-de-test"
        try:
            sortie = self._etat_des_lieux()
        finally:
            if avant is None:
                os.environ.pop("COINGECKO_API_KEY", None)
            else:
                os.environ["COINGECKO_API_KEY"] = avant
        self.assertNotIn("COINGECKO_API_KEY absente", sortie)

    def test_sans_cle_du_tout_lavertissement_revient(self):
        avant = os.environ.get("COINGECKO_API_KEY")
        os.environ.pop("COINGECKO_API_KEY", None)
        try:
            sortie = self._etat_des_lieux()
        finally:
            if avant is not None:
                os.environ["COINGECKO_API_KEY"] = avant
        self.assertIn("COINGECKO_API_KEY", sortie)

    def test_le_diagnostic_ne_repose_plus_sur_lexistence_du_fichier(self):
        """Le mode de panne, épinglé à la source.

        Un futur retour à `os.path.exists(".env")` rouvrirait exactement le
        défaut, et aucun autre test ne le verrait : en local le fichier existe,
        donc tout paraîtrait sain.

        ⚠ Le contrôle porte sur l'ARBRE SYNTAXIQUE, jamais sur le texte de la
        fonction. Une première version lisait `ast.get_source_segment` et
        échouait sur le COMMENTAIRE qui explique la correction — lequel cite
        `".env"` pour dire pourquoi on ne le teste plus. C'est la quatrième
        occurrence du piège de la citation dans ce dépôt ; les commentaires
        n'existant pas dans l'AST, y descendre le supprime par construction.
        """
        source = (RACINE / "backend" / "api.py").read_text(encoding="utf-8")
        fonction = next(
            n for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.FunctionDef) and n.name == "_etat_des_lieux"
        )
        litteraux = [
            n.value for n in ast.walk(fonction)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ]
        self.assertIn(
            "COINGECKO_API_KEY", litteraux,
            "le diagnostic doit interroger la variable d'environnement")
        # Aucun `os.path.exists(...)` ne doit porter sur un `.env` : c'est la
        # forme exacte du défaut, et elle se reconnaît dans l'arbre.
        for appel in ast.walk(fonction):
            if not isinstance(appel, ast.Call):
                continue
            if getattr(appel.func, "attr", None) != "exists":
                continue
            cibles = [
                n.value for n in ast.walk(appel)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
            ]
            self.assertNotIn(".env", cibles,
                             "le diagnostic est retombé sur l'existence du fichier")


class TestLimagePeutObeirAuPortDeLHebergeur(unittest.TestCase):
    """L'image cuisait `API_PORT=8787` — donc Render n'aurait jamais démarré.

    Constaté en simulant l'hébergeur : `docker run -e PORT=10000 …` démarrait
    proprement, annonçait « 6/6 analyses présentes », et écoutait sur **8787**.
    Les sondes sur 10000 revenaient en connexion refusée. Render publie le port
    par `PORT` et attend le service dessus : le déploiement aurait échoué sur
    « no open ports detected », après un build vert.

    Pourquoi `test_deploiement.py` ne l'a pas vu : il exerce `_port_decoute()`
    dans un environnement propre. La fonction est CORRECTE — `API_PORT` doit
    primer sur `PORT` quand les deux sont posés. Le défaut n'est pas dans la
    fonction, il est dans la COMPOSITION : cuire `API_PORT` dans l'image donne
    cette priorité à un endroit où l'hébergeur a le dernier mot. Un test qui
    ne regarde qu'un des deux côtés ne peut pas voir un défaut d'assemblage.
    """

    def _dockerfile(self) -> list[str]:
        texte = (RACINE / "Dockerfile").read_text(encoding="utf-8")
        # Hors commentaires : l'explication ci-dessus cite `API_PORT`, et le
        # piège de la citation a déjà coûté trois fois dans ce dépôt.
        return [ligne for ligne in texte.splitlines()
                if not ligne.lstrip().startswith("#")]

    def test_limage_ne_cuit_pas_API_PORT(self):
        for ligne in self._dockerfile():
            self.assertNotRegex(
                ligne, r"\bAPI_PORT\s*=",
                "API_PORT cuit dans l'image masque le PORT de l'hébergeur")

    def test_compose_pose_API_PORT_lui_meme(self):
        """Le retrait ne doit rien changer en local — compose le déclare.

        Sans cette contrepartie, retirer la variable de l'image ferait
        silencieusement basculer le développement local sur le port par défaut.
        """
        compose = (RACINE / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertRegex(compose, r"API_PORT:\s*[\"']?8787")

    def test_la_sonde_de_sante_suit_le_port_reel(self):
        """Une sonde qui écrit 8787 en dur déclare malade un conteneur sain.

        Dès que l'hébergeur impose un autre port, elle interroge un port que
        le serveur n'écoute plus.
        """
        healthcheck = [ligne for ligne in self._dockerfile()
                       if "HEALTHCHECK" in ligne or "urlopen" in ligne]
        self.assertTrue(healthcheck, "plus de HEALTHCHECK dans l'image")
        sonde = "\n".join(healthcheck)
        self.assertIn("API_PORT", sonde)
        self.assertIn("PORT", sonde)
        self.assertNotRegex(
            sonde, r"127\.0\.0\.1:8787",
            "la sonde écrit le port en dur au lieu de le résoudre")


class TestLesMessagesQueLUTILISATEUR_LIT_SontEnAnglais(unittest.TestCase):
    """Le produit est en anglais ; ses messages d'erreur étaient en français.

    Ce n'est pas cosmétique : `frontend/src/lib/api.ts` transporte le champ `error`
    de l'API JUSQU'À L'ÉCRAN (`etat: "absente", raison: erreur`). Chaque chaîne
    ci-dessous s'affichait donc telle quelle sur un site anglais — vérifié au
    navigateur.

    Le contrôle porte sur les arguments d'`erreur()` et de `ValueError` dans les
    modules dont les chaînes remontent dans une réponse HTTP. Il ne dit rien du
    reste du dépôt : commentaires, docstrings et messages internes restent en
    français, et c'est la règle du projet.
    """

    # Fichiers dont une chaîne peut atteindre le corps d'une réponse HTTP.
    # `paper_portfolio.py` en est absent volontairement : aucune route ne
    # l'importe — vérifié — donc ses messages ne sont lus que par qui lit le code.
    SOURCES = (
        "backend/service/reponses.py",
        "backend/service/etat.py",
        "backend/service/modeles.py",
        "backend/service/app.py",
        "backend/service/routes/agents.py",
        "backend/service/routes/analyses.py",
        "backend/service/routes/marche.py",
        "backend/service/routes/produit.py",
        "backend/recommendation.py",
    )

    # Mots-outils français sans homographe anglais courant. `de`, `la`, `pas`,
    # `son`, `plus` sont écartés : ils existent tels quels en anglais ou dans des
    # identifiants, et produiraient des faux positifs.
    FR = re.compile(
        r"\b(lance|lancez|absente?|inconnue?s?|doit|doivent|manquante?s?|vide|"
        r"fichier|jeton|valeur|attendus?|attendue|réessayer|patiente|requêtes?|"
        r"aucune?|chaque|d'abord|avant|après|dans|pour|avec|sans|donc|"
        r"était|sont|être|cette|ces|leur|qui|que|où|déjà|encore|jamais)\b",
        re.I,
    )

    def _chaines_utilisateur(self, chemin: pathlib.Path):
        arbre = ast.parse(chemin.read_text(encoding="utf-8"))
        for noeud in ast.walk(arbre):
            if not isinstance(noeud, ast.Call):
                continue
            nom = getattr(noeud.func, "id", None) or getattr(noeud.func, "attr", None)
            if nom not in ("erreur", "ValueError", "RuntimeError"):
                continue
            for arg in noeud.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    yield noeud.lineno, arg.value
                elif isinstance(arg, ast.JoinedStr):
                    texte = "".join(
                        v.value for v in arg.values
                        if isinstance(v, ast.Constant) and isinstance(v.value, str)
                    )
                    if texte.strip():
                        yield noeud.lineno, texte

    def test_aucun_message_dHTTP_nest_en_francais(self):
        fautes = []
        for rel in self.SOURCES:
            chemin = RACINE / rel
            self.assertTrue(chemin.exists(), f"{rel} a disparu — test à mettre à jour")
            for ligne, texte in self._chaines_utilisateur(chemin):
                mots = self.FR.findall(texte)
                if len(mots) >= 2:
                    fautes.append(f"{rel}:{ligne} — {sorted(set(m.lower() for m in mots))} — {texte[:80]!r}")
        self.assertEqual(
            fautes, [],
            "Ces messages remontent jusqu'à l'écran d'un produit anglais :\n  "
            + "\n  ".join(fautes),
        )

    def test_le_detecteur_attrape_bien_du_francais(self):
        """Le garde-fou du garde-fou.

        Un détecteur qui ne détecte rien passerait vert sur un dépôt entièrement
        français. On lui soumet donc la chaîne EXACTE qui était en production
        avant cette correction.
        """
        avant = "agents_report.json absent : lance d'abord `python3 -m backend.agents.run_agents`."
        self.assertGreaterEqual(len(self.FR.findall(avant)), 2)


class TestLeChiffreGeantSuitLaConventionAnglaise(unittest.TestCase):
    """`GiantStat` écrivait « +0,00 % » au milieu d'une page qui dit « +3.3% ».

    Mesuré dans le DOM du build de production, sur les scènes « The market » et
    « The agents ». La cause : le composant fabrique sa chaîne à la main
    (`.replace(".", ",")` et un suffixe `" %"`) au lieu d'appeler `formatPercent`,
    donc le passage du site à l'anglais ne l'a pas touché.
    """

    def test_plus_aucun_remplacement_du_point_par_une_virgule(self):
        coupables = []
        for chemin in (RACINE / "frontend" / "src").rglob("*.tsx"):
            texte = chemin.read_text(encoding="utf-8")
            # Hors commentaires : le projet a déjà payé trois fois le piège du
            # contrôle textuel qui trouve sa propre citation.
            code = re.sub(r"/\*.*?\*/", "", texte, flags=re.S)
            code = "\n".join(
                ligne for ligne in code.splitlines()
                if not ligne.lstrip().startswith(("//", "*"))
            )
            if 'replace(".", ",")' in code:
                coupables.append(str(chemin.relative_to(RACINE)))
        self.assertEqual(coupables, [], "convention française résiduelle")

    def test_le_suffixe_de_pourcentage_est_colle(self):
        chemin = RACINE / "frontend" / "src" / "components" / "scroll" / "giant-stat.tsx"
        code = "\n".join(
            ligne for ligne in chemin.read_text(encoding="utf-8").splitlines()
            if not ligne.lstrip().startswith(("//", "*"))
        )
        self.assertIn('suffix = "%"', code)
        self.assertNotIn('suffix = " %"', code)

    def test_le_composant_mort_a_bien_disparu(self):
        """`AnimatedNumber` n'avait AUCUN site d'appel et portait le même défaut.

        Le projet a déjà supprimé `header.tsx` pour cette raison exacte : du code
        mort qui porte une affirmation fausse est pire que pas de code.
        """
        self.assertFalse(
            (RACINE / "frontend" / "src" / "components" / "ui" / "animated-number.tsx").exists()
        )


if __name__ == "__main__":
    unittest.main()
