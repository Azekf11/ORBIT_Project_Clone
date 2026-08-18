import type { Metadata } from "next";
import localFont from "next/font/local";
import { NavProduit } from "@/components/produit/nav";
import { DockAssistant } from "@/components/assistant/dock-assistant";
import { FournisseurPortefeuilleAffiche } from "@/components/assistant/contexte-portefeuille";
import { FournisseurSession } from "@/components/compte/session";
import { PiedProduit } from "@/components/produit/pied";
import { PRODUIT, SITE_URL, TITRE_DU_SITE } from "@/lib/identite";
import "./globals.css";

/**
 * Deux familles, deux rôles stricts.
 *
 * **Pourquoi ces deux-là, et pas les précédentes.** Le site tournait sur
 * Geist + JetBrains Mono. Les deux sont d'excellentes polices — et toutes
 * deux sont la signature typographique des outils de développement récents.
 * Employées ensemble sur un fond noir avec un accent cyan, elles produisent
 * une page qu'on a déjà vue mille fois : celle que compose n'importe quel
 * assistant à qui on demande « un dashboard moderne ».
 *
 *  - **Schibsted Grotesk** pour tout le texte : grotesque éditoriale
 *    dessinée pour la presse. Ses proportions serrées tiennent en très
 *    grand — c'est ce que fait Apple avec SF Pro Display, et c'est ce qui
 *    permet de composer un titre de 130 px sans qu'il paraisse gonflé.
 *  - **IBM Plex Mono** pour les chiffres et les identifiants. Ses chiffres
 *    ont tous la même chasse, donc une colonne reste alignée quand les
 *    valeurs se rafraîchissent — ce n'est pas un effet de style. Plex vient
 *    d'un contexte d'ingénierie et de finance, pas d'un éditeur de code.
 *
 * Les graisses chargées sont limitées à ce qui sert réellement : chaque
 * graisse en plus est un fichier de plus à télécharger.
 *
 * ## ⚠️ Pourquoi les fichiers sont VERSIONNÉS, et non plus téléchargés
 *
 * Ces deux familles venaient de `next/font/google`, qui les récupère chez
 * Google **pendant le build**. Le job « Web — typecheck et build » a donc
 * échoué deux fois sur un dépôt parfaitement sain, avec un message qui
 * n'accuse jamais le réseau :
 *
 *     Module not found: Can't resolve
 *     '@vercel/turbopack-next/internal/font/google/font'
 *
 * La première occurrence a coûté un diagnostic complet sur une PR qui ne
 * touchait que du Python. Un build qui dépend d'un tiers échoue à des
 * moments qu'aucun commit n'explique, et on finit par relancer la CI sans
 * la lire — c'est-à-dire par cesser de s'en servir.
 *
 * **Ce que la bascule ne change PAS, et c'est mesuré** : les quatre fichiers
 * de `../fonts/` sont **identiques à l'octet** à ceux que le build allait
 * chercher (empreintes relevées dans `.next/static/media` AVANT la bascule,
 * épinglées par `tests/test_polices_locales.py`). Le navigateur reçoit donc
 * exactement les mêmes octets qu'avant ; seule leur PROVENANCE change.
 *
 * ⚠️ Google sert **le même fichier variable** pour 400, 500, 600 et 700 —
 * vérifié sur son API : les quatre `@font-face` de `wght@400;500;600;700`
 * pointent vers une seule URL. D'où `weight: "400 700"` ici : une déclaration
 * de PLAGE sur ce même fichier, ce qui est la forme que Google publie pour
 * `wght@400..700`. Quatre déclarations discrètes rendraient la même chose.
 *
 * ⚠️ **La SEULE différence mesurée, et elle ne touche pas la police** : Next
 * fabrique un repli `local(Arial)` métriquement ajusté, pour que la page ne
 * saute pas quand la vraie police arrive. Ses coefficients sont lus dans la
 * base de métriques de Google côté `google`, et **dans le fichier lui-même**
 * côté `local` — ils diffèrent donc un peu. Relevé en rejouant les deux
 * builds :
 *
 *   | repli                 | google   | local    |
 *   |-----------------------|----------|----------|
 *   | display `size-adjust` | 104,49 % | 105,53 % |
 *   | mono `size-adjust`    | 134,59 % | 131,49 % |
 *
 * Cela ne concerne QUE le texte affiché en Arial pendant les quelques
 * millisecondes qui précèdent l'arrivée de la police — laquelle est
 * préchargée et servie depuis notre propre domaine. Aucun glyphe du site
 * final n'est rendu par ces faces-là.
 *
 * ⚠️ **Ce qu'on perd, dit franchement** : Next téléchargeait aussi les
 * sous-ensembles `latin-ext`, `cyrillic`, `cyrillic-ext` et `vietnamese`
 * (13 fichiers) — jamais préchargés, donc jamais récupérés par un
 * navigateur tant qu'aucun glyphe ne les réclame. On ne garde que `latin`,
 * ce que `subsets: ["latin"]` déclarait déjà. Conséquence réelle : un nom de
 * portefeuille saisi en cyrillique ou en vietnamien s'affichera dans la
 * police système au lieu de la police du produit. Il s'affichera — ce n'est
 * pas une panne, c'est un repli. Le français, lui, est entièrement couvert
 * par `latin` (jusqu'à `œ`, U+0153).
 */
const display = localFont({
  src: "../fonts/schibsted-grotesk-latin-var.woff2",
  variable: "--font-display",
  weight: "400 700",
  style: "normal",
  display: "swap",
});

const mono = localFont({
  src: [
    { path: "../fonts/ibm-plex-mono-latin-400.woff2", weight: "400", style: "normal" },
    { path: "../fonts/ibm-plex-mono-latin-500.woff2", weight: "500", style: "normal" },
    { path: "../fonts/ibm-plex-mono-latin-600.woff2", weight: "600", style: "normal" },
  ],
  variable: "--font-mono",
  display: "swap",
});

/**
 * La description est la phrase que les moteurs de recherche et les aperçus
 * de lien montrent — le premier contact avec le projet, avant tout écran.
 *
 * L'ancienne disait « allocation par agents IA » : la formulation exacte que
 * le principe n°4 interdit partout ailleurs dans le dépôt. L'IA produit des
 * vues ; Black-Litterman — des mathématiques, aucune IA — les transforme en
 * poids. Si cette phrase-là fait allouer l'IA, tout le site dément son
 * propre aperçu de lien.
 */
const DESCRIPTION =
  "LLM agents produce numeric market views whose consistency is measured by dispersion; Black-Litterman turns those views into portfolio weights. 31 backtest periods, nine strategies, negative results shown.";

export const metadata: Metadata = {
  /**
   * ⚠️ **Sans `metadataBase`, l'aperçu de lien ne fonctionne pas** — et rien
   * ne le signale. Next émet alors une adresse RELATIVE pour `og:image`, que
   * les robots d'aperçu (Slack, WhatsApp, LinkedIn, iMessage) ne savent pas
   * résoudre : la carte se dégrade en lien nu, sans erreur, sans avertissement
   * au build. C'est le mode de panne des liens morts du README — invisible à
   * celui qui publie, subi par celui qui reçoit.
   */
  metadataBase: new URL(SITE_URL),

  // Le nom du PRODUIT, pas celui du moteur. L'ancien titre était
  // « Black-Litterman » : le visiteur croyait arriver sur l'explication d'un
  // modèle, et le produit s'attribuait au passage une méthode publiée en
  // 1990 qui n'est pas la sienne. Voir `lib/identite.ts`.
  title: TITRE_DU_SITE,
  description: DESCRIPTION,

  /**
   * L'aperçu de lien — le PREMIER contact, avant même la page.
   *
   * `lib/identite.ts` cite l'aperçu de lien parmi les trois endroits qui
   * portaient le mauvais nom, et le renommage les a tous corrigés. Mais
   * l'aperçu lui-même n'a jamais existé : mesuré en production, la page ne
   * portait ni `og:image`, ni `og:title`, ni carte Twitter. Un lien envoyé à
   * un tiers arrivait donc en URL nue.
   *
   * L'image est `opengraph-image.png`, posée à côté de ce fichier : Next la
   * détecte par convention et émet `og:image` avec ses dimensions et son
   * type. Elle est rendue par `scripts/og.mjs` — lire son en-tête, notamment
   * pourquoi elle ne porte AUCUN chiffre.
   */
  openGraph: {
    type: "website",
    siteName: PRODUIT.nom,
    title: TITRE_DU_SITE,
    description: DESCRIPTION,
    url: SITE_URL,
    locale: "en_GB",
    /*
     * ⚠️ **Aucun `images:` ici, et c'est une LIMITE mesurée, pas un oubli.**
     *
     * L'image vient de la convention de fichier : `opengraph-image.png` posé
     * à côté de ce layout. Next l'émet avec ses dimensions réelles et une
     * empreinte de contenu dans l'URL — donc un aperçu se rafraîchit tout
     * seul chez les robots le jour où la carte change. C'est ce qu'on garde.
     *
     * Ce qu'on n'a PAS, faute de pouvoir l'avoir : `og:image:alt`. Next
     * documente un fichier `opengraph-image.alt.txt` posé à côté de l'image ;
     * il a été écrit à cet endroit exact et **aucune balise n'a été émise**,
     * sur deux builds. La cause est dans le paquet installé — la résolution
     * du `.alt.txt` vit dans le chargeur *webpack*
     * (`next-metadata-image-loader`), or cette version construit avec
     * **Turbopack**. La convention est ignorée en silence : ni erreur, ni
     * avertissement.
     *
     * Déclarer `images:` à la main ne le récupère pas : mesuré aussi, la
     * convention de fichier gagne et le tableau déclaré est intégralement
     * ignoré (l'URL émise portait toujours l'empreinte de Next, jamais celle
     * qu'on donnait). Le seul moyen d'obtenir l'alt serait de sortir l'image
     * de `app/` — au prix de l'empreinte de contenu, donc d'aperçus figés
     * chez les robots après une mise à jour de la carte.
     *
     * Arbitrage retenu : garder le rafraîchissement automatique, et écrire
     * ici pourquoi la balise manque plutôt que de laisser du code inerte qui
     * ferait croire qu'elle est posée.
     */
  },
  // `summary_large_image` et non `summary` : la carte est un 1200×630, et la
  // vignette carrée de `summary` la rognerait en son centre — là où il n'y a
  // précisément rien, la composition étant alignée à gauche.
  twitter: {
    card: "summary_large_image",
    title: TITRE_DU_SITE,
    description: DESCRIPTION,
  },
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  // `lang` suit la langue RÉELLE de la page : un lecteur d'écran s'en sert
  // pour choisir sa prononciation, et « fr » sur un texte anglais le rend
  // inintelligible. Ce n'est pas une métadonnée décorative.
  return (
    <html
      lang="en"
      className={`${display.variable} ${mono.variable} h-full antialiased`}
    >
      {/* La navigation et le pied sont montés ICI pour exister sur toutes
          les routes ; chacun décide seul de s'effacer sur `/research`, où le
          récit garde son immersion plein écran. */}
      <body className="min-h-full bg-black font-sans">
        {/* Le fournisseur de session enveloppe la nav et les pages — la nav
            en a besoin pour savoir s'il faut dire « Account » ou « Sign in ».
            Il n'enveloppe PAS `<html>` : la doc de cette version demande de
            monter les providers aussi bas que possible pour que Next puisse
            continuer d'optimiser les parties serveur. Le pied de page, lui,
            ne connaît aucune session et reste dehors. */}
        <FournisseurSession>
          {/* Le fournisseur de portefeuille AFFICHÉ enveloppe les pages et le
              dock : c'est le seul canal par lequel l'assistant apprend ce que
              l'écran montre. Sans lui, il devrait relire la dernière version
              SAUVEGARDÉE — et répondrait donc à propos d'un autre
              portefeuille que celui qu'on regarde, sans le dire. */}
          <FournisseurPortefeuilleAffiche>
            <NavProduit />
            {children}
            <DockAssistant />
          </FournisseurPortefeuilleAffiche>
        </FournisseurSession>
        <PiedProduit />
      </body>
    </html>
  );
}
