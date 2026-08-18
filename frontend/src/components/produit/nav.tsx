"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { LienCompte } from "@/components/compte/lien-compte";
import { useSession } from "@/components/compte/session";
import { comptesDisponibles } from "@/lib/supabase";
import { PaletteRecherche } from "@/components/produit/palette";
import { usePathname } from "next/navigation";
import { PRODUIT } from "@/lib/identite";
import { cn } from "@/lib/utils";

/**
 * La navigation du produit — persistante, sauf sur la recherche.
 *
 * **Pourquoi elle n'existait pas avant.** Le site était UN écran de
 * scrollytelling : le défilement était la structure, une barre d'onglets
 * l'aurait transformé en site ordinaire. Depuis la refonte produit, le récit
 * vit sur `/research` et le reste est une application multi-pages : une
 * navigation devient le contrat de base — savoir où l'on est, pouvoir aller
 * ailleurs.
 *
 * Deux règles héritées de la direction visuelle :
 *
 *  - **pas de boîte** : la barre est un filet d'un pixel sous du noir
 *    translucide, l'état actif est un soulignement — la même grammaire que
 *    `SegmentedControl`, pour qu'on ne devine pas deux sources ;
 *  - **`/research` garde son immersion.** Le récit est conçu plein écran,
 *    avec sa propre barre de progression en haut ; une barre d'onglets
 *    par-dessus serait du bruit. Il ne reste qu'une sortie discrète vers le
 *    produit.
 *
 * L'état actif vient du `pathname` — sur un site multi-routes, c'est LA
 * source de vérité, pas une position de défilement.
 */

/**
 * La carte du produit, pour le menu MOBILE — quatre groupes nommés.
 *
 * La barre desktop garde ses cinq liens à plat : l'espace y suffit, et un
 * déroulant serait un clic de plus pour rien. Sur mobile en revanche le menu
 * est le seul endroit où la STRUCTURE du produit s'expose entière — le
 * grouper répond à « qu'est-ce qu'il y a ici ? » en une lecture. Toutes les
 * routes réelles y figurent, démo en direct et page légale comprises.
 */
const GROUPES: readonly {
  titre: string;
  liens: readonly { href: string; libelle: string }[];
}[] = [
  {
    titre: "Product",
    liens: [
      { href: "/dashboard", libelle: "Overview" },
      { href: "/markets", libelle: "Markets" },
      { href: "/portfolio", libelle: "Portfolio" },
      { href: "/backtest", libelle: "Backtest" },
    ],
  },
  {
    titre: "Intelligence",
    liens: [
      { href: "/ai-lab", libelle: "AI Lab" },
      { href: "/ai", libelle: "Live demo" },
    ],
  },
  { titre: "Research", liens: [{ href: "/research", libelle: "Research" }] },
  { titre: "Information", liens: [{ href: "/legal", libelle: "Legal & privacy" }] },
];

const LIENS = [
  { href: "/dashboard", libelle: "Overview" },
  { href: "/markets", libelle: "Markets" },
  { href: "/backtest", libelle: "Backtest" },
  // L'entrée « IA » de la barre mène à l'EXPLICATION, pas à la démonstration.
  // `/ai` ne se remplit qu'après une exécution de trois minutes qui coûte une
  // part du quota du jour : en faire la porte d'entrée, c'est accueillir la
  // moitié des visiteurs par un écran vide. `/ai-lab` se rend toujours, et
  // porte le lien vers le direct.
  { href: "/ai-lab", libelle: "AI Lab" },
  { href: "/research", libelle: "Research" },
] as const;

export function NavProduit() {
  const pathname = usePathname();
  const [ouvert, setOuvert] = useState(false);
  const { session } = useSession();

  /**
   * ⚠️ **Le compte était INATTEIGNABLE au doigt.** `LienCompte` porte
   * `hidden … sm:block` : il disparaît sous 640 px. Et `/account` ne figurait
   * pas dans les groupes du menu mobile — qui est alors le seul chemin
   * possible. Un téléphone n'avait donc aucun accès à l'espace personnel,
   * pendant que le commentaire de ce menu affirmait lister toutes les routes.
   *
   * Le groupe suit les deux mêmes gardes que `LienCompte`, et pour les mêmes
   * raisons : rien si les comptes ne sont pas configurés — une porte qui ne
   * mène nulle part est pire que pas de porte — et rien pendant que la
   * session se restaure, sinon le libellé bascule sous les yeux.
   */
  const groupes = useMemo(() => {
    if (!comptesDisponibles || session.etat === "chargement") return GROUPES;
    return [
      ...GROUPES,
      {
        titre: "Account",
        liens: [
          {
            href: "/account",
            libelle: session.etat === "connecte" ? "Account" : "Sign in",
          },
        ],
      },
    ];
  }, [session.etat]);

  // Le menu mobile est une superposition opaque : la page ne doit pas
  // défiler derrière pendant qu'il est ouvert, sinon on ferme le menu sur un
  // écran qui n'est plus celui qu'on avait quitté.
  useEffect(() => {
    if (!ouvert) return;
    const precedent = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = precedent;
    };
  }, [ouvert]);

  // Changer de page ferme le menu — sans ça, revenir sur l'onglet le
  // retrouverait ouvert par-dessus la nouvelle page.
  useEffect(() => {
    setOuvert(false);
  }, [pathname]);

  // Échap ferme le menu. Il recouvre tout l'écran et bloque le défilement du
  // document : c'est un panneau modal, et la touche que tout le monde essaie
  // en premier ne faisait rien. Même attache que les trois autres panneaux du
  // produit — sur `window`, sous garde d'ouverture.
  useEffect(() => {
    if (!ouvert) return;
    const surTouche = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOuvert(false);
    };
    window.addEventListener("keydown", surTouche);
    return () => window.removeEventListener("keydown", surTouche);
  }, [ouvert]);

  if (pathname === "/research") {
    // La sortie du récit : un seul lien, discret, toujours accessible. Le
    // récit garde sa barre de progression (2 px, z-50) et son bandeau de
    // fraîcheur — une barre complète se battrait avec les deux.
    return (
      <Link
        href="/"
        className="fixed left-5 top-4 z-40 font-mono text-[10px] uppercase tracking-[0.2em] text-neutral-500 transition-colors hover:text-neutral-200 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
      >
        {`← ${PRODUIT.nom}`}
      </Link>
    );
  }

  const actif = (href: string) =>
    pathname === href || pathname.startsWith(`${href}/`);

  return (
    <header className="fixed inset-x-0 top-0 z-50 border-b border-white/[0.08] bg-black/75 backdrop-blur-md">
      <nav
        aria-label="Main navigation"
        className="mx-auto flex h-14 w-full max-w-[1280px] items-center justify-between px-5 sm:px-6"
      >
        <div className="flex items-center gap-10">
          <Link
            href="/"
            className="group flex flex-col justify-center transition-opacity hover:opacity-70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
          >
            <span className="font-mono text-[12px] font-medium uppercase tracking-[0.3em] text-neutral-50">
              {PRODUIT.nom}
            </span>
            {/* Le moteur, CITÉ sous le nom et jamais absorbé par lui.
                Deux lignes valent une phrase : « ce produit est ORBIT, il
                tourne sur Black-Litterman ». Masqué sous 1024 px, où la
                barre n'a pas la place — le pied de page le porte partout. */}
            <span className="hidden font-mono text-[8.5px] uppercase tracking-[0.18em] text-neutral-600 lg:block">
              {PRODUIT.moteur}
            </span>
          </Link>

          <div className="hidden items-center gap-7 md:flex">
            {LIENS.map((l) => (
              <Link
                key={l.href}
                href={l.href}
                aria-current={actif(l.href) ? "page" : undefined}
                className={cn(
                  "group relative py-1 text-[13px] tracking-[-0.005em] transition-colors duration-150",
                  "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                  actif(l.href)
                    ? "text-white"
                    : "text-neutral-500 hover:text-neutral-300",
                )}
              >
                {l.libelle}
                {/* Le soulignement porte l'état actif — la grammaire de
                    SegmentedControl, jamais un fond plein. */}
                <span
                  aria-hidden="true"
                  className={cn(
                    "absolute -bottom-[1px] left-0 h-[1px] w-full origin-left transition-transform duration-200 ease-out",
                    actif(l.href)
                      ? "scale-x-100 bg-quant-cyan"
                      : "scale-x-0 bg-white/25 group-hover:scale-x-100",
                  )}
                />
              </Link>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-5">
          <PaletteRecherche />
          <LienCompte />
          <Link
            href="/portfolio"
            className="hidden font-mono text-[11px] uppercase tracking-[0.18em] text-quant-cyan transition-opacity hover:opacity-70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60 sm:block"
          >
            Build portfolio →
          </Link>

          {/* Le menu mobile : un vrai bouton, avec son état annoncé.

              ⚠️ **Le nom accessible ne change PLUS avec l'état.** Il alternait
              entre deux libellés selon `ouvert` — exactement le défaut déjà
              corrigé sur le bouton de l'assistant, revenu ici : un contrôle
              dont le NOM change est introuvable pour qui le cherche par son
              nom, à la voix comme au script, et il paraît en outre disparaître
              puis réapparaître. L'état vit dans `aria-expanded`, qui existe
              précisément pour ça et qui était déjà posé.

              ⚠️ 36 px de côté, sous le plancher tactile de 44 px. La zone
              grandit par `min-h`/`min-w` ; le dessin, lui, ne bouge pas. */}
          <button
            type="button"
            aria-expanded={ouvert}
            aria-label="Menu"
            aria-controls="menu-mobile"
            onClick={() => setOuvert((o) => !o)}
            className="flex min-h-11 min-w-11 flex-col items-center justify-center gap-[5px] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60 md:hidden"
          >
            <span
              aria-hidden="true"
              className={cn(
                "block h-[1px] w-5 bg-neutral-300 transition-transform duration-200",
                ouvert && "translate-y-[3px] rotate-45",
              )}
            />
            <span
              aria-hidden="true"
              className={cn(
                "block h-[1px] w-5 bg-neutral-300 transition-transform duration-200",
                ouvert && "-translate-y-[3px] -rotate-45",
              )}
            />
          </button>
        </div>
      </nav>

      {ouvert && (
        <div
          id="menu-mobile"
          className="fixed inset-x-0 bottom-0 top-14 z-50 flex flex-col overflow-y-auto overscroll-contain bg-black/97 px-6 pb-10 pt-6 backdrop-blur-xl md:hidden"
        >
          {groupes.map((g) => (
            <div key={g.titre} className="mb-2">
              <p className="pt-4 font-mono text-[9.5px] uppercase tracking-[0.24em] text-neutral-600">
                {g.titre}
              </p>
              {g.liens.map((l) => (
                <Link
                  key={l.href}
                  href={l.href}
                  aria-current={actif(l.href) ? "page" : undefined}
                  className={cn(
                    "filet block py-3.5 text-[19px] tracking-[-0.015em] transition-colors",
                    "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
                    actif(l.href) ? "text-white" : "text-neutral-400",
                  )}
                >
                  {l.libelle}
                </Link>
              ))}
            </div>
          ))}
          <Link
            href="/portfolio"
            className="filet mt-auto py-5 font-mono text-[13px] uppercase tracking-[0.2em] text-quant-cyan focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
          >
            Build portfolio →
          </Link>
        </div>
      )}
    </header>
  );
}
