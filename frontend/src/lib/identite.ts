/**
 * L'identité du PRODUIT — déclarée une fois, lue partout.
 *
 * ## Pourquoi ce fichier existe
 *
 * Le site s'appelait « Black-Litterman ». Dans la barre de navigation, dans
 * le titre de l'onglet, dans l'aperçu de lien. Or Black-Litterman est le
 * MOTEUR : un modèle de 1990 publié par Goldman Sachs, qu'on n'a pas écrit et
 * qui n'appartient à personne ici. Nommer le produit d'après lui produit deux
 * confusions, et la seconde est sérieuse :
 *
 *  1. le visiteur croit arriver sur une page d'explication du modèle, pas sur
 *     un outil dont il peut se servir ;
 *  2. **le produit s'attribue le modèle.** Un lecteur critique lit
 *     « Black-Litterman » en titre et comprend « ils présentent leur
 *     méthode » ; la vérité est l'inverse — la méthode est standard, ce qui
 *     est original est ce qu'on lui donne à manger et la mesure de ce que ça
 *     vaut.
 *
 * D'où la séparation, écrite à l'écran partout où le nom apparaît :
 *
 *     ORBIT                        ← le produit
 *     Portfolio engine · Black-Litterman   ← le modèle, cité, jamais absorbé
 *
 * ## Pourquoi ORBIT
 *
 * Le nom devait passer trois filtres, dans cet ordre.
 *
 * **1. Ne pas être un terme déjà technique DANS ce projet.** C'est le filtre
 * qui a éliminé le plus de candidats, et il n'est pas cosmétique : un nom
 * ambigu rend chaque phrase de l'interface bancale.
 *
 *   - `AXIS` — le backtest nomme ses axes avec leur unité sur chaque
 *     graphique. « AXIS » en tête d'une page couverte d'axes ne se lit pas ;
 *   - `VECTOR` — les vues et les poids SONT des vecteurs ;
 *   - `SIGNAL` — `signal_majoritaire` est une clé de données du projet, et le
 *     résultat central du dossier est qu'aucun signal n'est distinguable du
 *     bruit : le nom démentirait la conclusion ;
 *   - `ALLOC` — « allocation » est le mot le plus employé du site ;
 *   - `PRISM` — un prisme DÉCOMPOSE ; ce produit compose. Métaphore inversée.
 *
 * **2. Ne pas emprunter un nom porté par un acteur du même domaine.** `ARK`
 * est un gestionnaire d'actifs réel et exposé au crypto : l'homonymie serait
 * lue comme une prétention. `VANTA` désigne aujourd'hui une entreprise de
 * conformité logicielle bien connue.
 *
 * **3. Tenir avec la direction visuelle DÉJÀ posée**, sans rien lui ajouter.
 * Le site porte des scènes en 3D (`space-3d.tsx`), une hélice de 31 nœuds
 * pour le bootstrap, un fond ambiant, et une règle de composition qui exclut
 * la boîte. « ORBIT » y appartient sans qu'on ait rien à redessiner.
 *
 * Et il porte le propos : **une orbite est déterminée par des lois, pas par
 * une opinion.** L'IA pousse, les mathématiques décident de la trajectoire —
 * c'est exactement le principe n°4 du projet, en un mot.
 *
 * ## Ce que ce fichier n'est pas
 *
 * Ce n'est pas un dictionnaire de marque à saupoudrer. Le nom apparaît à
 * QUATRE endroits — l'onglet, la barre de navigation, l'accueil, le pied — et
 * la page légale le cite une fois. Un nom répété sur chaque écran est ce que
 * fait un site qui n'a rien d'autre à montrer.
 */
export const PRODUIT = {
  nom: "ORBIT",
  /** Ce que c'est, en trois mots — sous le nom, jamais à côté. */
  descripteur: "Quantitative portfolio construction",
  /** Ce que ça fait, en une phrase. La chaîne complète, dans l'ordre. */
  phrase:
    "AI agents produce numeric market views. Black-Litterman turns them into portfolio weights. A deterministic risk guard bounds the result.",
  /**
   * Le moteur, cité comme tel.
   *
   * Le point-milieu et non le deux-points : c'est la ponctuation que le site
   * emploie déjà dans toutes ses lignes en monospace.
   */
  moteur: "Portfolio engine · Black-Litterman",
} as const;

/**
 * Le titre de l'onglet et de l'aperçu de lien.
 *
 * Il porte le nom ET ce que c'est : « ORBIT » seul, dans un onglet parmi
 * quinze, ne dit rien à quelqu'un qui ne connaît pas encore le produit.
 */
export const TITRE_DU_SITE = `${PRODUIT.nom} · ${PRODUIT.descripteur}`;

/**
 * L'origine CANONIQUE du site.
 *
 * ## Pourquoi une constante, et pourquoi ici
 *
 * Trois surfaces ont besoin d'une URL ABSOLUE, et aucune ne peut la déduire
 * d'une requête : le plan du site, `robots.txt`, et surtout `metadataBase` —
 * dont dépend l'adresse de l'image d'aperçu. Sans elle, Next émet une adresse
 * RELATIVE pour `og:image`, que la plupart des robots d'aperçu (Slack,
 * WhatsApp, LinkedIn) refusent : la carte se dégrade en lien nu, exactement
 * ce que l'aperçu existe pour éviter, et **sans aucune erreur nulle part**.
 *
 * ⚠️ **Le défaut est l'adresse LOCALE, et c'est délibéré.** Un domaine de
 * production écrit en dur ici serait faux pour tout déploiement autre que
 * celui de son auteur — et faux SANS ERREUR : le site se construit, s'affiche,
 * et seuls le plan du site et les cartes d'aperçu pointent ailleurs. Un
 * déploiement pose donc `SITE_URL` ; il doit y déclarer la même origine que
 * `CORS_ORIGINE` côté API et que l'`allow-list` de GoTrue. Trois déclarations
 * de la même origine sont acceptables parce qu'elles vivent dans trois
 * systèmes différents ; une quatrième dans ce dépôt ne le serait pas.
 */
export const SITE_URL = (
  process.env.SITE_URL ?? "http://localhost:3000"
).replace(/\/+$/, "");
