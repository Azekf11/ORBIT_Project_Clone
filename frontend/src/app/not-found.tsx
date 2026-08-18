import type { Metadata } from "next";
import Link from "next/link";
import { AmbientBackground } from "@/components/ambient-background";
import { PAGES } from "@/lib/recherche";
import { PRODUIT } from "@/lib/identite";

/**
 * L'écran d'une adresse qui n'existe pas.
 *
 * ## Pourquoi ce fichier existe
 *
 * Sans lui, Next sert son écran d'usine : « 404: This page could not be
 * found. » sur une page nue, et **c'est ce titre-là qui devient celui de
 * l'onglet** — mesuré en production avant ce commit. Un visiteur qui suit un
 * lien périmé quitte donc ORBIT sans jamais l'avoir vu, sur un écran qui ne
 * porte ni le produit, ni une seule façon de continuer.
 *
 * Ce n'est pas un cas rare : une adresse mal recopiée, un lien vieux d'une
 * refonte, une capture d'écran qu'on retape. Le récit a d'ailleurs déjà
 * déménagé une fois (l'accueil est devenu `/research`), donc des liens
 * profonds de l'ancienne organisation circulent forcément.
 *
 * ## Trois règles, toutes déjà écrites ailleurs dans le dépôt
 *
 *  - **on ne blâme pas le visiteur.** L'adresse n'existe pas ; c'est un fait,
 *    pas une faute. Le produit ne sait pas si elle a été mal tapée ou si elle
 *    a existé un jour ;
 *  - **un écran vide dit ce qu'on PEUT faire** — la règle que
 *    `test_aucune_commande_exposee.py` applique déjà à tous les états
 *    d'absence du produit. Un « page introuvable » suivi de rien laisse le
 *    visiteur avec le bouton « retour » pour seule issue ;
 *  - **les liens viennent de `PAGES`**, la déclaration unique des routes. Un
 *    href recopié ici deviendrait mort le jour d'un renommage, c'est-à-dire
 *    un lien mort SUR l'écran des liens morts.
 *
 * ⚠️ La navigation et le pied de page sont montés par le layout racine : cet
 * écran hérite donc déjà de toutes les issues du produit. Les quatre liens
 * ci-dessous ne les remplacent pas — ils nomment les DÉBUTS, parce qu'une
 * barre de navigation demande de savoir ce qu'on cherche, et qu'ici,
 * justement, on ne le sait plus.
 */

/** Les quatre commencements, pris dans la déclaration unique des routes. */
const DEBUTS = ["/dashboard", "/portfolio", "/backtest", "/research"] as const;

const ENTREES = DEBUTS.map((href) => {
  const page = PAGES.find((p) => p.href === href);
  // Une entrée introuvable signifierait qu'une route a été renommée sans que
  // cet écran le sache. On échoue au BUILD plutôt que de rendre un lien mort.
  if (!page) throw new Error(`404 : route inconnue de PAGES — ${href}`);
  return page;
});

export const metadata: Metadata = {
  title: `Page not found · ${PRODUIT.nom}`,
  // Une page d'erreur n'a rien à faire dans un index de moteur de recherche :
  // elle n'a pas de contenu propre et son adresse n'est pas stable.
  robots: { index: false, follow: true },
};

export default function PageIntrouvable() {
  return (
    <>
      <AmbientBackground />
      <main className="relative mx-auto w-full max-w-[860px] px-5 pb-24 pt-28 sm:px-6">
        <p className="surtitre text-neutral-600">404 · address not found</p>
        <h1 className="display-m mt-4 text-neutral-50">
          There is nothing at this address.
        </h1>
        <p className="mesure mt-5 text-[14.5px] leading-relaxed text-neutral-400">
          The page may have moved, or the address may have been mistyped.
          Nothing is broken on our side — the rest of {PRODUIT.nom} is running
          normally.
        </p>

        <h2 className="surtitre mt-14 text-neutral-600">Start here</h2>
        <ul className="mt-4">
          {ENTREES.map((p) => (
            <li key={p.href} className="filet">
              {/* `Link` et non `<a>` : la navigation reste côté client, donc
                  on ne repaie pas un chargement complet pour sortir d'une
                  faute de frappe. */}
              <Link
                href={p.href}
                className="group flex min-h-[56px] flex-wrap items-baseline gap-x-4 gap-y-1 py-4 transition-colors"
              >
                <span className="text-[15px] text-neutral-200 transition-colors group-hover:text-quant-cyan">
                  {p.titre}
                </span>
                <span className="text-[13px] leading-relaxed text-neutral-500">
                  {p.detail}
                </span>
              </Link>
            </li>
          ))}
        </ul>

        {/* ⚠️ Ne PAS promettre ici le raccourci clavier de la palette : la
            barre n'affiche « ⌘K » qu'à partir de `sm`, et un téléphone n'a de
            toute façon pas cette touche. On nomme la barre, qui porte la
            recherche à toutes les largeurs. */}
        <p className="mesure mt-10 text-[13px] leading-relaxed text-neutral-600">
          Every page is also reachable from the navigation above, which carries
          the search.
        </p>
      </main>
    </>
  );
}
