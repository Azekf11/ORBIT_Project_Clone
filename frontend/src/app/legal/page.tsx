import type { Metadata } from "next";
import { AmbientBackground } from "@/components/ambient-background";
import { PRODUIT } from "@/lib/identite";

/**
 * Légal et vie privée — une page, quatre blocs, zéro prétention.
 *
 * **La règle d'écriture : ne rien affirmer qui ne soit vérifiable dans le
 * code.** « Aucun cookie » est vrai parce qu'aucun `document.cookie` ni
 * `Set-Cookie` n'existe dans le dépôt — et un test l'épingle. « Aucun ordre
 * exécuté » est vrai parce qu'aucun chemin de code vers un courtier n'existe.
 * Une page légale qui promettrait plus que le code ne tient serait exactement
 * le genre d'affirmation invérifiable que ce projet s'interdit partout.
 *
 * ## ⚠️ Elle avait CESSÉ d'être vraie — corrigé le 2026-08-14
 *
 * La règle ci-dessus n'est pas acquise une fois pour toutes : elle se périme
 * quand le produit avance et que la page ne suit pas. C'est arrivé, et la
 * page a passé plusieurs semaines à décrire un produit qui n'existait plus.
 * Quatre écarts, tous mesurés dans le code avant d'être corrigés :
 *
 *  1. **elle ignorait l'existence des COMPTES.** Depuis la couche SaaS, le
 *     produit détient une adresse de courriel, un mot de passe (haché et
 *     gardé par GoTrue), un nom d'affichage, des préférences, des
 *     portefeuilles sauvegardés et un facteur TOTP. Une page de vie privée
 *     qui ne mentionne rien de tout cela ne remplit pas le seul office pour
 *     lequel elle existe ;
 *  2. **elle affirmait qu'aucune adresse n'est écrite en base.** Faux depuis
 *     la migration `0005` : `demo_runs.client_hash` porte un HMAC de
 *     l'adresse, dans Postgres. C'est une empreinte et non l'adresse, la
 *     nuance est réelle — mais « rien n'est écrit » ne l'est pas ;
 *  3. **elle ne disait pas que l'assistant envoie la question tapée à un
 *     tiers** (Google). C'est le SEUL flux où du contenu écrit par
 *     l'utilisateur quitte le système ; l'omettre pendant qu'on précise que
 *     les prix, eux, sont récupérés par le serveur est le pire arbitrage
 *     possible ;
 *  4. **elle ne disait pas comment effacer son compte**, alors que la route
 *     et l'écran existent.
 *
 * La leçon est de MÉTHODE : une affirmation vérifiable dans le code doit
 * l'être *encore*. `TestPageLegale` confronte désormais chaque affirmation
 * de la page à ce que le dépôt fait aujourd'hui.
 *
 * Statique, serveur, sans JavaScript client : une page de conditions qui
 * aurait besoin d'hydratation pour s'afficher dirait déjà quelque chose de
 * faux sur elle-même.
 */
export const metadata: Metadata = {
  title: `Legal & privacy · ${PRODUIT.nom}`,
  description:
    "What this research demo is, what data it processes, and what it never does — no cookies, no analytics, no order execution.",
};

const BLOCS = [
  {
    titre: "Research disclaimer",
    points: [
      "This site is the interactive demonstration of a student research project (a 3-month internship project). It is not a commercial product and not investment advice — nothing here is a recommendation to buy, sell or hold any asset.",
      "Backtest figures come from one frozen 31-period historical path (2024→2026). The project's own analysis shows the headline gross edge is indistinguishable from sampling noise; past performance on one path is not evidence of future performance.",
      "No order is ever executed. There is no code path from this application to any broker or exchange account — a verifiable property of the repository, not a policy statement.",
    ],
  },
  {
    titre: "Privacy",
    points: [
      "No cookies. The site sets no cookies, uses no analytics, no advertising, and no fingerprinting.",
      "One browser-local preference (dismissing the freshness banner) is kept in your browser's sessionStorage; it never leaves your device and disappears when the tab session ends.",
      "The API rate limiter counts requests per network address in server memory only — never written anywhere, purged as its window slides, lost on every restart.",
      "The two model-quota budgets do keep a short-lived counter in the database, and neither one stores what it counts. The public agent demo stores a keyed hash (HMAC) of the network address, never the address; the assistant stores a keyed hash of your account id. Both tables hold only a fingerprint and a timestamp, cannot be joined to anything, and rows past the counting window are deleted on the next call.",
      "Market data (Binance, Kraken, CoinGecko, FRED) is fetched by the server — your browser never contacts those providers from this site.",
      "The assistant sends your typed question, together with a summary of the portfolio currently on your screen, to Google's Gemini API to produce an answer. Your question is not stored by us: only the fact that a call happened is counted, against the quota. If you would rather not send something to a third party, do not type it there.",
      "Hosting platforms (Vercel, Render, Supabase) keep their own standard access logs, as virtually all web hosting does.",
    ],
  },
  {
    titre: "Your account and your data",
    points: [
      "An account is optional. Every screen except the account area works without one — nothing about the research, the backtest or the portfolio builder is behind a sign-in.",
      "If you do create one, Supabase Auth holds your email address and your password. We never see, handle or store a password: it is hashed and kept by Supabase Auth, and no password ever reaches this project's own database.",
      "What this project stores about you: a display name if you set one, your default risk profile and horizon, and the portfolios you choose to save — each saved version keeping the allocation, the constraints you asked for, and the AI views that produced it, so that it can be re-read later exactly as it was generated.",
      "Where it is stored: a PostgreSQL database hosted by Supabase in the EU (eu-central-1, Frankfurt), the same region as the API.",
      "How it is kept separate: every row is filtered by the database itself against the identity carried by your token (row-level security). The application never selects your data by an identifier sent from the browser — a property tested against the real database, including by attempting the attacks and then checking the victim's rows.",
      "Two-factor authentication is optional and handled by Supabase Auth. The shared secret and the codes never pass through this project's server.",
      "You can delete your account from the account screen. It removes the account and, by cascade, everything attached to it: profile, preferences, portfolios and every saved version. There is no grace period and no recovery.",
    ],
  },
  {
    titre: "Terms of use",
    points: [
      "The demo is provided as-is, without warranty of any kind, for demonstration and educational purposes.",
      "The live agent demonstration spends the owner's model quota and is therefore strictly limited: per-visitor and global budgets apply, and the service may pause when they are exhausted. Do not attempt to circumvent these limits.",
      "The research data served by the API is published for transparency; cite it as a student research project if you reuse it.",
    ],
  },
] as const;

export default function PageLegal() {
  return (
    <>
      <AmbientBackground />
      <main className="relative mx-auto w-full max-w-[860px] px-5 pb-10 pt-28 sm:px-6">
        <header>
          <p className="surtitre text-neutral-600">Legal &amp; privacy</p>
          <h1 className="display-m mt-4 text-neutral-50">
            What this demo is, and what it never does.
          </h1>
          <p className="mesure mt-4 text-[14.5px] leading-relaxed text-neutral-500">
            Every statement on this page corresponds to a verifiable property
            of the code — nothing here promises more than the repository holds.
          </p>
        </header>

        {BLOCS.map((b) => (
          <section key={b.titre} aria-label={b.titre} className="mt-14">
            <h2 className="surtitre text-neutral-600">{b.titre}</h2>
            <ul className="mt-4 space-y-4">
              {b.points.map((p, i) => (
                <li
                  key={i}
                  className="filet pt-4 text-[13.5px] leading-relaxed text-neutral-400"
                >
                  {p}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </main>
    </>
  );
}
