"""Ce que les fichiers Docker promettent, confronté à ce que le code fait.

Aucun conteneur n'est construit ici : ces tests lisent du texte. Ils ne
remplacent donc pas un `docker compose up` — ils attrapent la classe de panne
que ce dépôt combat partout ailleurs, celle qui ne lève AUCUNE erreur.

Cinq couplages, tous constatés en montant réellement la pile le 2026-08-06 :

1. **La sonde de santé.** Elle interroge `/api/power`, servie depuis un
   fichier. La déplacer sur `/api/today` — qui appelle Binance et Kraken —
   ferait déclarer malade une API parfaitement saine au premier incident chez
   un tiers, et le site attendrait indéfiniment un backend qui va bien.
2. **`API_HOST`.** Le défaut du code est `127.0.0.1`, position de sécurité :
   cette API n'a aucune authentification. Dans un conteneur, `127.0.0.1`
   désigne sa propre boucle locale et le port publié ne répond jamais — avec
   un « connection reset » qui ne dit pas pourquoi.
3. **`BACKEND_URL` en ARG, pas en variable d'exécution.** En sortie
   `standalone`, Next SÉRIALISE la configuration résolue au build : la
   destination de la réécriture est figée dans l'image. Le poser à l'exécution
   donnerait un site qui s'affiche et dont seules les données manquent.
4. **`.env` jamais dans une image.** Une clé écrite dans un calque y reste même
   si un calque suivant supprime le fichier : `docker history` la ressort. Les
   clés de ce projet ont déjà dû être régénérées une fois.
5. **`depends_on: service_healthy`.** Observé pour de vrai : le conteneur du
   site a démarré avant que l'API n'écoute, et le premier rendu a échoué en
   `ECONNREFUSED`. Sans cette condition, la démo échoue une fois sur deux au
   démarrage, de façon non reproductible.
"""

import os
import re
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _lire(*parties: str) -> str:
    with open(os.path.join(RACINE, *parties), encoding="utf-8") as f:
        return f.read()


class TestLaSondeDeSante(unittest.TestCase):
    """`/api/power` et jamais `/api/today` — le piège déjà payé en développement."""

    def setUp(self):
        self.dockerfile = _lire("Dockerfile")
        self.compose = _lire("docker-compose.yml")

    def test_les_deux_sondes_interrogent_la_route_servie_depuis_un_fichier(self):
        for nom, texte in (("Dockerfile", self.dockerfile),
                           ("docker-compose.yml", self.compose)):
            with self.subTest(fichier=nom):
                sonde = re.search(r"HEALTHCHECK.*?\n(?:.*\n)*?.*?/api/(\w+)",
                                  texte) or re.search(
                    r"healthcheck:(?:.|\n)*?/api/(\w+)", texte)
                self.assertIsNotNone(sonde, "Aucune sonde de santé trouvée.")
                self.assertEqual(
                    sonde.group(1), "power",
                    "La sonde doit viser une route servie depuis un FICHIER. "
                    "`/api/today` interroge Binance et Kraken : une pile saine "
                    "serait déclarée malade au premier incident chez un tiers.")

    def test_la_route_sondee_ne_touche_ni_le_reseau_ni_un_modele(self):
        """Le fait, pas l'intention : `/api/power` lit un fichier, point."""
        import inspect

        from backend.service.routes import analyses

        source = inspect.getsource(analyses.puissance)
        self.assertIn("_servir", source)
        for interdit in ("fetch_all_prices", "fetch_market_caps", "optimizer_node"):
            self.assertNotIn(interdit, source)


class TestLadresseDecoute(unittest.TestCase):
    """`0.0.0.0` est posé dans le conteneur, JAMAIS dans le code."""

    def test_le_defaut_du_code_reste_la_boucle_locale(self):
        """Cette API n'a aucune authentification. Un défaut ouvert l'exposerait
        au réseau local à la première commande, sans que rien ne le dise —
        `POST /api/agents/run` deviendrait appelable par n'importe qui."""
        from backend import api

        precedent = os.environ.pop("API_HOST", None)
        try:
            self.assertEqual(api._hote_decoute(), "127.0.0.1")
        finally:
            if precedent is not None:
                os.environ["API_HOST"] = precedent

    def test_la_variable_lue_par_le_code_est_CELLE_que_le_conteneur_pose(self):
        """Le couplage exact. Renommer l'une des deux ferait écouter l'API sur
        la boucle du conteneur : le port publié ne répondrait jamais."""
        import inspect

        from backend import api

        self.assertIn('environ.get("API_HOST"', inspect.getsource(api._hote_decoute))
        for nom, texte in (("Dockerfile", _lire("Dockerfile")),
                           ("docker-compose.yml", _lire("docker-compose.yml"))):
            with self.subTest(fichier=nom):
                self.assertRegex(texte, r'API_HOST[=:]\s*"?0\.0\.0\.0"?')

    def test_le_port_publie_est_celui_du_projet(self):
        from backend import api

        compose = _lire("docker-compose.yml")
        self.assertIn(f'"{api.DEFAULT_PORT}:{api.DEFAULT_PORT}"', compose)


class TestLeSiteParleABonneAdresse(unittest.TestCase):
    """`BACKEND_URL` doit être un ARG de build, pas une variable d'exécution."""

    def setUp(self):
        self.dockerfile = _lire("frontend", "Dockerfile")
        self.compose = _lire("docker-compose.yml")

    def test_la_sortie_autonome_est_demandee(self):
        """Sans elle, l'image transporte tout `node_modules` pour servir des
        pages statiques — 567 Mo au lieu de ~150.

        ⚠ SAUF sur Vercel, et l'exception est épinglée avec la règle.
        Constaté au premier déploiement réel (2026-08-07, Next 16.3) : la
        plateforme n'ignore plus `standalone`, son étape `onBuildComplete`
        échoue sur `ENOENT: .next/next-server.js.nft.json` après un build par
        ailleurs vert. La forme conditionnelle garantit les DEUX moitiés —
        Docker garde la sortie autonome (le Dockerfile copie
        `.next/standalone`, il échouerait sans elle), Vercel ne la voit pas.
        """
        config = _lire("frontend", "next.config.ts")
        self.assertIn(
            'output: process.env.VERCEL ? undefined : "standalone"', config,
            "La sortie autonome doit rester demandée PARTOUT SAUF sur Vercel "
            "— inconditionnelle, elle casse le déploiement Vercel ; absente, "
            "elle casse l'image Docker.")

    def test_backend_url_est_un_ARG_car_next_le_fige_au_build(self):
        self.assertIn("ARG BACKEND_URL", self.dockerfile)
        self.assertRegex(
            self.compose, r"args:(?:.|\n)*?BACKEND_URL:\s*http://api:8787",
            "Le compose doit passer BACKEND_URL en `args` (build) et non en "
            "`environment` : en sortie autonome, Next sérialise la "
            "destination de la réécriture au build. Le site s'afficherait, et "
            "seules les données manqueraient.")

    def test_ladresse_est_le_service_et_non_localhost(self):
        """Depuis le conteneur du site, `localhost` désigne le site lui-même."""
        self.assertNotRegex(self.compose, r"BACKEND_URL:\s*http://(localhost|127\.0\.0\.1)")

    def test_le_site_attend_que_lapi_soit_SAINE(self):
        """Constaté en montant la pile : sans cette condition, le premier rendu
        du site part en `ECONNREFUSED` et affiche l'écran de repli « l'API
        locale n'a pas répondu » sur un système qui allait très bien deux
        secondes plus tard."""
        self.assertRegex(self.compose,
                         r"depends_on:(?:.|\n)*?condition:\s*service_healthy")


class TestAucunSecretDansUneImage(unittest.TestCase):
    """Une clé écrite dans un calque y reste : `docker history` la ressort."""

    def test_env_est_exclu_du_contexte_de_build(self):
        ignore = _lire(".dockerignore")
        self.assertRegex(ignore, r"(?m)^\.env$")
        self.assertRegex(ignore, r"(?m)^\.env\.\*$")
        self.assertRegex(ignore, r"(?m)^!\.env\.example$",
                         "Le modèle, lui, doit rester : il ne contient aucune "
                         "valeur, seulement les noms des variables attendues.")

    def test_le_compose_MONTE_le_env_au_lieu_de_le_copier(self):
        compose = _lire("docker-compose.yml")
        self.assertIn("env_file:", compose)
        self.assertRegex(compose, r"required:\s*false",
                         "Les routes qui servent les 31 périodes publiées "
                         "n'ont besoin d'aucune clé : refuser de démarrer sans "
                         "`.env` rendrait la démo de recherche inaccessible.")

    def test_le_dockerfile_ne_copie_jamais_le_env(self):
        for fichier in ("Dockerfile", os.path.join("frontend", "Dockerfile")):
            with self.subTest(fichier=fichier):
                for ligne in _lire(fichier).splitlines():
                    nu = ligne.strip()
                    if nu.startswith("COPY") and ".env" in nu and "example" not in nu:
                        self.fail(f"{fichier} copie un .env : {nu}")


class TestLaCollecteEnConteneur(unittest.TestCase):
    """Le service `collecte` : un environnement, jamais un lieu de stockage.

    Le mode de panne visé vaut des JOURS de quota, et il est silencieux : une
    campagne lancée dans un conteneur sans montage écrirait sa progression
    dans le système de fichiers du conteneur. La reprise suivante ne la
    trouverait pas et repartirait de la période 1 — sans erreur, en rebrûlant
    tout le quota déjà payé. C'est le piège de `chemins.py`, transposé un
    niveau au-dessus.
    """

    def setUp(self):
        compose = _lire("docker-compose.yml")
        debut = compose.index("  collecte:")
        fin = compose.index("  frontend:", debut)
        self.bloc = compose[debut:fin]

    def test_le_depot_entier_est_monte_en_ecriture(self):
        self.assertIn("- .:/app", self.bloc)
        self.assertNotIn(".:/app:ro", self.bloc,
                         "En lecture seule, la progression ne s'écrirait plus "
                         "sur l'hôte : chaque période collectée serait perdue "
                         "à l'arrêt du conteneur.")

    def test_le_service_ne_demarre_jamais_avec_up(self):
        """`docker compose up` monte la DÉMO. Une campagne à quota qui
        partirait en arrière-plan avec elle serait un bouton-piège."""
        self.assertRegex(self.bloc, r'profiles:\s*\["recherche"\]')

    def test_lentree_est_le_module_de_collecte(self):
        """`entrypoint` et non `command` : avec `docker compose run collecte
        --statut`, les arguments s'AJOUTENT à l'entrypoint. En `command`, ils
        le remplaceraient et `--statut` deviendrait la commande du conteneur —
        introuvable, avec un message qui n'aide personne."""
        self.assertIn(
            '["python", "-m", "backend.collect_agents_campaign"]', self.bloc)

    def test_les_cles_sont_exigees_des_le_demarrage(self):
        """`required: true`, contrairement à l'API : une collecte sans clé
        Groq doit échouer à la première seconde avec un message clair, pas au
        premier appel de modèle."""
        self.assertRegex(self.bloc, r"required:\s*true")


class TestLimageEmbarqueCeQuelleSert(unittest.TestCase):
    """Ce qui entre, ce qui reste dehors, et pourquoi."""

    def setUp(self):
        self.dockerfile = _lire("Dockerfile")
        self.ignore = _lire(".dockerignore")

    def test_les_donnees_publiees_sont_dans_limage(self):
        """Elles sont gelées, versionnées et citées par le rapport : elles font
        partie de ce que l'API sert, au même titre que le code."""
        self.assertIn("COPY *.json ./", self.dockerfile)
        self.assertNotRegex(self.ignore, r"(?m)^\*\.json$")

    def test_ce_qui_a_son_propre_contexte_reste_dehors(self):
        """`frontend/` a son propre Dockerfile ; `docs/`, `experiments/` et
        `supabase/` se lisent dans le dépôt, jamais dans un conteneur."""
        for dossier in ("frontend", "docs", "experiments", "supabase"):
            with self.subTest(dossier=dossier):
                self.assertRegex(self.ignore, rf"(?m)^{dossier}$")

    def test_larchive_usdt_est_montee_et_non_copiee(self):
        """`data/` n'est pas versionné et pèse trop pour être reconstruit à
        chaque image. Le monter fait que le télécharger une fois sert à toutes
        les reconstructions."""
        self.assertRegex(self.ignore, r"(?m)^data$")
        self.assertIn("./data:/app/data:ro", _lire("docker-compose.yml"))

    def test_limage_ne_tourne_pas_en_root(self):
        self.assertIn("USER portefeuille", self.dockerfile)
        self.assertIn("USER nextjs", _lire("frontend", "Dockerfile"))


if __name__ == "__main__":
    unittest.main()
