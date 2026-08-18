import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/identite";

/**
 * `robots.txt` — ce qu'un robot d'indexation a le droit de parcourir.
 *
 * ## Pourquoi ce fichier existe
 *
 * Il n'y en avait aucun : `/robots.txt` répondait 404, mesuré en production.
 * Ce n'est pas une panne — l'absence de fichier vaut « tout est autorisé » —
 * mais elle laisse deux choses au hasard, et l'une des deux compte.
 *
 * ## Les deux règles, et leur raison
 *
 *  - **`/account` n'est pas indexable.** Tout y est derrière une session :
 *    un robot n'y verra jamais que l'écran de connexion. L'indexer produit
 *    un résultat de recherche qui promet « mon compte » et livre un
 *    formulaire vide — et ferait entrer une page d'authentification dans les
 *    résultats du produit, ce qui est le premier maillon d'un hameçonnage
 *    par confusion de domaine. Rien de secret n'est protégé ici : c'est du
 *    rangement, et RLS reste la seule chose qui protège des données ;
 *  - **le plan du site est annoncé.** Un robot qui ne le trouve pas se
 *    contente des liens qu'il rencontre ; or `/research` est atteignable
 *    depuis l'accueil par un seul lien, et les pages produit vivent derrière
 *    une navigation.
 *
 * ⚠️ **Aucun `Disallow` sur les routes de calcul.** Elles sont servies par
 * la réécriture `/backend/*`, qui n'est référencée par aucun lien : un robot
 * n'a aucune raison de les atteindre, et les nommer ici les ANNONCERAIT —
 * `robots.txt` est public, et un attaquant le lit en premier. Ce qui protège
 * ces routes est le limiteur de débit, pas une ligne de politesse.
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      disallow: ["/account"],
    },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
