"use client";

/**
 * Changer son mot de passe SANS passer par la boîte aux lettres.
 *
 * ## Le manque que cet écran comble
 *
 * La section Sécurité ne couvrait que le TOTP. Un utilisateur **connecté** qui
 * voulait changer son mot de passe n'avait qu'un chemin : se déconnecter,
 * cliquer « mot de passe oublié », attendre un courriel, suivre un lien. C'est
 * le parcours de quelqu'un qui a PERDU son mot de passe, imposé à quelqu'un
 * qui l'a très bien en tête — et il dépend d'une boîte aux lettres qu'on n'a
 * pas toujours sous la main.
 *
 * ## Ce qui est réutilisé, et pourquoi c'est important
 *
 * `updateUser({ password })`, `ChampMotDePasse`, `ForceMotDePasse` — les mêmes
 * primitives que `reinitialisation.tsx`. Une seconde implémentation de la
 * règle de longueur, ou une seconde jauge de force, finirait par diverger : le
 * même mot de passe serait accepté ici et refusé là, sans que personne sache
 * lequel des deux écrans a raison.
 *
 * ⚠️ **Aucun mot de passe ne touche notre base.** GoTrue hache et stocke ;
 * notre schéma n'a aucune colonne de mot de passe, et les migrations le
 * prouvent (`tests/`). On n'écrit pas de hachage à la main — c'est la source
 * classique de cette famille de failles.
 *
 * ⚠️ **On ne redemande pas l'ancien mot de passe.** GoTrue ne le vérifie pas
 * sur `updateUser`, et le demander pour le comparer nous-mêmes obligerait à le
 * faire transiter pour rien. La protection réelle est ailleurs : la session
 * doit être ouverte, et un compte à double authentification exige déjà le
 * facteur avant que cet écran ne soit rendu.
 */

import { useState } from "react";

import { supabase } from "@/lib/supabase";
import {
  BoutonPrincipal,
  ChampMotDePasse,
  ForceMotDePasse,
  MessageFormulaire,
  estPanneReseau,
} from "./champs";

/** Le minimum imposé par GoTrue, rappelé AVANT l'envoi — un aller-retour
 *  réseau pour apprendre une règle qu'on connaît est un aller-retour de trop.
 *  La jauge de force, elle, reste INFORMATIVE : la seule règle bloquante est
 *  celle que le serveur applique aussi. */
const LONGUEUR_MINIMALE = 6;

export function ChangerLeMotDePasse() {
  const [motDePasse, setMotDePasse] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [fait, setFait] = useState(false);

  const assezLong = motDePasse.length >= LONGUEUR_MINIMALE;
  const concordent = confirmation.length > 0 && confirmation === motDePasse;
  const valide = assezLong && concordent;

  async function enregistrer(e: React.FormEvent) {
    e.preventDefault();
    if (!valide || enCours) return;
    setEnCours(true);
    setErreur(null);
    setFait(false);
    const { error } = await supabase().auth.updateUser({ password: motDePasse });
    setEnCours(false);
    if (error) {
      // Trois issues, jamais deux : une panne réseau n'est pas un refus, et
      // envoyer réessayer un mot de passe parfaitement valable est le défaut
      // que l'écran de connexion a déjà corrigé une fois.
      setErreur(
        estPanneReseau(error)
          ? "We could not reach the sign-in service. Check your connection and try again."
          : error.message.toLowerCase().includes("different")
          ? "That's already this account's password — pick a different one."
          : "The password couldn't be saved. Try again in a moment.",
      );
      return;
    }
    setMotDePasse("");
    setConfirmation("");
    setFait(true);
  }

  return (
    <form onSubmit={(e) => void enregistrer(e)} className="mt-12">
      <h3 className="surtitre text-neutral-600">Password</h3>
      <p className="mt-3 max-w-[520px] text-[13.5px] leading-relaxed text-neutral-400">
        Change it here without leaving the page. Your other devices stay signed
        in — sign out from each one if you want them locked out.
      </p>

      <div className="mt-6 max-w-[380px] space-y-5">
        <div>
          <ChampMotDePasse
            libelle="New password"
            autoComplete="new-password"
            value={motDePasse}
            onChange={(e) => setMotDePasse(e.target.value)}
            placeholder={`At least ${LONGUEUR_MINIMALE} characters`}
          />
          <ForceMotDePasse mdp={motDePasse} />
        </div>
        <ChampMotDePasse
          libelle="Confirm it"
          autoComplete="new-password"
          value={confirmation}
          onChange={(e) => setConfirmation(e.target.value)}
          placeholder="The same password, again"
        />
        {/* La concordance se dit EN DIRECT : l'apprendre à la soumission fait
            retaper deux champs pour une faute de frappe. */}
        {confirmation.length > 0 && !concordent && (
          <p className="font-mono text-[11px] text-quant-down/90">
            The two entries don&apos;t match.
          </p>
        )}
        <BoutonPrincipal
          enCours={enCours}
          libelleEnCours="saving…"
          disabled={!valide}
        >
          Change password
        </BoutonPrincipal>
      </div>

      {erreur && <MessageFormulaire genre="erreur">{erreur}</MessageFormulaire>}
      {fait && (
        <MessageFormulaire genre="info">
          Password changed. Use it the next time you sign in.
        </MessageFormulaire>
      )}
    </form>
  );
}
