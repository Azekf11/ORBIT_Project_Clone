"use client";

/**
 * L'espace personnel : préférences et portefeuilles sauvegardés.
 *
 * Les quatre états sont distincts et rendus séparément — chargement, comptes
 * indisponibles, anonyme, connecté. Les confondre produit soit un formulaire
 * qui clignote devant quelqu'un de connecté, soit un écran vide sous un titre.
 */

import { useCallback, useEffect, useState } from "react";

import { OrbitLoader } from "@/components/ui/orbit-loader";
// ⚠️ `PROFIL_VIDE` n'est PLUS importé ici, et c'est le cœur du correctif :
// cet écran ne doit jamais tenir un profil par défaut. Il reste employé par
// `profilDepuis`, où il a un sens — « aucune ligne en base encore », un fait,
// et non un état d'ignorance.
import { comptesDisponibles } from "@/lib/supabase";
import type { PortefeuilleSauvegarde, Profil } from "@/lib/supabase";
import { Authentification } from "./authentification";
import { DefiMfa, useNiveauMfa } from "./defi-mfa";
import { Securite } from "./securite";
import { SuppressionCompte } from "./suppression-compte";
import { Historique, chargerPortefeuilles, supprimerPortefeuille } from "./historique";
import { Identite } from "./identite";
import { Preferences as EcranPreferences, chargerProfil, enregistrerProfil } from "./preferences";
import { useSession } from "./session";

export function VueCompte() {
  const { session, seDeconnecter } = useSession();
  const mfa = useNiveauMfa();
  /**
   * UN seul état pour les quatre colonnes du profil : le nom, les deux
   * défauts et les contraintes. Deux états séparés se seraient écrasés l'un
   * l'autre au premier `upsert`, qui écrit la ligne entière.
   *
   * ## ⚠️ `null` tant qu'on n'a pas LU — et c'était une PERTE DE DONNÉES
   *
   * Cet état partait des valeurs par défaut. Si la lecture échouait — un
   * hoquet réseau, une seconde d'indisponibilité — l'écran affichait un
   * bandeau d'erreur… **au-dessus d'un formulaire entièrement modifiable,
   * rempli avec les défauts.** Le premier clic sur « save » faisait alors un
   * `upsert` des QUATRE colonnes : nom d'affichage, profil de risque,
   * horizon et contraintes de l'utilisateur remplacés par des valeurs qu'il
   * n'a jamais choisies, et sans retour en arrière possible.
   *
   * Le chemin était d'autant plus atteignable que les deux lectures
   * partageaient un `Promise.all` : une panne sur la LISTE DES
   * PORTEFEUILLES suffisait à laisser le profil aux défauts, alors même que
   * le profil avait été lu correctement.
   *
   * `Profil | null` rend la faute IMPOSSIBLE À ÉCRIRE plutôt que
   * déconseillée : il n'y a rien à enregistrer tant qu'on n'a rien lu, et le
   * compilateur le dit. Une garde `if (!charge) return` dans le gestionnaire
   * aurait marché aussi — jusqu'à ce que quelqu'un ajoute un second bouton.
   */
  const [profil, setProfil] = useState<Profil | null>(null);
  /**
   * « On n'a pas encore lu » et « on n'a PAS PU lire » sont deux choses.
   *
   * Sans cette distinction, une panne définitive laisse un chargeur qui
   * tourne pour toujours — le symétrique exact du défaut qu'on vient de
   * fermer : l'écran affirmerait « ça arrive » là où rien n'arrivera. Le
   * dépôt a déjà payé cette confusion sur la salle des agents, qui NIAIT une
   * course pendant le réveil de l'instance.
   */
  const [echecProfil, setEchecProfil] = useState(false);
  const [portefeuilles, setPortefeuilles] = useState<PortefeuilleSauvegarde[] | null>(null);
  /**
   * ⚠️ La MÊME distinction pour la liste, et elle avait deux défauts
   * successifs.
   *
   * D'abord le `catch` posait `setPortefeuilles([])` : une panne de lecture
   * rendait donc l'écran VIDE — « Nothing saved yet », suivi d'une invitation
   * à en créer un — devant quelqu'un dont les portefeuilles existent
   * parfaitement. Puis, en corrigeant, laisser `null` a produit l'inverse :
   * un chargeur éternel sur une panne définitive.
   *
   * Les trois états sont donc nommés. « Aucun portefeuille » est un FAIT
   * qu'on a le droit d'affirmer ; « on n'a pas pu lire » n'en est pas un.
   */
  const [echecPortefeuilles, setEchecPortefeuilles] = useState(false);
  const [enregistrement, setEnregistrement] = useState<"repos" | "en_cours" | "enregistre">("repos");
  const [erreur, setErreur] = useState<string | null>(null);

  const identifiant = session.etat === "connecte" ? session.session.user.id : null;

  useEffect(() => {
    if (!identifiant) return;
    let vivant = true;
    setErreur(null);
    void (async () => {
      // ⚠️ `allSettled` et non `all` : les deux lectures sont INDÉPENDANTES,
      // et les lier faisait qu'une panne sur la liste des portefeuilles
      // laissait le profil non chargé — donc, avant le passage à `null`,
      // écrasable par les défauts. Deux échecs distincts méritent deux
      // verdicts distincts.
      const [r1, r2] = await Promise.allSettled([
        chargerProfil(identifiant),
        chargerPortefeuilles(),
      ]);
      if (!vivant) return;
      if (r1.status === "fulfilled") setProfil(r1.value);
      setEchecProfil(r1.status === "rejected");
      // Une liste vide est un ÉTAT (« aucun portefeuille encore »), pas un
      // échec : en cas de panne on laisse `null`, et l'écran le distingue.
      if (r2.status === "fulfilled") setPortefeuilles(r2.value);
      setEchecPortefeuilles(r2.status === "rejected");
      if (r1.status === "rejected" || r2.status === "rejected") {
        // ⚠️ La cause est NOMMÉE, pas le symptôme : « failed to fetch » sur
        // un écran de compte envoie chercher au mauvais endroit. Et le
        // message dit ce qui est INTACT — sur un écran qui vient de refuser
        // d'afficher des préférences, « on n'a pas pu lire » se comprend
        // spontanément comme « elles sont perdues ».
        setErreur(
          r1.status === "rejected"
            ? "We couldn't load your preferences. Nothing has been changed — " +
              "reload the page to edit them."
            : "We couldn't load your saved portfolios. Reload to see them.",
        );
      }
    })();
    return () => { vivant = false; };
  }, [identifiant]);

  const enregistrer = useCallback(async () => {
    // ⚠️ On n'enregistre JAMAIS ce qu'on n'a pas lu. La garde est doublée par
    // le type (`Profil | null`) et par le rendu, qui ne monte pas les
    // éditeurs tant que la lecture n'a pas abouti — trois couches pour un
    // geste irréversible qui touche des données que l'utilisateur a saisies.
    if (!identifiant || !profil) return;
    setEnregistrement("en_cours");
    setErreur(null);
    try {
      await enregistrerProfil(identifiant, profil);
      setEnregistrement("enregistre");
      // Le « Saved ✓ » retombe : laissé en place, il ferait croire que toute
      // modification ultérieure est déjà enregistrée.
      setTimeout(() => setEnregistrement("repos"), 2500);
    } catch {
      setEnregistrement("repos");
      setErreur("Your preferences could not be saved. Try again in a moment.");
    }
  }, [identifiant, profil]);

  const supprimer = useCallback(async (id: string) => {
    try {
      await supprimerPortefeuille(id);
      setPortefeuilles((liste) => (liste ?? []).filter((p) => p.id !== id));
    } catch {
      setErreur("That portfolio could not be deleted. Try again in a moment.");
    }
  }, []);

  if (!comptesDisponibles) {
    return (
      <div className="mx-auto max-w-[520px] py-24 text-center">
        <p className="surtitre text-neutral-600">Accounts</p>
        <p className="mt-4 text-[14px] leading-relaxed text-neutral-400">
          Accounts are not enabled on this deployment. Everything else in ORBIT
          works — the research, the markets, the backtest, and building a
          portfolio.
        </p>
      </div>
    );
  }

  if (session.etat === "chargement") {
    return (
      <div className="flex justify-center py-24">
        <OrbitLoader texte="checking your session…" />
      </div>
    );
  }

  if (session.etat === "anonyme") {
    return <div className="py-16"><Authentification /></div>;
  }

  // ⚠️ Le défi TOTP passe AVANT le contenu : une session AAL1 sur un compte
  // qui a un facteur n'a pas encore fini de se connecter. `null` = on ne
  // sait pas encore — on attend, on ne montre rien ; montrer le compte dans
  // le doute rendrait le défi décoratif.
  if (mfa.requis === null) {
    return (
      <div className="flex justify-center py-24">
        <OrbitLoader texte="checking your session…" />
      </div>
    );
  }
  if (mfa.requis) {
    return (
      <div className="py-16">
        <DefiMfa onEleve={mfa.reverifier} />
      </div>
    );
  }

  return (
    <div className="space-y-20">
      <header className="flex flex-wrap items-baseline justify-between gap-4">
        <p className="surtitre text-neutral-600">Your account</p>
        <button
          type="button"
          onClick={() => void seDeconnecter()}
          className="min-h-11 font-mono text-[10.5px] uppercase tracking-[0.14em] text-neutral-500 transition-colors hover:text-white"
        >
          sign out
        </button>
      </header>

      {erreur && (
        <p className="filet pt-4 font-mono text-[12px] text-quant-down/90">
          {erreur}
        </p>
      )}

      {/* ⚠️ Les éditeurs ne se montent QUE sur un profil réellement lu.
          Montés sur les défauts pendant une panne de lecture, ils
          présentaient à l'utilisateur des réglages qui ne sont pas les
          siens — et le premier « save » les rendait vrais en base. Un
          formulaire modifiable est une INVITATION : l'afficher au-dessus
          d'un bandeau d'erreur ne suffit pas à en faire un avertissement. */}
      {profil === null ? (
        echecProfil ? (
          <section className="filet pt-5">
            <h2 className="surtitre text-neutral-600">Your preferences</h2>
            <p className="mesure mt-4 text-[13.5px] leading-relaxed text-neutral-400">
              We could not read your preferences, so they are not shown here —
              and nothing has been changed. They are exactly as you left them.
              Reload the page to edit them.
            </p>
          </section>
        ) : (
          <div className="py-4">
            <OrbitLoader size="sm" texte="loading your preferences…" />
          </div>
        )
      ) : (
        <>
          <Identite
            courriel={session.session.user.email ?? ""}
            valeur={profil}
            onChange={setProfil}
            onEnregistrer={() => void enregistrer()}
            enregistrement={enregistrement}
          />

          <EcranPreferences
            valeur={profil.contraintes}
            onChange={(contraintes) =>
              setProfil((p) => (p === null ? p : { ...p, contraintes }))
            }
            onEnregistrer={() => void enregistrer()}
            enregistrement={enregistrement}
            erreur={null}
          />
        </>
      )}

      {portefeuilles === null ? (
        echecPortefeuilles ? (
          <section className="filet pt-5">
            <h2 className="surtitre text-neutral-600">Your portfolios</h2>
            <p className="mesure mt-4 text-[13.5px] leading-relaxed text-neutral-400">
              We could not read your saved portfolios. They are still there —
              this is a reading problem, not a loss. Reload the page to see
              them.
            </p>
          </section>
        ) : (
          <OrbitLoader size="sm" texte="loading your portfolios…" />
        )
      ) : (
        <Historique
          portefeuilles={portefeuilles}
          onSupprimer={(id) => void supprimer(id)}
        />
      )}

      <Securite />

      {/* ⚠️ Tout en bas, et jamais à côté d'une action ordinaire :
          un bouton de suppression voisin d'un bouton « save » finit
          par être cliqué par erreur. */}
      <SuppressionCompte />
    </div>
  );
}
