/**
 * Les six temps du récit — UNE seule déclaration.
 *
 * Ils étaient écrits dans l'accueil, à l'intérieur du composant qui les
 * affiche. Depuis que les images de synthèse ouvrent des chapitres, ces mêmes
 * titres apparaissent à DEUX endroits : dans le sommaire, et sur la carte qui
 * ouvre le chapitre correspondant. Deux copies d'une liste finissent toujours
 * par diverger — et ici la divergence serait particulièrement méchante :
 * le sommaire annoncerait « Le backtest rejoué » et le chapitre s'ouvrirait
 * sur un autre titre, sans qu'aucun test ni aucune compilation ne bronche.
 *
 * `test_contrat_web.py` épingle le fait que l'accueil et les cartes lisent
 * cette liste-ci, et pas leur propre copie.
 */

export type Chapitre = {
  /**
   * L'ACTE auquel ce chapitre appartient.
   *
   * Le récit répond à quatre questions successives — comment ça marche, est-ce
   * que ça a marché, peut-on y croire, que ferait-il aujourd'hui — et cette
   * progression existait dans l'ordre des scènes sans jamais être NOMMÉE. Un
   * lecteur qui arrivait au bootstrap ne savait pas qu'il avait changé de
   * question depuis longtemps. L'acte est répété sur les charnières du récit
   * (`TransitionDActe`), et c'est la même chaîne des deux côtés.
   */
  acte: string;
  titre: string;
  detail: string;
  /**
   * L'`id` de la section du récit où ce chapitre COMMENCE — jamais celui
   * d'une carte de chapitre : les cartes ne se montent que si les trois
   * images de synthèse sont présentes, donc leurs ancres n'existent pas sur
   * un clone frais, et un sommaire qui pointerait dessus serait cliquable
   * chez l'auteur et mort partout ailleurs. Un test vérifie que chaque ancre
   * résout vers un `id` réellement rendu.
   */
  ancre: string;
};

export const CHAPITRES: readonly Chapitre[] = [
  {
    acte: "Act I · The system",
    titre: "The chain, step by step",
    detail:
      "From raw data to final weights: where AI acts, and where it does not.",
    ancre: "pipeline",
  },
  {
    acte: "Act I · The system",
    titre: "Today's market, then the agents",
    detail:
      "Real prices and the equilibrium prior, the agent views, and whether their consistency can be trusted.",
    ancre: "aujourdhui",
  },
  {
    acte: "Act II · Evidence",
    titre: "The backtest replayed",
    detail:
      "31 periods, nine strategies, and a ranking whose leader changes ten times.",
    ancre: "verdict",
  },
  {
    acte: "Act III · Scrutiny",
    titre: "What puts the result to the test",
    detail:
      "Fees, bootstrap, statistical power, market regimes — including two refuted hypotheses.",
    ancre: "frais",
  },
  {
    acte: "Act IV · Today",
    titre: "The product layer",
    detail:
      "A capital amount and a risk profile go in, a dated euro allocation comes out.",
    ancre: "atelier",
  },
  {
    // Hors récit, et c'est dit. La chaîne en direct est une démonstration
    // technique optionnelle : la comprendre n'est pas nécessaire pour suivre
    // l'argument, et l'imposer au milieu du récit rendait le parcours
    // dépendant d'une exécution de trois minutes qui peut échouer.
    acte: "Optional",
    titre: "The agents at work",
    detail:
      "The chain run live, each character wired to its agent's real state.",
    ancre: "salle-des-agents",
  },
];

/**
 * Les chapitres qu'une image de synthèse vient ouvrir, et leur transition.
 *
 * **Trois, et pas six.** Une image devant chaque chapitre ferait du récit un
 * diaporama ; trois en font des respirations. Le choix des trois n'est pas
 * arbitraire non plus : ce sont les seuls endroits du récit où l'on change de
 * NATURE d'argument — on passe des données du jour au passé rejoué, puis du
 * résultat à sa mise à l'épreuve. Les autres transitions sont des
 * enchaînements à l'intérieur d'un même raisonnement, et les couper serait
 * pire que ne rien mettre.
 *
 * La transition de chaque carte dit ce que le chapitre fait :
 *  - **dislocation** : l'image se brise en morceaux qui fuient, et les données
 *    du jour arrivent derrière ;
 *  - **recomposition** : les morceaux convergent et l'image se reforme — les
 *    31 périodes rejouées ;
 *  - **révélation** : un disque s'ouvre depuis le centre sur ce qui va mettre
 *    le résultat à l'épreuve.
 */
export const CHAPITRES_ILLUSTRES = [
  { index: 0, transition: "dislocation" },
  { index: 2, transition: "recomposition" },
  { index: 3, transition: "revelation" },
] as const;

export type Transition = (typeof CHAPITRES_ILLUSTRES)[number]["transition"];

/**
 * Le sommaire DÉTAILLÉ du récit — un sujet par scène, groupés par ÉTAPE.
 *
 * Demandé le 2026-08-10 : le récit fait ~50 000 px, et un visiteur qui
 * cherche « les frais » ou « le bootstrap » n'avait que deux choix — tout
 * défiler, ou remonter au sommaire de l'accueil. Cette liste alimente le
 * panneau replié des raccourcis flottants (`components/ui/raccourcis.tsx`).
 *
 * ## Six étapes numérotées, et non plus les quatre actes — 2026-08-11
 *
 * Le retour : *« le visiteur doit pouvoir lire toute l'histoire OU la
 * parcourir en 30 secondes »*. Les actes ne servaient pas ça. Ils nomment une
 * progression DRAMATIQUE — comment ça marche, est-ce que ça a marché, peut-on
 * y croire — parfaite pour lire dans l'ordre, inutile pour retrouver un
 * sujet : quelqu'un qui cherche « le risque » ne sait pas dans quel acte
 * regarder. Les étapes, elles, nomment la CHAÎNE, c'est-à-dire ce que le
 * visiteur a déjà vu sur l'accueil et sur `/ai-lab`. Même vocabulaire aux
 * trois endroits.
 *
 * ⚠️ **Les actes n'ont pas disparu** : `CHAPITRES.acte` les porte toujours et
 * `TransitionDActe` les affiche comme charnières dans le récit. Ce sont deux
 * objets différents — une charnière se lit en passant, un sommaire se
 * consulte — et c'est le second qui devait changer.
 *
 * ⚠️ **04 · Risk vient APRÈS 03 · Black-Litterman**, contrairement à l'ordre
 * qu'on proposerait spontanément. C'est l'ordre RÉEL des scènes, et il a été
 * décidé le 2026-08-07 avec sa raison : le garde-fou BORNE la sortie de
 * l'optimiseur, donc le montrer avant reviendrait à expliquer une contrainte
 * sur un résultat que le lecteur n'a pas encore vu. Numéroter dans un ordre
 * que le défilement dément ferait mentir le sommaire.
 *
 * Les règles héritées du sommaire de l'accueil s'appliquent à l'identique :
 * chaque ancre vise un `id` réellement RENDU par le récit (jamais une carte
 * de chapitre — absentes d'un clone frais), et un test la résout. Certaines
 * scènes ne se montent que quand leurs données arrivent (calibration, frais,
 * régimes…) : le panneau filtre à l'OUVERTURE sur ce que le document porte
 * réellement, un lien vers une scène absente n'est donc jamais affiché.
 */
export const NAVIGATEUR_RECHERCHE: readonly {
  acte: string;
  sujets: readonly { libelle: string; ancre: string }[];
}[] = [
  {
    acte: "01 · Market data",
    sujets: [
      { libelle: "The chain, step by step", ancre: "pipeline" },
      { libelle: "Today's market", ancre: "aujourdhui" },
      { libelle: "The equilibrium prior", ancre: "marche" },
    ],
  },
  {
    acte: "02 · AI views",
    sujets: [
      { libelle: "The agents' views", ancre: "agents" },
      { libelle: "Consistency, tested", ancre: "calibration" },
    ],
  },
  {
    acte: "03 · Black-Litterman",
    sujets: [{ libelle: "Views become weights", ancre: "modele" }],
  },
  {
    acte: "04 · Risk",
    sujets: [{ libelle: "The risk guard", ancre: "risque" }],
  },
  {
    acte: "05 · Allocation",
    sujets: [{ libelle: "The resulting portfolio", ancre: "allocation" }],
  },
  {
    acte: "06 · Backtest",
    sujets: [
      { libelle: "The verdict", ancre: "verdict" },
      { libelle: "31 periods, replayed", ancre: "classement" },
      { libelle: "Fees flip the ranking", ancre: "frais" },
      { libelle: "A thin gross margin", ancre: "marge" },
      { libelle: "Bootstrap", ancre: "robustesse" },
      { libelle: "Statistical power", ancre: "puissance" },
      { libelle: "Market regimes", ancre: "regimes" },
    ],
  },
  {
    // Sans numéro, et c'est le sens : ces deux écrans ne sont pas une étape du
    // raisonnement, ce sont les deux endroits où l'on AGIT. La salle des
    // agents dépend en plus d'une exécution de trois minutes — `CHAPITRES` la
    // marque « Optional » pour la même raison.
    acte: "Try it",
    sujets: [
      { libelle: "Portfolio workshop", ancre: "atelier" },
      { libelle: "The agent room", ancre: "salle-des-agents" },
    ],
  },
];
