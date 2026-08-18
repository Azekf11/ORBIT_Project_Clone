"""Les écrans distinguent « je ne sais pas encore » de « il n'y a rien ».

## D'où vient ce fichier

Un audit du produit déployé a trouvé trois écrans qui AFFIRMENT là où ils
devraient attendre — et le troisième laissait un chemin sans issue :

1. **la salle des agents** annonçait « No run recorded yet » **avant d'avoir
   lu quoi que ce soit**, et le maintenait quand le serveur répondait 500. Or
   le palier gratuit met de 23 s à 54 s à se réveiller (mesuré) : pendant tout
   ce temps, le produit niait une course qui pouvait très bien tourner ;
2. **l'écran de réinitialisation** rendait toute erreur de GoTrue comme « ce
   lien a expiré », y compris une panne réseau — sur un lien parfaitement
   valide. L'utilisateur repart alors en demander un autre, qui échouera de la
   même façon. La distinction existait déjà sur l'écran de connexion et
   n'avait pas été portée ici ;
3. **le compte était inatteignable au doigt** : le lien de la barre porte
   `hidden … sm:block`, et `/account` ne figurait pas dans le menu mobile —
   qui est alors le seul chemin possible.

Aucun réseau : on lit le front.
"""

import os
import re
import unittest

from backend import chemins

FRONT = ("frontend", "src")


def _lire(*chemin: str) -> str:
    with open(chemins.chemin(*chemin), encoding="utf-8") as f:
        return f.read()


def _sans_commentaires(source: str) -> str:
    """Le piège de la citation, payé six fois : ces fichiers EXPLIQUENT les
    formulations qu'ils remplacent."""
    source = re.sub(r"^[ \t]*/\*.*?\*/", " ", source, flags=re.S | re.MULTILINE)
    return re.sub(r"^\s*(//|\*).*$", " ", source, flags=re.MULTILINE)


class TestLaSalleDesAgentsNAFFIRMEPasAvantDeSavoir(unittest.TestCase):

    def _source(self) -> str:
        return _sans_commentaires(
            _lire(*FRONT, "components", "agents", "salle-des-agents.tsx"))

    def test_les_TROIS_etats_de_lecture_existent(self):
        source = self._source()
        for etat in ('"pas_encore"', '"aucune"', '"injoignable"'):
            with self.subTest(etat=etat):
                self.assertIn(etat, source)

    def test_lecran_attend_au_lieu_de_NIER(self):
        """Le contrôle qui compte : la phrase « aucune course » ne doit pas
        pouvoir sortir tant que rien n'a été lu."""
        source = self._source()
        self.assertIn('lecture === "pas_encore"', source)
        self.assertIn("Checking whether a run is in progress", source)

    def test_une_API_injoignable_nest_pas_UNE_ABSENCE_DE_COURSE(self):
        """Deux causes différentes, deux gestes différents. Les confondre
        fait conclure que le produit ne marche pas alors qu'il se réveille."""
        source = self._source()
        self.assertIn('lecture === "injoignable"', source)
        self.assertIn("could not reach the analysis service", source)

    def test_le_serveur_qui_REPOND_tranche_bien(self):
        """Le témoin inverse : sans lui, tout laisser à « pas_encore » ferait
        tourner un chargeur pour toujours et passerait les tests ci-dessus."""
        source = self._source()
        self.assertGreaterEqual(source.count('setLecture("aucune")'), 3)


class TestLaReinitialisationNACCUSEPasLeLien(unittest.TestCase):

    def _source(self) -> str:
        return _sans_commentaires(
            _lire(*FRONT, "components", "compte", "reinitialisation.tsx"))

    def test_une_panne_RESEAU_est_distinguee_dun_lien_mort(self):
        source = self._source()
        self.assertIn("estPanneReseau", source)
        self.assertIn("Your link is probably", source)

    def test_les_deux_chemins_de_lien_passent_par_la_DISTINCTION(self):
        """PKCE (`?code=`) et lien admin (`#access_token`) : les deux, sinon
        la moitié des liens garde l'ancien défaut."""
        source = self._source()
        self.assertEqual(source.count("versEchec(error)"), 2)

    def test_la_distinction_est_DECLAREE_une_seule_fois(self):
        """Deux copies divergeraient : l'une classerait un statut 0 en panne,
        l'autre non, et le même incident donnerait deux écrans."""
        auth = _sans_commentaires(
            _lire(*FRONT, "components", "compte", "authentification.tsx"))
        champs = _sans_commentaires(
            _lire(*FRONT, "components", "compte", "champs.tsx"))
        self.assertNotIn("function estPanneReseau", auth)
        self.assertIn("export function estPanneReseau", champs)


class TestLeCompteEstAtteignableAuDOIGT(unittest.TestCase):

    def _nav(self) -> str:
        return _sans_commentaires(
            _lire(*FRONT, "components", "produit", "nav.tsx"))

    def test_le_menu_mobile_porte_une_entree_de_compte(self):
        source = self._nav()
        self.assertIn('"/account"', source)
        self.assertIn('titre: "Account"', source)

    def test_lentree_suit_les_MEMES_gardes_que_le_lien_de_la_barre(self):
        """Une porte qui ne mène nulle part est pire que pas de porte : si les
        comptes ne sont pas configurés, l'entrée n'existe pas."""
        source = self._nav()
        self.assertIn("comptesDisponibles", source)
        self.assertIn('session.etat === "chargement"', source)

    def test_le_libelle_suit_letat_de_session(self):
        self.assertIn('session.etat === "connecte" ? "Account" : "Sign in"',
                      self._nav())

    def test_le_menu_rend_la_liste_CALCULEE_et_non_la_constante(self):
        """⚠️ Le mode de panne exact : ajouter le groupe et continuer de rendre
        `GROUPES` laisserait le défaut intact, avec du code qui a l'air juste.
        C'est l'usage au point de rendu qu'il faut interroger."""
        source = self._nav()
        self.assertIn("{groupes.map(", source)
        self.assertNotIn("{GROUPES.map(", source)


class TestLatelierNOUBLIEPasLesPreferences(unittest.TestCase):
    """⚠️ **Le défaut de correction le plus sérieux de l'audit.**

    `demander` lit `prefs` mais ne le déclarait pas dans ses dépendances : la
    fermeture mémoïsée gardait `prefs = null`. Pour un utilisateur dont les
    défauts enregistrés valent déjà l'état initial (« modéré », 180 j), RIEN ne
    change, la fonction n'est jamais recréée, et sa demande part **sans ses
    exclusions** — pendant que l'écran présente le résultat comme s'il les
    avait respectées.

    C'est le reproche déjà reçu — « il continue à donner le même
    portefeuille » — par un second chemin, silencieux celui-là.
    """

    def test_prefs_figure_dans_les_dependances_de_la_demande(self):
        source = _sans_commentaires(
            _lire(*FRONT, "components", "recommandation",
                  "atelier-recommandation.tsx"))
        # Le tableau de dépendances de `demander`, repéré par ce qui le suit
        # immédiatement dans le fichier.
        m = re.search(r"\}, \[capital, profil, horizon([^\]]*)\]\);", source)
        self.assertIsNotNone(m, "Le tableau de dépendances n'est plus lisible.")
        self.assertIn("prefs", m.group(1),
                      "`prefs` est lu dans la demande mais absent de ses "
                      "dépendances : les contraintes de l'utilisateur seront "
                      "abandonnées en silence.")

    def test_la_demande_lit_bien_prefs(self):
        """Le témoin : si la lecture disparaissait, le test ci-dessus
        deviendrait sans objet et passerait au vert pour rien."""
        source = _sans_commentaires(
            _lire(*FRONT, "components", "recommandation",
                  "atelier-recommandation.tsx"))
        self.assertIn("contraintes: prefs", source)



class TestLaPaletteMENELaOuLeMotEstEmploye(unittest.TestCase):
    """⚠️ Les dix mots du glossaire menaient tous à `/backtest` — **huit n'y
    figurent pas**. On cherchait « covariance », on atterrissait sur une page
    qui ne l'écrit nulle part, et l'on en concluait que la recherche ne marche
    pas. Une destination fausse coûte plus qu'un lien absent."""

    ROUTES = {
        "vue-markets.tsx": "/markets",
        "vue-backtest.tsx": "/backtest",
        "vue-ai-lab.tsx": "/ai-lab",
        "vue-ai.tsx": "/ai",
        "vue-dashboard.tsx": "/dashboard",
        "atelier-recommandation.tsx": "/portfolio",
        "page.tsx": "/",
    }

    def _table(self) -> "dict[str, str]":
        source = _lire(*FRONT, "lib", "glossaire.ts")
        bloc = source.split("PAGE_DU_MOT")[1].split("};")[0]
        return dict(re.findall(r'"?([a-z-]+)"?:\s*"([^"]+)"', bloc))

    def _routes_du_mot(self, mot: str) -> "set[str]":
        """Où `<Terme cle="mot">` est RÉELLEMENT rendu."""
        racine = chemins.chemin(*FRONT)
        trouvees = set()
        for dossier, _sous, fichiers in os.walk(racine):
            for nom in fichiers:
                if not nom.endswith((".ts", ".tsx")):
                    continue
                with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                    if re.search(rf'<Terme cle="{re.escape(mot)}"', f.read()):
                        trouvees.add(self.ROUTES.get(nom, nom))
        return trouvees

    def test_chaque_mot_du_glossaire_a_sa_page(self):
        mots = re.findall(
            r'^\s+"?([a-z-]+)"?:',
            _lire(*FRONT, "lib", "glossaire.ts").split("GLOSSAIRE")[1]
            .split("};")[0], re.M)
        table = self._table()
        # Le témoin : une table vide passerait la boucle suivante en silence.
        self.assertGreaterEqual(len(table), 8, "PAGE_DU_MOT n'est plus lisible.")
        for mot in dict.fromkeys(mots):
            with self.subTest(mot=mot):
                self.assertIn(mot, table)

    def test_chaque_page_annoncee_EMPLOIE_vraiment_le_mot(self):
        """Le contrôle qui compte. Sans lui, la table pourrait pointer
        n'importe où — ce qu'elle faisait, en pointant partout au même
        endroit."""
        for mot, page in self._table().items():
            with self.subTest(mot=mot):
                reelles = self._routes_du_mot(mot)
                self.assertIn(
                    page, reelles,
                    f"« {mot} » est annoncé sur {page} mais rendu sur "
                    f"{sorted(reelles) or 'aucune page'}.")

    def test_la_palette_LIT_la_table_au_lieu_dun_litteral(self):
        source = _sans_commentaires(_lire(*FRONT, "lib", "recherche.ts"))
        self.assertIn("href: PAGE_DU_MOT[mot]", source)


class TestLeMotDePasseSeChangeSANSCourriel(unittest.TestCase):
    """La section Sécurité ne couvrait que le TOTP : le seul chemin pour
    changer son mot de passe passait par « mot de passe oublié », donc par une
    boîte aux lettres — le parcours de quelqu'un qui l'a PERDU, imposé à
    quelqu'un qui l'a en tête."""

    def _ecran(self) -> str:
        return _sans_commentaires(
            _lire(*FRONT, "components", "compte", "mot-de-passe.tsx"))

    def test_lecran_est_MONTE_dans_la_section_securite(self):
        """Un composant écrit et jamais monté est du code mort qui a l'air
        d'une fonctionnalité."""
        securite = _sans_commentaires(
            _lire(*FRONT, "components", "compte", "securite.tsx"))
        self.assertIn("<ChangerLeMotDePasse />", securite)

    def test_cest_GOTRUE_qui_pose_le_mot_de_passe(self):
        """⚠️ Aucun hachage écrit à la main : c'est la source classique de
        cette famille de failles, et notre schéma n'a aucune colonne de mot
        de passe."""
        source = self._ecran()
        self.assertIn("auth.updateUser({ password:", source)
        for interdit in ("bcrypt", "scrypt", "sha256", "createHash", "salt"):
            with self.subTest(interdit=interdit):
                self.assertNotIn(interdit, source)

    def test_les_primitives_sont_PARTAGEES_avec_la_reinitialisation(self):
        """Deux jauges de force, ou deux règles de longueur, finiraient par
        diverger : le même mot de passe accepté ici et refusé là."""
        source = self._ecran()
        for primitive in ("ChampMotDePasse", "ForceMotDePasse",
                          "BoutonPrincipal", "estPanneReseau"):
            with self.subTest(primitive=primitive):
                self.assertIn(primitive, source)
        self.assertIn('from "./champs"', source)

    def test_une_panne_RESEAU_nest_pas_un_refus(self):
        self.assertIn("estPanneReseau(error)", self._ecran())


if __name__ == "__main__":
    unittest.main()
