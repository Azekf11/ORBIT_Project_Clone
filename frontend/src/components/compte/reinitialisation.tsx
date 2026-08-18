"use client";

/**
 * La fin du mot de passe oublié : le lien du courriel atterrit ICI.
 *
 * Le flux, dans l'ordre — et chaque étape a son écran :
 *
 * 1. l'URL porte `?code=` (PKCE). On l'échange contre une session — l'échange
 *    ne réussit QUE dans le navigateur qui a demandé le lien, parce que le
 *    vérifieur PKCE vit dans son stockage local. Un lien ouvert ailleurs
 *    échoue proprement, avec la marche à suivre ;
 * 2. session ouverte → on demande le NOUVEAU mot de passe (deux fois) ;
 * 3. `updateUser` le pose chez GoTrue — jamais chez nous — et l'écran renvoie
 *    vers le compte, déjà connecté.
 *
 * ⚠️ Le code est à USAGE UNIQUE et expire : arriver ici avec un code déjà
 * consommé ou périmé est un cas NORMAL (double clic dans le courriel, vieux
 * message), pas une panne — l'écran dit de redemander un lien, sans jargon.
 */

import { useEffect, useRef, useState } from "react";
import Link from "next/link";

import { OrbitLoader } from "@/components/ui/orbit-loader";
import { comptesDisponibles, supabase } from "@/lib/supabase";
import {
  BoutonPrincipal,
  ChampMotDePasse,
  ForceMotDePasse,
  MessageFormulaire,
  estPanneReseau,
} from "./champs";

const LONGUEUR_MINIMALE = 6;

type Etape =
  | { nom: "echange" }
  | { nom: "saisie" }
  | { nom: "fait" }
  | { nom: "lien_mort"; raison: string };

export function Reinitialisation() {
  const [etape, setEtape] = useState<Etape>({ nom: "echange" });
  const [motDePasse, setMotDePasse] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  // ⚠️ L'échange ne doit partir qu'UNE fois : StrictMode rejoue les effets en
  // dev, et un code PKCE est à usage unique — le second échange échouerait et
  // l'écran dirait « lien mort » sur un lien parfaitement sain.
  const dejaEchange = useRef(false);

  useEffect(() => {
    if (!comptesDisponibles || dejaEchange.current) return;
    dejaEchange.current = true;

    /**
     * ⚠️ **Toute erreur était rendue « ce lien a expiré », y compris une
     * panne réseau** — sur un lien parfaitement valide. L'utilisateur repart
     * alors en demander un autre, qui échouera de la même façon.
     *
     * C'est exactement le défaut que l'écran de connexion a corrigé avec
     * `estPanneReseau`, et qui n'avait pas été porté ici. Les deux issues
     * n'appellent pas le même geste : réessayer, ou redemander un lien.
     */
    const versEchec = (e: { status?: number; name?: string } | null) =>
      setEtape({
        nom: "lien_mort",
        raison: e && estPanneReseau(e)
          ? "We could not reach the sign-in service. Your link is probably "
            + "fine — check your connection and reload this page."
          :
          "This link has expired or was already used — they only work once, " +
          "and only in the browser that asked for them. Ask for a new one " +
          "from the sign-in screen.",
      });

    // Deux formes de lien atterrissent ici, et la page accepte les deux :
    //  - `?code=` — le flux PKCE, celui du courriel demandé par CE navigateur ;
    //  - `#access_token=…&refresh_token=…` — le flux implicite, celui des
    //    liens émis par l'API d'administration (aucun vérifieur PKCE
    //    n'existe pour eux). C'est aussi ce qui rend le parcours testable de
    //    bout en bout sans boîte aux lettres.
    const code = new URLSearchParams(window.location.search).get("code");
    const fragment = new URLSearchParams(window.location.hash.slice(1));
    const accessToken = fragment.get("access_token");
    const refreshToken = fragment.get("refresh_token");

    if (code) {
      void supabase()
        .auth.exchangeCodeForSession(code)
        .then(({ error }) => (error ? versEchec(error) : setEtape({ nom: "saisie" })));
    } else if (accessToken && refreshToken) {
      // ⚠️ Le fragment est EFFACÉ de la barre d'adresse dès qu'il est lu :
      // un jeton de session n'a rien à faire dans l'historique du navigateur.
      window.history.replaceState(null, "", window.location.pathname);
      void supabase()
        .auth.setSession({ access_token: accessToken, refresh_token: refreshToken })
        .then(({ error }) => (error ? versEchec(error) : setEtape({ nom: "saisie" })));
    } else {
      setEtape({
        nom: "lien_mort",
        raison:
          "This page only works from the link in the reset email. Ask for a new link from the sign-in screen.",
      });
    }
  }, []);

  const confirmationUtile = confirmation.length > 0;
  const confirmationOk = motDePasse === confirmation;
  const valide = motDePasse.length >= LONGUEUR_MINIMALE && confirmationOk;

  async function enregistrer(e: React.FormEvent) {
    e.preventDefault();
    if (!valide || enCours) return;
    setEnCours(true);
    setErreur(null);
    const { error } = await supabase().auth.updateUser({
      password: motDePasse,
    });
    setEnCours(false);
    if (error) {
      // GoTrue refuse notamment de REPOSER le même mot de passe. Le message
      // reste actionnable sans transporter sa prose technique.
      setErreur(
        error.message.toLowerCase().includes("different")
          ? "That's already this account's password — pick a different one."
          : "The password couldn't be saved. Try again in a moment.",
      );
      return;
    }
    setEtape({ nom: "fait" });
  }

  if (!comptesDisponibles) {
    return (
      <MessageFormulaire genre="info">
        Accounts are not enabled on this deployment.
      </MessageFormulaire>
    );
  }

  if (etape.nom === "echange") {
    return (
      <div className="flex justify-center py-24">
        <OrbitLoader texte="checking your reset link…" />
      </div>
    );
  }

  if (etape.nom === "lien_mort") {
    return (
      <div className="mx-auto w-full max-w-[420px]">
        <p className="surtitre text-neutral-600">Reset password</p>
        <h1 className="display-s mt-3 text-white">This link won't work</h1>
        <p className="mt-3 text-[13.5px] leading-relaxed text-neutral-400">
          {etape.raison}
        </p>
        <Link
          href="/account"
          className="mt-8 inline-block min-h-11 pt-2 font-mono text-[11px] uppercase tracking-[0.16em] text-quant-cyan transition-opacity hover:opacity-70"
        >
          back to sign in →
        </Link>
      </div>
    );
  }

  if (etape.nom === "fait") {
    return (
      <div className="mx-auto w-full max-w-[420px]">
        <p className="surtitre text-neutral-600">Reset password</p>
        <h1 className="display-s mt-3 text-white">Done — you're signed in</h1>
        <p className="mt-3 text-[13.5px] leading-relaxed text-neutral-400">
          Your new password is saved, and this browser is already signed in
          with it.
        </p>
        <Link
          href="/account"
          className="mt-8 inline-block min-h-11 pt-2 font-mono text-[11px] uppercase tracking-[0.16em] text-quant-cyan transition-opacity hover:opacity-70"
        >
          go to your account →
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-[420px]">
      <p className="surtitre text-neutral-600">Reset password</p>
      <h1 className="display-s mt-3 text-white">Choose a new password</h1>
      <form onSubmit={enregistrer} className="mt-8 space-y-5">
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
        <div>
          <ChampMotDePasse
            libelle="Confirm password"
            autoComplete="new-password"
            value={confirmation}
            onChange={(e) => setConfirmation(e.target.value)}
            placeholder="The same password, again"
          />
          {confirmationUtile && !confirmationOk && (
            <p className="mt-2 font-mono text-[11px] text-quant-down/90">
              The two passwords don't match yet.
            </p>
          )}
        </div>
        {enCours ? (
          <div className="filet pt-5">
            <OrbitLoader size="sm" texte="saving your password…" />
          </div>
        ) : (
          <BoutonPrincipal enCours={false} libelleEnCours="" disabled={!valide}>
            Save the new password →
          </BoutonPrincipal>
        )}
        <span aria-live="polite" className="sr-only">
          {enCours ? "Saving" : (erreur ?? "")}
        </span>
      </form>
      {erreur && <MessageFormulaire genre="erreur">{erreur}</MessageFormulaire>}
    </div>
  );
}
