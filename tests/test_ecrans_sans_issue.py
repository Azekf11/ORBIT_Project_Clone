"""Quatre écrans qui laissaient l'utilisateur sans issue — ou pire, sans un mot.

## D'où vient ce fichier

Un audit à six lecteurs, chacun sur un angle que la suite ne couvrait pas, puis
un sceptique par angle chargé de démolir les constats. Les quatre corrigés ici
partagent une propriété : **le code compile, l'écran s'affiche, et rien ne
signale jamais la faute.** C'est la famille de défauts que 1 456 tests ne
peuvent pas voir, parce qu'ils vérifient que le code fait ce qu'il dit — pas
qu'il dise ce qu'il fait.

| écran | ce qui se passait |
|---|---|
| `/account` | une lecture ratée faisait ÉCRASER quatre colonnes par les défauts |
| l'atelier | une lecture ratée abandonnait les préférences **en silence** |
| la palette | Échap mort dès qu'on tabule, focus jamais rendu |
| la barre | le nom accessible du menu changeait avec son état |

⚠️ Le deuxième est le TROISIÈME chemin par lequel l'atelier abandonnait les
préférences, après la dépendance manquante de `demander` et le message de refus
409 illisible. C'est le reproche que l'auteur a formulé deux fois ; celui-ci
était muet.

Aucun réseau, aucun navigateur : on lit les sources.
"""

import os
import re
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(RACINE, "frontend", "src")


def _lire(*parties: str) -> str:
    with open(os.path.join(WEB, *parties), encoding="utf-8") as f:
        return f.read()


def _sans_commentaires(source: str) -> str:
    """Hors commentaires — la règle stable du dépôt.

    Ces fichiers EXPLIQUENT longuement les défauts qu'ils ferment, donc ils en
    citent le vocabulaire. Un contrôle naïf compterait l'explication comme la
    faute : le piège de la citation, payé huit fois ici.
    """
    source = re.sub(r"\{/\*.*?\*/\}", " ", source, flags=re.DOTALL)
    source = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", " ", source, flags=re.MULTILINE)


class TestLeCompteNEcritJamaisCeQuIlNaPasLu(unittest.TestCase):
    """⚠️ Le défaut le plus grave de l'audit : une PERTE DE DONNÉES.

    L'état du profil partait des valeurs par défaut. Une lecture ratée — un
    hoquet réseau d'une seconde — laissait donc à l'écran un formulaire
    entièrement modifiable, rempli de valeurs que l'utilisateur n'a jamais
    choisies, sous une bannière d'erreur deux sections plus haut. Le premier
    clic sur « save » faisait un `upsert` des QUATRE colonnes : nom, profil de
    risque, horizon et contraintes remplacés, sans retour en arrière.

    Le chemin était d'autant plus atteignable que les deux lectures
    partageaient un `Promise.all` : une panne sur la LISTE DES PORTEFEUILLES
    suffisait à laisser le profil aux défauts.
    """

    @classmethod
    def setUpClass(cls):
        cls.vue = _lire("components", "compte", "vue-compte.tsx")
        cls.code = _sans_commentaires(cls.vue)

    def test_letat_du_profil_part_de_null_et_non_des_DEFAUTS(self):
        """`Profil | null` rend la faute impossible à ÉCRIRE plutôt que
        déconseillée : il n'y a rien à enregistrer tant qu'on n'a rien lu."""
        self.assertIn("useState<Profil | null>(null)", self.code)
        self.assertNotIn("useState<Profil>(PROFIL_VIDE)", self.code)

    def test_les_defauts_ne_sont_meme_plus_IMPORTES_ici(self):
        """Le témoin du contrôle précédent : sans le symbole, on ne peut pas
        le tenir par accident."""
        self.assertNotIn("PROFIL_VIDE", self.code)

    def test_lenregistrement_est_GARDE_par_la_lecture(self):
        bloc = self.code.split("const enregistrer")[1].split("}, [")[0]
        self.assertIn("!profil", bloc)

    def test_les_deux_lectures_sont_INDEPENDANTES(self):
        """⚠️ `allSettled` et non `all` : lier les deux faisait qu'une panne
        sur les portefeuilles laissait le profil non chargé."""
        self.assertIn("Promise.allSettled", self.code)
        self.assertNotIn("Promise.all(", self.code)

    def test_une_panne_DEFINITIVE_ne_laisse_pas_un_chargeur_eternel(self):
        """« pas encore lu » et « pas pu lire » sont deux choses : les
        confondre affiche « ça arrive » là où rien n'arrivera — le symétrique
        du défaut qu'on ferme."""
        self.assertIn("echecProfil", self.code)

    def test_lecran_dit_que_RIEN_na_change(self):
        """Sur un écran qui vient de refuser d'afficher des préférences,
        « on n'a pas pu lire » se comprend spontanément comme « perdues »."""
        self.assertIn("nothing has been changed", self.vue.lower())


class TestAucunEcranNAFFIRME_ce_quil_na_pas_pu_lire(unittest.TestCase):
    """La famille entière, et elle revient à chaque écran qui va chercher.

    Trois formes, toutes trouvées par l'audit, toutes du même moule : une
    lecture qui échoue retombe sur une valeur NEUTRE — `[]`, `0`, les défauts
    — que l'écran présente ensuite comme un FAIT.

    ⚠️ Et le correctif a son propre piège, payé ici : remplacer le repli par
    `null` sans distinguer « pas encore » de « pas pu » produit un chargeur
    éternel. Les deux moitiés se tiennent, et j'ai dû corriger la seconde
    après avoir livré la première.
    """

    @classmethod
    def setUpClass(cls):
        cls.vue = _lire("components", "compte", "vue-compte.tsx")
        cls.securite = _lire("components", "compte", "securite.tsx")
        cls.code_vue = _sans_commentaires(cls.vue)
        cls.code_securite = _sans_commentaires(cls.securite)

    def test_lhistorique_ne_dit_pas_VIDE_sur_une_panne(self):
        """⚠️ Le `catch` posait `setPortefeuilles([])`, donc l'écran affichait
        « rien d'enregistré » suivi d'une invitation à créer un portefeuille —
        devant quelqu'un dont les portefeuilles existent parfaitement."""
        self.assertNotIn("setPortefeuilles([])", self.code_vue)
        self.assertIn("echecPortefeuilles", self.code_vue)

    def test_et_il_ne_laisse_pas_un_chargeur_ETERNEL(self):
        self.assertIn("could not read your saved portfolios", self.vue)
        self.assertIn("still there", self.vue)

    def test_la_securite_ne_PROPOSE_pas_ce_quelle_ignore(self):
        """⚠️ `setFacteurs([])` se lit « aucun second facteur » : l'écran
        offrait d'en activer un à quelqu'un qui en a peut-être déjà un, et lui
        cachait au passage que son compte EST protégé."""
        self.assertNotIn("setFacteurs([])", self.code_securite)
        self.assertIn("echecLecture", self.code_securite)

    def test_une_lecture_REUSSIE_referme_letat_dechec(self):
        """Sans quoi un rechargement réussi laisserait l'écran muet — le
        défaut symétrique, et il se serait vu bien plus tard."""
        self.assertIn("setEchecLecture(false)", self.code_securite)


class TestSavedAsNeSURVIT_pas_au_recalcul(unittest.TestCase):
    """⚠️ L'écran affirmait qu'une allocation qu'il venait de REMPLACER était
    enregistrée.

    On sauvegardait, on changeait de capital ou de profil, l'atelier calculait
    une allocation différente — et la ligne « Saved as X » restait, juste en
    dessous. Le lien « See my portfolios » menait alors à un portefeuille qui
    ne ressemblait pas à celui qu'on regardait. C'est la faute que le dépôt
    refuse partout — un écran qui affirme au lieu d'attendre — sur la seule
    action qui écrive quelque chose de durable.
    """

    @classmethod
    def setUpClass(cls):
        cls.code = _sans_commentaires(
            _lire("components", "compte", "sauvegarder.tsx"))

    def test_letat_repart_quand_la_SOURCE_change(self):
        """⚠️ **Ce test a SURVÉCU à sa mutation dans sa première version** —
        cinquième occurrence du piège présence-contre-usage dans ce dépôt.

        Il vérifiait que `identitePrecedente` et `setEtat("repos")` figurent
        dans le fichier. Remplacer la garde par un `return` inconditionnel les
        y laisse tous les deux : l'effet ne fait plus rien, et le contrôle
        reste vert. On interroge donc la COMPARAISON, c'est-à-dire la ligne
        qui décide.
        """
        self.assertRegex(
            self.code,
            r"identitePrecedente\.current\s*===\s*identite",
            "L'effet ne compare plus l'identité précédente à la courante.")
        # Et l'effet doit REELLEMENT réarmer, sous la garde.
        bloc = self.code.split("identitePrecedente.current === identite")[1][:300]
        self.assertIn('setEtat("repos")', bloc)

    def test_lidentite_porte_ce_qui_DISTINGUE_deux_allocations(self):
        """Une date de calcul seule ne suffit pas : deux profils demandés dans
        la même seconde la partageraient. Les poids tranchent."""
        for piece in ("creee_le", "engine_version", "poids"):
            with self.subTest(piece=piece):
                self.assertIn(piece, self.code.split("const identite")[1][:300])

    def test_le_NOM_saisi_est_conserve(self):
        """Le perdre obligerait à le retaper pour enregistrer la variante
        qu'on vient de produire — c'est-à-dire à punir le geste attendu."""
        bloc = self.code.split("identitePrecedente.current = identite")[1][:200]
        self.assertNotIn("setNom(", bloc)


class TestLatelierDECLARE_une_lecture_ratee(unittest.TestCase):
    """⚠️ Le TROISIÈME chemin muet des préférences.

    En cas d'échec de lecture, l'état retombait à `null` — indistinguable
    d'« aucune préférence ». La demande partait donc sans les exclusions de
    l'utilisateur, et l'écran présentait le résultat comme s'il les
    respectait. Le commentaire du `catch` affirmait même que l'écran le disait
    plus bas : aucune ligne ne le disait.
    """

    @classmethod
    def setUpClass(cls):
        cls.atelier = _lire("components", "recommandation",
                            "atelier-recommandation.tsx")
        cls.code = _sans_commentaires(cls.atelier)

    def test_letat_de_la_LECTURE_est_distinct_des_preferences(self):
        """`null` ne peut pas porter trois significations — « sans objet »,
        « pas encore », « pas pu »."""
        self.assertIn("lecturePrefs", self.code)
        for etat in ("sans_objet", "en_cours", "ok", "echec"):
            with self.subTest(etat=etat):
                self.assertIn(f'"{etat}"', self.code)

    def test_lechec_est_POSE_dans_le_catch(self):
        bloc = self.code.split(".catch(")[1][:400]
        self.assertIn("echec", bloc)

    def test_lecran_le_DIT_reellement(self):
        """Le contrôle qui compte : une variable d'état que rien ne rend ne
        change rien pour l'utilisateur."""
        self.assertIn("could not read your saved preferences", self.atelier)
        self.assertIn('role="status"', self.code)

    def test_il_dit_aussi_que_les_preferences_sont_INTACTES(self):
        self.assertIn("preferences are unchanged", self.atelier)

    def test_le_bouton_ne_part_pas_AVANT_la_lecture(self):
        """La fenêtre est courte (90–350 ms mesurés) et n'existe que pour un
        utilisateur connecté — mais cliquer dedans envoyait une demande sans
        ses exclusions, et le résultat ne le disait pas."""
        m = re.search(r"disabled=\{([^}]*)\}", self.code)
        self.assertIsNotNone(m)
        self.assertIn("lecturePrefs", m.group(1))


class TestLatelierAnnonceLISSUE_et_pas_seulement_le_debut(unittest.TestCase):
    """La région vivante ne portait que l'amorce, puis retombait à la chaîne
    vide — ce qui n'annonce rien, `aria-live` n'incluant pas les suppressions
    par défaut. Un lecteur d'écran entendait le produit se mettre au travail,
    et jamais ce qu'il avait produit."""

    @classmethod
    def setUpClass(cls):
        cls.code = _sans_commentaires(
            _lire("components", "recommandation", "atelier-recommandation.tsx"))

    def test_la_region_vivante_porte_les_TROIS_issues(self):
        bloc = self.code.split('aria-live="polite"')[1].split("</span>")[0]
        for issue in ("presente", "en_erreur", "absente"):
            with self.subTest(issue=issue):
                self.assertIn(issue, bloc)

    def test_le_message_du_REFUS_est_annonce(self):
        """⚠️ Le cas le plus coûteux : le 409 nomme la préférence à retirer.
        C'est le message que le dépôt a précisément réécrit pour être lisible,
        et il s'affichait sans être annoncé."""
        bloc = self.code.split('aria-live="polite"')[1].split("</span>")[0]
        self.assertIn("resultat.message", bloc)


class TestLaPaletteALaisseUneISSUE(unittest.TestCase):
    """⚠️ Mesuré au navigateur avec témoin : le MÊME événement `Escape` ferme
    depuis le champ et ne fait rien depuis une option — et Tab dépose
    précisément sur les options, qui sont de vrais boutons."""

    @classmethod
    def setUpClass(cls):
        cls.palette = _lire("components", "produit", "palette.tsx")
        cls.code = _sans_commentaires(cls.palette)

    def test_echap_est_attache_a_WINDOW_et_pas_au_champ(self):
        """Le point d'ATTACHE, jamais la présence du mot — le piège
        présence-contre-usage, payé trois fois dans ce dépôt. Les trois autres
        panneaux du produit attachaient déjà Échap à `window`."""
        bloc = self.code.split("window.addEventListener")[0]
        self.assertIn('e.key === "Escape"', bloc,
                      "Échap n'est pas traité par l'écouteur global.")

    def test_lecouteur_global_est_GARDE_par_louverture(self):
        """Sans la garde, Échap fermerait une palette déjà fermée — inoffensif
        — mais surtout l'effet ne se relierait pas à l'état, et le contrôle
        ci-dessus deviendrait vrai sans être utile."""
        bloc = self.code.split("window.addEventListener")[0]
        self.assertIn("ouverte", bloc)

    def test_le_focus_revient_au_declencheur(self):
        """Sans cela il retombe sur le corps du document : la tabulation
        suivante repart du logo.

        ⚠️ **Ce test a SURVÉCU à sa mutation dans sa première version**, et
        pour la raison la plus classique du dépôt : il cherchait `.focus()`
        n'importe où dans le fichier. Or la palette focalise déjà son propre
        champ à l'ouverture — l'appel existait donc quoi qu'il arrive, et
        supprimer la RESTITUTION ne changeait rien au verdict. Présence contre
        usage, une quatrième fois.

        On interroge donc l'appel qui porte la restitution : celui qui vise
        l'élément MÉMORISÉ, pas le champ.
        """
        self.assertIn("declencheur", self.code)
        self.assertIn("document.activeElement", self.code)
        self.assertRegex(
            self.code, r"precedent(?:\.\w+)?\s*&&[^\n]*precedent\.focus\(\)",
            "Le focus n'est pas rendu à l'élément mémorisé.")

    def test_le_dialogue_se_declare_MODAL(self):
        """Mesuré : 15 éléments focalisables restaient joignables derrière le
        voile."""
        self.assertIn('aria-modal="true"', self.code)

    def test_la_cible_tactile_de_la_recherche_tient_le_plancher(self):
        """⚠️ Sous `sm` le contenu se réduit au seul glyphe : la HAUTEUR était
        au plancher, la largeur valait 8 px."""
        bloc = self.code.split("Search ORBIT")[1][:400]
        self.assertIn("min-h-11", bloc)
        self.assertIn("min-w-11", bloc)


class TestLeMenuMobileGardeSonNOM(unittest.TestCase):
    """⚠️ Le défaut déjà corrigé sur le bouton de l'assistant, revenu ici."""

    @classmethod
    def setUpClass(cls):
        cls.code = _sans_commentaires(_lire("components", "produit", "nav.tsx"))

    def test_le_nom_accessible_ne_depend_PAS_de_letat(self):
        """Un contrôle dont le NOM change est introuvable pour qui le cherche
        par son nom, à la voix comme au script — et il paraît disparaître puis
        réapparaître. L'état vit dans `aria-expanded`, déjà posé."""
        bloc = self.code.split("aria-expanded={ouvert}")[1][:300]
        self.assertIn('aria-label="Menu"', bloc)
        self.assertNotIn("ouvert ?", bloc.split("onClick")[0])

    def test_echap_ferme_le_menu(self):
        """Il recouvre tout l'écran et bloque le défilement du document :
        c'est un panneau modal."""
        self.assertIn('e.key === "Escape"', self.code)

    def test_la_cible_tient_le_plancher_tactile(self):
        bloc = self.code.split("aria-expanded={ouvert}")[1][:600]
        self.assertIn("min-h-11", bloc)
        self.assertIn("min-w-11", bloc)
        self.assertNotIn("h-9 w-9", bloc)

    def test_le_bouton_DESIGNE_le_panneau_quil_ouvre(self):
        self.assertIn('aria-controls="menu-mobile"', self.code)
        self.assertIn('id="menu-mobile"', self.code)


if __name__ == "__main__":
    unittest.main()
