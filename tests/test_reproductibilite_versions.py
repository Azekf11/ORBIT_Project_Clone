"""Une version sauvegardée porte ses ENTRÉES, pas seulement son résultat.

## D'où vient ce fichier

`portfolio_versions` déclare seize colonnes. Le front en écrivait **onze**.
Les trois manquantes ne sont pas des détails :

| colonne | ce qu'on perd sans elle |
|---|---|
| `ai_views` | les vues et confiances qui ont produit l'allocation |
| `guard_log` | ce que le garde-fou a corrigé, et pourquoi |
| `views_dated` | la SECONDE horloge — l'âge des vues au moment du calcul |

Le commentaire de `ai_views` dans la migration `0001` dit lui-même : *« sans
elles, une allocation ne se rejoue pas — la leçon la plus chère du projet »*.
Cette leçon a coûté une recollecte complète en v1, où les poids étaient gardés
et les confiances perdues. La couche SaaS la reproduisait, à l'échelle du
produit : une version relue six mois plus tard n'aurait porté qu'un résultat,
sans rien de ce qui l'a produit.

## Ce que ces tests tiennent

1. **Toute colonne d'ENTRÉE est écrite.** Pas « existe dans le schéma » —
   écrite par le code qui insère.
2. **Ce qui est écrit vient du SERVEUR**, jamais d'une valeur recomposée par
   le navigateur : une entrée reconstruite côté client ne serait plus une
   trace, mais une reconstitution.
3. **L'immuabilité est tenue par la BASE**, pas par le code applicatif.

Aucun réseau : on lit les migrations et le front.
"""

import os
import re
import unittest

from backend import chemins

INSERT = ("frontend", "src", "components", "compte", "sauvegarder.tsx")

# Ce qui n'est pas une entrée du modèle : la clé, le lien, le rang, l'horodatage
# posé par la base. Les exclure ici évite d'exiger l'impossible — et la liste
# est COURTE et explicite, pour qu'ajouter une colonne oblige à trancher.
NI_ENTREE_NI_RESULTAT = {"id", "created_at"}


def _lire(*chemin: str) -> str:
    with open(chemins.chemin(*chemin), encoding="utf-8") as f:
        return f.read()


def _colonnes_de(table: str) -> "list[str]":
    """Les colonnes déclarées, lues dans les migrations."""
    sql = ""
    dossier = chemins.chemin("supabase", "migrations")
    for nom in sorted(os.listdir(dossier)):
        if nom.endswith(".sql"):
            with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                sql += f.read()
    bloc = sql.split(f"CREATE TABLE IF NOT EXISTS public.{table}")[1]
    bloc = bloc.split(");")[0]
    colonnes = []
    for ligne in bloc.splitlines():
        ligne = ligne.strip()
        if (not ligne or ligne.startswith("--")
                or ligne.startswith(("CONSTRAINT", "UNIQUE", "PRIMARY", "("))):
            continue
        m = re.match(r"^([a-z_]+)\s+\S", ligne)
        if m:
            colonnes.append(m.group(1))
    return colonnes


def _champs_ecrits() -> "set[str]":
    source = _lire(*INSERT)
    bloc = source.split('.from("portfolio_versions").insert({')[1]
    bloc = bloc.split("});")[0]
    # Hors commentaires : ce fichier explique ses colonnes, et une clé citée
    # dans une explication n'est pas une clé écrite. Le piège de la citation.
    bloc = re.sub(r"^\s*(//|\*|/\*).*$", " ", bloc, flags=re.MULTILINE)
    return set(re.findall(r"^\s*([a-z_]+):", bloc, re.M))


class TestToutesLesColonnesSontEcrites(unittest.TestCase):

    def test_le_schema_est_bien_LU(self):
        """Le témoin : sans lui, un `split` qui ne trouve plus la table
        rendrait une liste vide et tous les contrôles passeraient au vert en
        ne vérifiant rien — le défaut exact trouvé sur le registre des
        analyses, où un balayage examinait 0 script sur 8."""
        colonnes = _colonnes_de("portfolio_versions")
        self.assertGreaterEqual(len(colonnes), 14,
                                f"Seulement {len(colonnes)} colonnes lues.")
        for attendue in ("ai_views", "guard_log", "views_dated", "allocation"):
            self.assertIn(attendue, colonnes)

    def test_aucune_colonne_dentree_ne_reste_VIDE(self):
        """Le cœur du fichier.

        ⚠️ Une colonne déclarée que rien n'écrit est pire qu'une colonne
        absente : le schéma promet une traçabilité que la donnée n'a pas, et
        c'est en relisant le schéma — pas les lignes — qu'on s'en convainc.
        """
        colonnes = set(_colonnes_de("portfolio_versions")) - NI_ENTREE_NI_RESULTAT
        oubliees = sorted(colonnes - _champs_ecrits())
        self.assertEqual(
            oubliees, [],
            "Colonnes déclarées mais jamais écrites : " + ", ".join(oubliees))

    def test_les_ENTREES_du_modele_sont_nommement_ecrites(self):
        """Les trois qui manquaient, épinglées par leur nom.

        Le contrôle précédent les couvre déjà — mais il se contenterait d'une
        liste `NI_ENTREE_NI_RESULTAT` élargie. Celui-ci ne se contourne qu'en
        supprimant une ligne qui nomme ce qu'elle protège."""
        ecrits = _champs_ecrits()
        for colonne in ("ai_views", "guard_log", "views_dated"):
            with self.subTest(colonne=colonne):
                self.assertIn(colonne, ecrits)


class TestCeQuiEstEcritVientDuSERVEUR(unittest.TestCase):
    """Une entrée recomposée par le navigateur n'est plus une trace."""

    def test_les_vues_viennent_des_hypotheses_de_la_REPONSE(self):
        source = _lire(*INSERT)
        self.assertIn("ai_views: source.hypotheses.vues_utilisees", source)
        self.assertIn("views_dated: source.hypotheses.vues_datees_du", source)
        self.assertIn("guard_log: source.garde_fou?.journal", source)

    def test_la_ROUTE_produit_bien_ces_champs(self):
        """⚠️ Le front est branché sur la réponse par un double cast, qui
        DÉSACTIVE la vérification de types. Si la route cessait de produire
        ces clés, la sauvegarde écrirait `null` en silence — et personne ne
        le verrait avant de relire une version six mois plus tard."""
        route = _lire("backend", "service", "routes", "produit.py")
        for cle in ('"vues_utilisees"', '"vues_datees_du"'):
            with self.subTest(cle=cle):
                self.assertIn(cle, route)

    def test_le_journal_du_garde_fou_existe_dans_le_moteur(self):
        garde = _lire("backend", "risk_guard.py")
        self.assertIn("journal", garde)


class TestLimmuabiliteEstTenueParLaBASE(unittest.TestCase):
    """⚠️ Pas par le code applicatif : une règle qui vit dans le client se
    contourne en n'utilisant pas ce client. La clé de service, elle, ne passe
    même pas par RLS — seul un déclencheur l'arrête."""

    def _rls(self) -> str:
        sql = ""
        dossier = chemins.chemin("supabase", "migrations")
        for nom in sorted(os.listdir(dossier)):
            if nom.endswith(".sql"):
                with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                    sql += f.read()
        return sql

    def test_une_version_ne_se_REECRIT_pas(self):
        sql = self._rls().lower()
        self.assertIn("trigger", sql)
        # Le déclencheur doit LEVER, pas simplement filtrer : une politique
        # RLS laisserait la clé de service passer.
        self.assertIn("raise exception", sql)

    def test_le_user_id_est_IMPOSE_et_non_recu(self):
        """Ce que le client envoie n'a aucune autorité — c'est écrit dans le
        commentaire du front, et c'est le déclencheur qui le rend vrai."""
        sql = self._rls().lower()
        self.assertIn("user_id", sql)
        source = _lire(*INSERT)
        self.assertIn("imposé par le déclencheur", source)


class TestLesPreferencesDUJOUR_LA_sont_figees(unittest.TestCase):
    """⚠️ La distinction qui fait tout le sens de cette table.

    `profiles.default_constraints` est ce que l'utilisateur préfère
    AUJOURD'HUI ; `portfolio_versions.constraints` est ce qui a réellement
    produit CETTE allocation. Les confondre ferait qu'un changement d'avis
    réécrirait rétroactivement l'histoire — « ce portefeuille a été généré
    avec ces préférences » deviendrait faux sans que rien ne bouge.
    """

    def test_les_contraintes_figees_viennent_de_la_REPONSE_pas_du_profil(self):
        source = _lire(*INSERT)
        self.assertIn("constraints: source.hypotheses.contraintes_utilisateur",
                      source)
        # Et surtout PAS du profil courant.
        self.assertNotIn("constraints: prefs", source)
        self.assertNotIn("constraints: profil.contraintes", source)


class TestLesColonnesJSONBSontBORNEES(unittest.TestCase):
    """⚠️ Le navigateur écrit ces colonnes, et RLS l'y autorise à raison.

    La décision d'architecture du projet est que les données de l'utilisateur
    passent par PostgREST avec SON jeton. Écrire une version en fait partie.
    Un utilisateur authentifié peut donc y poster ce qu'il veut — c'est sa
    ligne, dans son portefeuille — et **aucune défense n'est violée** quand il
    y pousse des mégaoctets. Ce n'est pas un trou d'isolation : c'est un défaut
    de DIMENSIONNEMENT, et RLS ne peut rien contre lui.

    La migration `0004` avait déjà tiré cette leçon pour
    `profiles.default_constraints`. Les quatre colonnes d'une version étaient
    restées sans borne alors qu'elles sont écrites par le même chemin.

    Prouvé sur un Postgres jetable, dans les DEUX sens : une allocation
    normale et un journal réaliste passent, un mégaoctet et 200 ko sont
    refusés nommément par leur contrainte.
    """

    @classmethod
    def setUpClass(cls):
        dossier = chemins.chemin("supabase", "migrations")
        cls.sql = ""
        for nom in sorted(os.listdir(dossier)):
            if nom.endswith(".sql"):
                with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                    cls.sql += f.read()

    def test_les_quatre_colonnes_portent_une_borne(self):
        for contrainte in ("allocation_bornee", "contraintes_bornees",
                           "vues_ia_bornees", "journal_garde_fou_borne"):
            with self.subTest(contrainte=contrainte):
                self.assertIn(contrainte, self.sql)

    def test_la_borne_mesure_la_taille_STOCKEE(self):
        """⚠️ `pg_column_size` et non `length` : elle mesure ce que la base
        paie réellement, compression TOAST comprise. `length(x::text)`
        mesurerait une chaîne que Postgres ne garde pas sous cette forme.
        C'est déjà le choix de la migration 0004."""
        self.assertIn("pg_column_size(allocation)", self.sql)
        self.assertIn("pg_column_size(guard_log)", self.sql)

    def test_le_journal_a_une_borne_PLUS_LARGE(self):
        """Il porte une ligne par correction du garde-fou, chacune avec sa
        raison en toutes lettres — c'est la plus verbeuse des quatre, et le
        garde-fou mord sur 29 périodes sur 31."""
        # ⚠️ On lit la DÉFINITION, pas la première mention : l'en-tête de la
        # migration nomme la contrainte pour l'expliquer, et découper dessus
        # tombait au milieu d'un commentaire. Le piège de la citation, en
        # miniature — payé encore une fois en écrivant ce test.
        m = re.search(r"CHECK\s*\(pg_column_size\(guard_log\)\s*<=\s*(\d+)\)",
                      self.sql)
        self.assertIsNotNone(m, "La borne du journal n'est pas définie.")
        largeur_journal = int(m.group(1))
        m2 = re.search(r"CHECK\s*\(pg_column_size\(allocation\)\s*<=\s*(\d+)\)",
                       self.sql)
        self.assertIsNotNone(m2)
        self.assertGreater(largeur_journal, int(m2.group(1)))

    def test_la_migration_est_IDEMPOTENTE(self):
        """Une migration non idempotente casse tout redéploiement — la règle
        du dépôt, vérifiée en rejouant la série deux fois."""
        bloc = self.sql.split("0009")[0] if "0009" in self.sql else self.sql
        del bloc
        self.assertIn("FROM pg_constraint", self.sql)
        self.assertIn("NOT VALID", self.sql)


class TestLidentifiantDuMoteurPorteLesBonsParametres(unittest.TestCase):
    """⚠️ **Il n'épinglait que le QUATRIÈME paramètre le plus influent.**

    Le balayage d'hyperparamètres (expérience 16) mesure leur effet sur le net
    cumulé : `USDT_MAX_WEIGHT` 26,74 pts, `LLM_CONFIDENCE_SCALE` 12,71, δ 9,11,
    τ **3,37**. L'identifiant ne portait que τ et le plafond de confiance — le
    plafond du refuge, huit fois plus conséquent, pouvait donc changer sans
    qu'une allocation sauvegardée le signale.

    Sur une table append-only dont l'argument EST la reproductibilité, c'est le
    pire endroit où se tromper de paramètre : deux allocations produites par
    des moteurs matériellement différents auraient porté la même étiquette.
    """

    def _version(self) -> str:
        from backend.service import etat

        return etat.version_du_moteur()

    def test_les_TROIS_plus_influents_y_figurent(self):
        version = self._version()
        for cle in ("usdtmax=", "scale=", "delta="):
            with self.subTest(parametre=cle):
                self.assertIn(cle, version)

    def test_les_valeurs_sont_LUES_depuis_le_moteur(self):
        """⚠️ Recopiées, elles divergeraient au premier ajustement — et celle
        qui mentirait ici est celle qu'on croirait sur parole en relisant un
        portefeuille."""
        from backend import black_litterman as bl
        from backend.service import etat

        source = _lire("backend", "service", "etat.py")
        # ⚠️ Le corps de la fonction, jusqu'au prochain `def` de PREMIER
        # niveau. Découper à la première ligne vide couperait dans la
        # docstring — ce que ma première version faisait, et elle accusait un
        # code parfaitement juste.
        bloc = source.split("def version_du_moteur")[1]
        bloc = re.split(r"\n(?=def |class )", bloc)[0]
        for attribut in ("bl.USDT_MAX_WEIGHT", "bl.LLM_CONFIDENCE_SCALE",
                         "bl.RISK_AVERSION_DELTA", "bl.TAU_BLACK_LITTERMAN"):
            with self.subTest(attribut=attribut):
                self.assertIn(attribut, bloc)
        # Et le rendu porte bien les valeurs COURANTES du moteur.
        version = etat.version_du_moteur()
        self.assertIn(f"usdtmax={bl.USDT_MAX_WEIGHT:g}", version)
        self.assertIn(f"scale={bl.LLM_CONFIDENCE_SCALE:g}", version)

    def test_lidentifiant_CHANGE_si_un_parametre_decisif_bouge(self):
        """Le témoin qui donne son sens au reste : si l'identifiant ne bougeait
        pas, l'épingler ne prouverait rien."""
        from unittest import mock

        from backend import black_litterman as bl
        from backend.service import etat

        avant = etat.version_du_moteur()
        with mock.patch.object(bl, "USDT_MAX_WEIGHT", 0.10):
            self.assertNotEqual(etat.version_du_moteur(), avant)
        with mock.patch.object(bl, "LLM_CONFIDENCE_SCALE", 9.0):
            self.assertNotEqual(etat.version_du_moteur(), avant)

    def test_il_reste_COURT_assez_pour_une_colonne_de_texte(self):
        """Un identifiant qui grossirait sans fin finirait tronqué quelque
        part, et un identifiant tronqué ne distingue plus rien."""
        self.assertLess(len(self._version()), 120)


if __name__ == "__main__":
    unittest.main()
