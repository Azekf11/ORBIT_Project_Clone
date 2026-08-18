import type { MetadataRoute } from "next";
import { PAGES } from "@/lib/recherche";
import { SITE_URL } from "@/lib/identite";

/**
 * Le plan du site — dérivé des routes déclarées, jamais retapé.
 *
 * ## Pourquoi ce fichier existe
 *
 * `/sitemap.xml` répondait 404. Sans plan, un robot ne connaît que les pages
 * qu'il rencontre en suivant des liens — et la moitié du produit vit derrière
 * une barre de navigation rendue côté client.
 *
 * ## Ce qui est EXCLU, et pourquoi
 *
 * `/account` et `/account/reset` : tout y est derrière une session, donc un
 * robot n'y verrait qu'un formulaire. `robots.ts` le refuse déjà ; l'annoncer
 * ici en même temps serait une contradiction dans deux fichiers voisins.
 *
 * ⚠️ **La liste des pages n'est PAS écrite ici.** Elle vient de `PAGES`
 * (`lib/recherche.ts`), la déclaration unique des routes du produit — la même
 * que lit la palette de recherche. Une seconde liste dériverait au premier
 * ajout de route, et la dérive serait SILENCIEUSE : un plan du site
 * incomplet ne casse rien, ne fait rougir aucun test, et ne se découvre que
 * le jour où l'on cherche pourquoi une page n'apparaît nulle part. C'est
 * exactement le mode de panne des liens morts du README, déjà payé ici.
 * `tests/test_surfaces_publiques.py` compare la sortie de ce fichier au
 * CONTENU RÉEL de `app/`, donc une route ajoutée sans y penser fait rougir.
 *
 * ⚠️ **Aucun `lastModified`.** Il faudrait une date de dernière modification
 * par page ; le dépôt n'en tient aucune, et `new Date()` en produirait une
 * FAUSSE — « modifiée à chaque build » n'est pas une information, c'est un
 * bruit qui apprend au robot à ne plus lire le champ. Le principe n°1 vaut
 * aussi pour une métadonnée : on ne fabrique pas une donnée qu'on n'a pas.
 */

/** Ce qui exige une session, donc n'a rien à faire dans un index public. */
export const ROUTES_PRIVEES = ["/account", "/account/reset"] as const;

export default function sitemap(): MetadataRoute.Sitemap {
  const routes = [
    "/",
    ...PAGES.map((p) => p.href).filter(
      (href) => !ROUTES_PRIVEES.some((prive) => href === prive),
    ),
  ];

  return routes.map((href) => ({
    url: `${SITE_URL}${href === "/" ? "" : href}`,
    // `priority` seul : c'est le seul champ que ce site puisse remplir
    // honnêtement. L'accueil est la porte d'entrée, le reste est à égalité —
    // hiérarchiser plus finement serait une opinion déguisée en donnée.
    priority: href === "/" ? 1 : 0.8,
  }));
}
