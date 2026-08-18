"""Le profil enregistré est APPLIQUÉ — sinon c'est une promesse non tenue.

## D'où vient ce fichier

`profiles` porte quatre colonnes depuis la migration `0001`. Trois d'entre
elles — `display_name`, `default_risk_profile`, `default_horizon_days` —
n'étaient lues par **aucune ligne** du produit : le lecteur ne sélectionnait
que `default_constraints`. L'atelier repartait donc de « modéré / 180 jours »
pour tout le monde, y compris pour quelqu'un qui avait enregistré autre chose.

C'est la même famille que le défaut déjà signalé par l'auteur sur les
contraintes : *« il continue à donner ses anciens trucs de base »*. Une
préférence stockée sans jamais être appliquée est pire qu'une préférence
absente — c'est une promesse que le produit ne tient pas, et l'utilisateur n'a
aucun moyen de voir laquelle des deux il a.

Aucun réseau : on lit des fichiers du dépôt.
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
    """⚠️ Ce dépôt EXPLIQUE ses décisions, et cite donc parfois ce qu'il
    interdit. Le piège de la citation a déjà été payé cinq fois : tout contrôle
    textuel se fait hors commentaires. Le `/*` n'est retiré qu'en DÉBUT de
    ligne — au milieu d'une chaîne (« /backend/* ») il ouvrirait un faux
    commentaire et ferait cesser la vérification en silence."""
    return re.sub(r"^\s*(//|\*|/\*).*$", " ", source, flags=re.MULTILINE)


class TestLesQuatreColonnesSontLUES(unittest.TestCase):
    """Le lecteur du profil doit demander tout le profil."""

    def test_le_select_porte_les_quatre_colonnes(self):
        source = _sans_commentaires(_lire(*FRONT, "components", "compte",
                                          "preferences.tsx"))
        for colonne in ("display_name", "default_risk_profile",
                        "default_horizon_days", "default_constraints"):
            with self.subTest(colonne=colonne):
                self.assertIn(colonne, source,
                              f"{colonne} n'est pas demandée par le lecteur.")

    def test_lecriture_porte_les_quatre_colonnes(self):
        """Un `upsert` écrit la LIGNE : en omettre une colonne, c'est la
        remettre à son défaut sans que personne ne l'ait demandé."""
        source = _sans_commentaires(_lire(*FRONT, "components", "compte",
                                          "preferences.tsx"))
        bloc = source.split("export async function enregistrerProfil")[1]
        for colonne in ("display_name", "default_risk_profile",
                        "default_horizon_days", "default_constraints"):
            with self.subTest(colonne=colonne):
                self.assertIn(colonne, bloc)

    def test_il_ny_a_QUUN_lecteur_de_profil(self):
        """Deux lecteurs finiraient par rapporter des choses différentes.

        ⚠️ On compte les `.from("profiles")` du front hors commentaires : le
        contrôle échoue si quelqu'un rouvre un second accès direct à la table
        ailleurs que dans le lecteur unique."""
        racine = chemins.chemin(*FRONT)
        sites, examines = [], 0
        for dossier, _sous, fichiers in os.walk(racine):
            for nom in fichiers:
                if not nom.endswith((".ts", ".tsx")):
                    continue
                examines += 1
                with open(os.path.join(dossier, nom),
                          encoding="utf-8") as f:
                    source = _sans_commentaires(f.read())
                if '.from("profiles")' in source:
                    sites.append(os.path.relpath(os.path.join(dossier, nom),
                                                 racine))
        # Le témoin : un balayage qui ne lit presque rien passerait au vert en
        # ne vérifiant rien. La règle est déjà écrite pour le registre des
        # analyses, où un test comptait 0 script sur 8 depuis des semaines.
        self.assertGreater(examines, 50,
                           "Le balayage n'a presque rien lu — il ne prouve rien.")
        self.assertEqual(sites, ["components/compte/preferences.tsx"],
                         f"La table `profiles` est accédée depuis {sites}.")


class TestLatelierAPPLIQUELesDefauts(unittest.TestCase):
    """La moitié qui manquait, et celle qui se voit."""

    def _atelier(self) -> str:
        return _sans_commentaires(
            _lire(*FRONT, "components", "recommandation",
                  "atelier-recommandation.tsx"))

    def test_le_profil_et_lhorizon_enregistres_deplacent_les_selecteurs(self):
        """⚠️ On cherche l'USAGE au point de DÉCISION, pas la présence d'un
        identifiant : `profil.profil_de_risque` apparaîtrait aussi dans un
        import ou un type. C'est l'appel qui déplace l'état qu'il faut."""
        source = self._atelier()
        self.assertIn("setProfil(profil.profil_de_risque)", source)
        self.assertIn("setHorizon(profil.horizon_jours)", source)

    def test_les_defauts_ne_sappliquent_QUUNE_fois_et_pas_apres_une_demande(self):
        """Le mode de panne visé : une réponse lente écrase un profil que
        l'utilisateur vient de choisir à la main. Le produit le contredirait
        sous ses yeux, sans erreur nulle part."""
        source = self._atelier()
        garde = source.split("chargerProfil(identifiant)")[1][:900]
        self.assertIn("defautsAppliques.current", garde)
        self.assertIn("aDejaDemande.current", garde)

    def test_un_visiteur_ANONYME_garde_le_comportement_historique(self):
        """Sans compte, aucun profil n'est chargé et les valeurs de départ
        restent celles d'avant — c'est ce que le backend prouve au flottant
        près sur les contraintes, et la même règle vaut ici."""
        source = self._atelier()
        self.assertIn('useState<string>("modere")', source)
        self.assertIn("useState<number>(180)", source)


class TestUneSeuleTableDeProfils(unittest.TestCase):
    """Deux listes qui nomment les mêmes identifiants finissent par les nommer
    différemment — « Balanced » ici, « Moderate » là, pour la même valeur
    envoyée au serveur."""

    def test_les_profils_et_horizons_sont_declares_UNE_fois(self):
        racine = chemins.chemin(*FRONT)
        declarations = []
        for dossier, _sous, fichiers in os.walk(racine):
            for nom in fichiers:
                if not nom.endswith((".ts", ".tsx")):
                    continue
                with open(os.path.join(dossier, nom),
                          encoding="utf-8") as f:
                    source = _sans_commentaires(f.read())
                if re.search(r"\b(const|let)\s+PROFILS\s*=", source):
                    declarations.append(("PROFILS", nom))
                if re.search(r"\b(const|let)\s+HORIZONS\s*=", source):
                    declarations.append(("HORIZONS", nom))
        self.assertEqual(
            sorted(declarations),
            [("HORIZONS", "profils.ts"), ("PROFILS", "profils.ts")],
            f"Tables déclarées ailleurs qu'en un seul endroit : {declarations}")

    def test_aucune_borne_chiffree_nest_recopiee_dans_le_front(self):
        """⚠️ Les plafonds vivent dans `risk_guard.PROFILS` côté Python et sont
        servis par `/api/profiles`. Les recopier ferait mentir l'écran au
        premier ajustement du garde-fou, sans qu'aucune compilation ne
        bronche."""
        source = _sans_commentaires(_lire(*FRONT, "lib", "profils.ts"))
        for borne in ("0.45", "0.35", "0.60", "0.30", "0.50"):
            with self.subTest(borne=borne):
                self.assertNotIn(borne, source)


class TestLeNomAfficheEstBornePARLaBASE(unittest.TestCase):
    """Le front borne à 60 — et l'écriture passe par PostgREST avec le jeton de
    l'utilisateur, que RLS autorise très légitimement à écrire chez lui. Sans
    borne en base, un compte authentifié y écrit des mégaoctets. Même
    raisonnement que les 4 Ko de `default_constraints`."""

    def _migration(self) -> str:
        return _lire("supabase", "migrations", "0008_nom_affiche_borne.sql")

    def test_la_longueur_est_contrainte(self):
        sql = self._migration()
        self.assertIn("char_length(display_name) <= 60", sql)

    def test_la_chaine_VIDE_est_refusee(self):
        """Deux façons de dire « pas de nom » obligeraient chaque lecteur à
        connaître les deux."""
        self.assertIn("btrim(display_name) <> ''", self._migration())

    def test_la_migration_est_IDEMPOTENTE(self):
        """`verifier.sh` rejoue les migrations deux fois : une migration non
        idempotente casse tout redéploiement."""
        sql = self._migration()
        self.assertEqual(sql.count("IF NOT EXISTS ("), 2)
        self.assertIn("pg_constraint", sql)

    def test_la_borne_du_front_et_celle_de_la_base_COINCIDENT(self):
        """Deux bornes différentes donneraient un champ qui accepte à l'écran
        ce que la base refuse — et le refus arriverait sans explication."""
        front = _sans_commentaires(_lire(*FRONT, "lib", "supabase.ts"))
        m = re.search(r"NOM_MAX\s*=\s*(\d+)", front)
        self.assertIsNotNone(m, "NOM_MAX n'est plus déclaré.")
        self.assertIn(f"<= {m.group(1)}", self._migration())


class TestLecranNinventeRien(unittest.TestCase):
    """Les deux réglages volontairement ABSENTS, et leur raison."""

    def test_aucune_devise_nest_proposee(self):
        """⚠️ Afficher « $ » exigerait un taux de change — donc une source de
        plus, datée et faillible. Multiplier par un taux écrit en dur serait la
        donnée inventée que le principe n°1 interdit, sur le seul écran du
        produit qui montre un montant."""
        source = _sans_commentaires(_lire(*FRONT, "components", "compte",
                                          "identite.tsx"))
        arbre_ok = "currency" not in source.lower()
        self.assertTrue(arbre_ok,
                        "Un sélecteur de devise exige une source de taux.")

    def test_aucun_interrupteur_de_notification(self):
        """Le produit n'envoie aucun courriel hors authentification. Un
        interrupteur qui ne commande rien est un mensonge d'interface."""
        source = _sans_commentaires(_lire(*FRONT, "components", "compte",
                                          "identite.tsx")).lower()
        self.assertNotIn("notification", source)


class TestLeContratAvecLaBASE(unittest.TestCase):
    """Le front ne doit pas inventer de colonne."""

    def test_les_colonnes_citees_par_le_front_EXISTENT_dans_les_migrations(self):
        migrations = ""
        dossier = chemins.chemin("supabase", "migrations")
        for nom in sorted(os.listdir(dossier)):
            if nom.endswith(".sql"):
                with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                    migrations += f.read()
        source = _sans_commentaires(_lire(*FRONT, "components", "compte",
                                          "preferences.tsx"))
        bloc = source.split("export async function chargerProfil")[1][:600]
        citees = re.findall(r"\b(default_\w+|display_name)\b", bloc)
        self.assertGreaterEqual(len(set(citees)), 4,
                                "Le lecteur ne cite plus quatre colonnes.")
        for colonne in set(citees):
            with self.subTest(colonne=colonne):
                self.assertIn(colonne, migrations,
                              f"{colonne} n'existe dans aucune migration.")

    def test_le_type_du_front_couvre_les_quatre_champs(self):
        source = _lire(*FRONT, "lib", "supabase.ts")
        bloc = source.split("export type Profil = {")[1].split("};")[0]
        for champ in ("nom", "profil_de_risque", "horizon_jours", "contraintes"):
            with self.subTest(champ=champ):
                self.assertIn(champ, bloc)


class TestLesInitiales(unittest.TestCase):
    """Une pastille de deux lettres, jamais un téléversement — elle ne peut pas
    devenir un vecteur de contenu hostile ni une facture de stockage."""

    def test_la_fonction_retombe_sur_ladresse_et_jamais_sur_un_nom_invente(self):
        source = _sans_commentaires(_lire(*FRONT, "lib", "supabase.ts"))
        bloc = source.split("export function initiales")[1].split("\n}")[0]
        self.assertIn("courriel", bloc)
        # Jamais de valeur de repli fabriquée qui ressemblerait à un nom.
        self.assertNotIn('"User"', bloc)
        self.assertNotIn('"Anonymous"', bloc)

    def test_le_javascript_des_initiales_est_syntaxiquement_atteignable(self):
        """Un garde bête mais utile : le bloc doit contenir un `return` sur
        chacune de ses branches, sinon la pastille rendrait `undefined`."""
        source = _lire(*FRONT, "lib", "supabase.ts")
        bloc = source.split("export function initiales")[1].split("\n}")[0]
        self.assertGreaterEqual(bloc.count("return"), 3)


class TestAucuneCommandeDansLeNouvelEcran(unittest.TestCase):
    """La règle globale du dépôt, appliquée au fichier neuf.

    `test_aucune_commande_exposee.py` balaie déjà tout le front ; ce contrôle
    est un doublon ASSUMÉ sur le fichier ajouté, parce qu'un écran de compte
    est précisément l'endroit où l'on serait tenté d'expliquer une manipulation.
    """

    def test_lecran_du_compte_ne_nomme_aucune_commande(self):
        for fichier in ("identite.tsx", "vue-compte.tsx"):
            source = _sans_commentaires(
                _lire(*FRONT, "components", "compte", fichier))
            for interdit in ("python3", "python ", "npm ", "./demarrer",
                             "backend.api", "backend.agents", "localhost:"):
                with self.subTest(fichier=fichier, interdit=interdit):
                    self.assertNotIn(interdit, source)


if __name__ == "__main__":
    unittest.main()
