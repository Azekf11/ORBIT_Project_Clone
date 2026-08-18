"use client";

/**
 * Supprimer son compte — le geste que la cascade attendait depuis `0001`.
 *
 * ## Pourquoi cet écran existe
 *
 * Les quatre clés étrangères du schéma sont en `ON DELETE CASCADE`, et la
 * documentation s'en réclamait pour dire le droit à l'effacement satisfait.
 * La cascade est bien là — mais **rien ne la déclenchait** : ni écran, ni
 * route. Une propriété du schéma que le produit ne savait pas exercer.
 *
 * ## Trois choix de présentation, et chacun protège quelque chose
 *
 * - **replié par défaut.** Un bouton « supprimer » posé à côté de « save »
 *   finit par être cliqué par erreur. Il faut d'abord DEMANDER à voir la
 *   section ;
 * - **l'adresse se recopie à la main.** Un « êtes-vous sûr ? » ne protège de
 *   rien : on clique deux fois aussi vite qu'une. Recopier son adresse est le
 *   plus petit geste qui exige de LIRE ;
 * - **ce qui part est énuméré AVANT**, pas après. « Tout sera supprimé » ne
 *   dit pas ce qu'on perd ; la liste, si.
 *
 * ⚠️ **L'identité n'est jamais envoyée.** Le corps ne porte que la
 * confirmation ; c'est le `sub` du jeton VÉRIFIÉ que le serveur supprime. Un
 * identifiant transmis d'ici donnerait à tout porteur de compte le pouvoir de
 * supprimer les autres, et le modèle d'entrée le refuse explicitement.
 */

import { useState } from "react";

import { useSession } from "./session";
import { ChampTexte, MessageFormulaire } from "./champs";

export function SuppressionCompte() {
  const { session, seDeconnecter } = useSession();
  const [ouvert, setOuvert] = useState(false);
  const [saisie, setSaisie] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  if (session.etat !== "connecte") return null;
  const courriel = session.session.user.email ?? "";
  const jeton = session.session.access_token;
  // La comparaison est LOCALE et sert à armer le bouton. Celle qui décide est
  // faite par le serveur, contre l'adresse du JETON : une vérification côté
  // client seule se contournerait en appelant la route directement.
  const concorde = saisie.trim().toLowerCase() === courriel.trim().toLowerCase();

  async function supprimer() {
    if (!concorde || enCours) return;
    setEnCours(true);
    setErreur(null);
    try {
      const reponse = await fetch("/backend/account/delete", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${jeton}`,
        },
        body: JSON.stringify({ confirmation: saisie.trim() }),
      });
      if (!reponse.ok) {
        const corps = (await reponse.json().catch(() => null)) as
          | { error?: string }
          | null;
        setErreur(
          corps?.error ??
            "Your account could not be deleted right now. Nothing was changed.",
        );
        setEnCours(false);
        return;
      }
      // La session locale n'a plus d'objet : le compte n'existe plus. On la
      // ferme nous-mêmes plutôt que de laisser un jeton mort tourner jusqu'à
      // son expiration, qui montrerait des écrans vides sans expliquer.
      await seDeconnecter();
    } catch {
      setErreur(
        "We could not reach the sign-in service. Nothing was deleted — check " +
          "your connection and try again.",
      );
      setEnCours(false);
    }
  }

  return (
    <section className="mt-16">
      <h3 className="surtitre text-neutral-600">Delete account</h3>

      {!ouvert ? (
        <button
          type="button"
          onClick={() => setOuvert(true)}
          className="filet mt-4 min-h-11 pt-4 font-mono text-[11px] uppercase tracking-[0.16em] text-neutral-500 transition-colors hover:text-quant-down"
        >
          Delete my account →
        </button>
      ) : (
        <div className="mt-4 max-w-[440px]">
          <p className="text-[13.5px] leading-relaxed text-neutral-400">
            This removes your account and everything attached to it:
          </p>
          {/* Ce qui part, ÉNUMÉRÉ. « Tout sera supprimé » ne dit pas ce qu'on
              perd — et c'est précisément ce qu'on veut faire relire. */}
          <ul className="mt-3 space-y-1.5 text-[13px] leading-relaxed text-neutral-500">
            <li>· your display name and saved preferences</li>
            <li>· every portfolio you saved, and all their versions</li>
            <li>· your two-factor setup, if you enrolled one</li>
          </ul>
          <p className="mt-4 text-[13px] leading-relaxed text-quant-down/90">
            This cannot be undone. There is no recovery and no grace period.
          </p>

          <div className="mt-6">
            <ChampTexte
              libelle={`Type ${courriel} to confirm`}
              value={saisie}
              onChange={(e) => setSaisie(e.target.value)}
              autoComplete="off"
              placeholder={courriel}
            />
          </div>

          <div className="mt-6 flex flex-wrap items-center gap-4">
            {/* ⚠️ Un bouton FRANC, et non `BoutonPrincipal` : celui-ci est un
                `type="submit"`, qui ne déclenche rien hors d'un formulaire —
                y emboîter un `onClick` aurait produit un bouton d'apparence
                normale et sans effet. Et l'action destructrice porte sa propre
                couleur, celle du risque partout ailleurs dans le produit. */}
            <button
              type="button"
              onClick={() => void supprimer()}
              disabled={!concorde || enCours}
              className="min-h-11 border border-quant-down/50 px-5 font-mono text-[10.5px] uppercase tracking-[0.14em] text-quant-down transition-colors hover:border-quant-down disabled:opacity-40 disabled:hover:border-quant-down/50"
            >
              {enCours ? "deleting…" : "Delete my account"}
            </button>
            <button
              type="button"
              onClick={() => {
                setOuvert(false);
                setSaisie("");
                setErreur(null);
              }}
              className="min-h-11 font-mono text-[10.5px] uppercase tracking-[0.14em] text-neutral-500 transition-colors hover:text-white"
            >
              cancel
            </button>
          </div>

          {erreur && <MessageFormulaire genre="erreur">{erreur}</MessageFormulaire>}
        </div>
      )}
    </section>
  );
}
