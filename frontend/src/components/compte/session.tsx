"use client";

/**
 * La session : un seul endroit qui sait qui est connecté.
 *
 * ⚠️ **L'état initial n'est PAS « déconnecté », c'est « on ne sait pas
 * encore ».** Supabase relit la session depuis le stockage local de façon
 * asynchrone ; démarrer à « déconnecté » ferait clignoter l'écran de connexion
 * devant un utilisateur parfaitement authentifié, à chaque rechargement. Les
 * trois états sont donc distincts et l'interface les traite séparément.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import type { Session } from "@supabase/supabase-js";

import { comptesDisponibles, supabase } from "@/lib/supabase";

type EtatSession =
  | { etat: "chargement" }
  | { etat: "anonyme" }
  | { etat: "connecte"; session: Session };

type Contexte = {
  session: EtatSession;
  /** Le jeton d'accès courant, ou `null`. Lu par les appels à PostgREST. */
  jeton: string | null;
  seDeconnecter: () => Promise<void>;
};

const ContexteSession = createContext<Contexte>({
  session: { etat: "anonyme" },
  jeton: null,
  seDeconnecter: async () => {},
});

export function FournisseurSession({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<EtatSession>(
    // Sans comptes configurés, il n'y a rien à attendre : on part anonyme,
    // et le produit public fonctionne exactement comme avant.
    comptesDisponibles ? { etat: "chargement" } : { etat: "anonyme" },
  );

  useEffect(() => {
    if (!comptesDisponibles) return;
    let vivant = true;
    const client = supabase();

    void client.auth.getSession().then(({ data }) => {
      if (!vivant) return;
      setSession(
        data.session
          ? { etat: "connecte", session: data.session }
          : { etat: "anonyme" },
      );
    });

    // ⚠️ L'abonnement couvre AUSSI l'expiration et le rafraîchissement, pas
    // seulement la connexion : sans lui, une session périmée laisserait
    // l'écran afficher des données que le serveur refuse déjà.
    const { data: abonnement } = client.auth.onAuthStateChange((_e, s) => {
      if (!vivant) return;
      setSession(s ? { etat: "connecte", session: s } : { etat: "anonyme" });
    });

    return () => {
      vivant = false;
      abonnement.subscription.unsubscribe();
    };
  }, []);

  const seDeconnecter = useCallback(async () => {
    if (!comptesDisponibles) return;
    await supabase().auth.signOut();
    // On ne pose pas l'état à la main : `onAuthStateChange` le fera. Le poser
    // ici ET là créerait deux sources de vérité pour la même chose.
  }, []);

  const valeur = useMemo<Contexte>(
    () => ({
      session,
      jeton: session.etat === "connecte" ? session.session.access_token : null,
      seDeconnecter,
    }),
    [session, seDeconnecter],
  );

  return (
    <ContexteSession.Provider value={valeur}>
      {children}
    </ContexteSession.Provider>
  );
}

export function useSession() {
  return useContext(ContexteSession);
}

/** L'identifiant de l'utilisateur, ou `null`.
 *
 * ⚠️ À n'employer que pour AFFICHER. Il ne doit jamais servir à décider d'un
 * droit : c'est le jeton vérifié côté serveur, et RLS, qui font autorité.
 * Un `if (userId === ...)` dans le navigateur est une suggestion polie. */
export function useIdentifiant(): string | null {
  const { session } = useSession();
  return session.etat === "connecte" ? session.session.user.id : null;
}
