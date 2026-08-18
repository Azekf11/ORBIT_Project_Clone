import type { NextConfig } from "next";

/**
 * Le front ne parle jamais directement au serveur Python : il appelle
 * `/backend/*`, que Next réécrit vers l'API locale (api.py, port 8787).
 *
 * Deux bénéfices concrets :
 *  - même origine côté navigateur, donc aucun préflight CORS ni surprise
 *    de cookies ;
 *  - l'adresse du backend est déclarée à UN seul endroit. Le jour où l'API
 *    déménage (autre port, machine distante, conteneur), on change cette
 *    ligne et rien d'autre dans l'application.
 */
const BACKEND = process.env.BACKEND_URL ?? "http://127.0.0.1:8787";

const nextConfig: NextConfig = {
  /**
   * Sortie autonome : Next produit `.next/standalone`, un serveur qui
   * n'embarque que les modules réellement atteints. C'est ce qui fait passer
   * l'image du site de ~700 Mo à ~150 Mo (voir `frontend/Dockerfile`).
   *
   * Sans effet sur `next dev`, et sans effet sur le build de la CI autrement
   * qu'en ajoutant un dossier de sortie.
   *
   * ⚠ Conséquence à connaître : en mode autonome, la configuration RÉSOLUE est
   * sérialisée au build. `BACKEND` ci-dessus est donc figé au moment du
   * `npm run build`, et poser `BACKEND_URL` à l'exécution n'y change plus
   * rien — d'où l'`ARG BACKEND_URL` du Dockerfile.
   *
   * ⚠ DÉSACTIVÉ SUR VERCEL, et ce n'est pas une optimisation. Une version
   * antérieure de ce commentaire affirmait que Vercel IGNORAIT ce réglage —
   * c'était vrai, ça ne l'est plus : constaté au premier déploiement réel
   * (2026-08-07, Next 16.3/Turbopack), le build compile, TypeScript passe,
   * les quatre pages se génèrent… puis l'étape `onBuildComplete` de Vercel
   * échoue sur `ENOENT: .next/next-server.js.nft.json` — la sortie autonome
   * déplace les fichiers de traçage que la plateforme s'attend à lire.
   * `VERCEL=1` est posé par leurs conteneurs de build ; partout ailleurs
   * (Docker, CI, local), la sortie autonome reste demandée. La règle
   * « BACKEND_URL est une variable de BUILD » vaut dans LES DEUX modes :
   * la réécriture est résolue au `next build`. Voir docs/research/deploiement.md.
   */
  output: process.env.VERCEL ? undefined : "standalone",

  async rewrites() {
    return [{ source: "/backend/:path*", destination: `${BACKEND}/api/:path*` }];
  },

  /**
   * Les en-têtes de durcissement du SITE — audit du 2026-08-10.
   *
   * Le pendant de ceux que l'API pose déjà (`backend/service/app.py`) : les
   * deux surfaces servent du contenu rendu, les deux doivent les porter.
   *
   * La CSP est écrite pour ce que le site fait RÉELLEMENT, mesuré avant :
   *  - `script-src 'unsafe-inline'` : l'hydratation Next passe par des
   *    scripts en ligne sans nonce — les retirer rend chaque page inerte.
   *    La politique bloque quand même tout script d'une AUTRE origine, ce
   *    qui est l'essentiel du risque d'injection ;
   *  - en dev seulement, `'unsafe-eval'` s'ajoute : Turbopack en a besoin
   *    pour le rechargement à chaud, et une CSP qui casse `next dev` serait
   *    contournée en dix minutes ;
   *  - `style-src 'unsafe-inline'` : Motion pilote les scènes par des styles
   *    en ligne recalculés au défilement — c'est l'architecture du récit ;
   *  - `connect-src 'self'` + l'origine SUPABASE, et rien d'autre. Tout le
   *    calcul passe par la réécriture `/backend/*` (même origine) ; une page
   *    qui appellerait Render en direct casserait, et c'est voulu.
   *
   *    ⚠️ **L'authentification, elle, parle à Supabase DEPUIS le navigateur** —
   *    c'est la décision d'architecture du SaaS : le jeton de l'utilisateur
   *    va à GoTrue et PostgREST, et RLS arbitre. Sans cette origine dans
   *    `connect-src`, la CSP bloque la connexion et l'écran affiche « email
   *    et mot de passe ne correspondent pas » sur des identifiants
   *    parfaitement valides. Trouvé au navigateur, invisible à la relecture :
   *    la requête n'apparaît même pas dans l'onglet réseau, elle est refusée
   *    avant d'être émise.
   *
   *    L'origine est DÉRIVÉE de `NEXT_PUBLIC_SUPABASE_URL`, jamais écrite en
   *    dur : la coller ici la ferait diverger le jour d'un changement de
   *    projet — ce qui est arrivé une fois, Tokyo remplacé en une journée.
   */
  async headers() {
    const script =
      process.env.NODE_ENV === "development"
        ? "'self' 'unsafe-inline' 'unsafe-eval'"
        : "'self' 'unsafe-inline'";
    // On ne garde que le SCHÉMA et l'HÔTE : une URL complète dans une
    // directive CSP est ignorée en silence par certains navigateurs.
    let origineSupabase = "";
    try {
      const u = process.env.NEXT_PUBLIC_SUPABASE_URL;
      if (u) origineSupabase = ` ${new URL(u).origin}`;
    } catch {
      // URL mal formée : on n'ajoute rien plutôt que d'écrire une directive
      // invalide, qui ferait tomber la CSP ENTIÈRE sur certains navigateurs.
    }
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Strict-Transport-Security", value: "max-age=15552000" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=(), payment=()",
          },
          {
            key: "Content-Security-Policy",
            value:
              `default-src 'self'; script-src ${script}; ` +
              "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; " +
              `connect-src 'self'${origineSupabase}; ` +
              "font-src 'self' data:; object-src 'none'; " +
              "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
          },
        ],
      },
    ];
  },
};

export default nextConfig;
