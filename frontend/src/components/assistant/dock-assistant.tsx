"use client";

/**
 * L'assistant — un panneau, pas une page.
 *
 * **Pourquoi il flotte au lieu d'avoir sa route.** Une page « /assistant »
 * aurait obligé le visiteur à QUITTER l'écran dont il veut parler, et
 * l'assistant à deviner de quoi il parlait. Ici il recouvre la page courante
 * et reçoit ce qu'elle affiche (`usePortefeuilleAffiche`) : la question
 * « pourquoi cette allocation ? » porte sur les poids qui sont juste
 * derrière, pas sur une version relue en base.
 *
 * ⚠️ **Ce qu'il ne peut pas faire, et l'écran le dit.** Aucun chiffre
 * n'arrive du modèle : tous ceux qu'ORBIT montre sont calculés par le moteur.
 * L'avertissement vient du SERVEUR (`/backend/assistant`), pas d'une chaîne
 * écrite ici — le jour où il cesserait d'être vrai, il doit changer au même
 * endroit que le code qui le rend vrai.
 *
 * ⚠️ **Une panne ne rend jamais une bulle vide.** Un message d'assistant vide
 * se lit « il n'a rien à dire » ; les échecs sortent donc dans un canal
 * distinct, avec leur cause et, sur un 429, le délai que le serveur donne.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useSession } from "@/components/compte/session";
import { chargerProfil } from "@/components/compte/preferences";
import {
  chargerContratAssistant,
  demanderAssistant,
  ErreurAssistant,
  lireQuotaAssistant,
  type ContratAssistant,
} from "@/lib/assistant";
import { comptesDisponibles, preferencesVides } from "@/lib/supabase";
import type { Preferences } from "@/lib/supabase";
import { PRODUIT } from "@/lib/identite";
import { OrbitLoader } from "@/components/ui/orbit-loader";
import { cn, enDuree } from "@/lib/utils";
import { usePortefeuilleAffiche } from "./contexte-portefeuille";

type Message = { role: "moi" | "orbit"; texte: string };

/** Trois entrées, et la troisième est délibérée : elle fait dire au produit
 *  ce qu'il ne fait PAS. C'est la question qu'un visiteur n'ose pas poser et
 *  dont la réponse décide s'il peut faire confiance au reste.
 *
 *  ⚠️ **Aucune ne doit répéter « Why this allocation? »**, qui est déjà un
 *  bouton de la page — et dont la réponse vient du SERVEUR, pas d'un modèle.
 *  Deux contrôles au même libellé, dont l'un explique par un texte calculé et
 *  l'autre par du texte engendré, apprennent au lecteur à ne plus faire la
 *  différence — exactement ce que ce produit doit lui apprendre à faire.
 *  Trouvé par le parcours, qui butait sur deux boutons homonymes. */
const AMORCES = [
  "What do these weights actually mean for me?",
  "What does Black-Litterman do here?",
  "Can ORBIT buy these assets for me?",
] as const;

export function DockAssistant() {
  const pathname = usePathname();
  const { session, jeton } = useSession();
  const portefeuille = usePortefeuilleAffiche();

  const [contrat, setContrat] = useState<ContratAssistant | null>(null);
  const [ouvert, setOuvert] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  /**
   * Ce qu'il reste, tel que le SERVEUR l'a compté à la dernière réponse.
   *
   * ⚠️ Jamais décrémenté ici. Un compteur client repart à zéro au
   * rechargement, dans un second onglet, après une déconnexion ou d'un
   * `localStorage.clear()` — il informerait donc faux exactement quand
   * quelqu'un cherche à le contourner. `null` = on n'a pas encore posé de
   * question : on affiche alors le plafond du contrat, qui est un fait.
   */
  const [restantes, setRestantes] = useState<number | null>(null);
  /** Dans combien de SECONDES le prochain crédit se libère — servi par le
   *  serveur, et seulement quand il n'en reste plus.
   *
   *  ⚠️ L'écran annonçait une remise à zéro le lendemain. C'était FAUX : la fenêtre est
   *  glissante sur 24 h, donc une cinquième question posée à 23 h ne se
   *  libère pas à minuit mais le surlendemain à 23 h. On ne publie pas une
   *  échéance que le serveur ne calcule pas — la même règle que « updated
   *  8 minutes ago », déjà refusée ailleurs dans ce produit. */
  const [liberation, setLiberation] = useState<number | null>(null);

  const champ = useRef<HTMLTextAreaElement | null>(null);
  const fil = useRef<HTMLDivElement | null>(null);

  const identifiant = session.etat === "connecte" ? session.session.user.id : null;

  useEffect(() => {
    if (!comptesDisponibles) return;
    let vivant = true;
    void chargerContratAssistant().then((c) => {
      if (vivant) setContrat(c);
    });
    return () => {
      vivant = false;
    };
  }, []);

  // ⚠️ **La conversation appartient à QUI l'a tenue.** Le panneau reste monté
  // d'un bout à l'autre de la session : sans cette remise à zéro, se
  // déconnecter puis laisser quelqu'un d'autre se connecter sur le même
  // onglet lui montrerait les échanges du précédent. Trouvé en relisant, pas
  // à l'écran — l'ordinateur partagé est le cas qu'on ne teste jamais.
  useEffect(() => {
    setMessages([]);
    setErreur(null);
  }, [identifiant]);

  // ⚠️ **Le compteur mentait au rechargement.** Le restant n'était rendu
  // qu'AVEC une réponse : après un F5, l'écran retombait sur « 5 questions /
  // day » alors que trois étaient déjà consommées. La RÈGLE, elle, n'a jamais
  // été contournable — `refus_ou_reservation` tourne côté serveur — mais
  // l'affichage trompait exactement qui cherchait à savoir où il en était.
  // Cette lecture ne réserve rien et n'appelle aucun modèle.
  useEffect(() => {
    if (!identifiant || !jeton) { setRestantes(null); setLiberation(null); return; }
    let vivant = true;
    void lireQuotaAssistant(jeton)
      .then((q) => {
        if (!vivant || !q) return;
        setRestantes(q.questions_restantes);
        setLiberation(q.prochaine_liberation_s);
      })
      // Un compteur illisible ne doit pas fermer le champ : on retombe sur
      // « on ne sait pas », et la règle serveur reste seule juge.
      .catch(() => {});
    return () => { vivant = false; };
  }, [identifiant, jeton]);

  // Les règles de l'utilisateur, chargées une fois qu'il est connu. Elles
  // enrichissent le contexte ; leur absence n'empêche rien, donc un échec ne
  // produit aucun message — il n'y aurait rien à corriger pour le lecteur.
  useEffect(() => {
    if (!identifiant) {
      setPrefs(null);
      return;
    }
    let vivant = true;
    void chargerProfil(identifiant)
      .then((profil) => {
        if (vivant) setPrefs(profil.contraintes);
      })
      .catch(() => {});
    return () => {
      vivant = false;
    };
  }, [identifiant]);

  // Échap ferme : c'est la sortie que tout le monde essaie en premier sur un
  // panneau qui recouvre la page.
  useEffect(() => {
    if (!ouvert) return;
    const surTouche = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOuvert(false);
    };
    window.addEventListener("keydown", surTouche);
    return () => window.removeEventListener("keydown", surTouche);
  }, [ouvert]);

  useEffect(() => {
    if (ouvert) champ.current?.focus();
  }, [ouvert]);

  // Le fil suit la dernière réponse : sans ça, une réponse de quatre lignes
  // arrive HORS de la vue et l'écran a l'air de n'avoir rien fait.
  useEffect(() => {
    fil.current?.scrollTo({ top: fil.current.scrollHeight });
  }, [messages, enCours, erreur]);

  const envoyer = useCallback(
    async (texte: string) => {
      const propre = texte.trim();
      if (!propre || enCours || !jeton) return;
      setMessages((liste) => [...liste, { role: "moi", texte: propre }]);
      setQuestion("");
      setErreur(null);
      setEnCours(true);
      try {
        const reponse = await demanderAssistant(propre, jeton, {
          portefeuille: portefeuille ?? undefined,
          // Un objet vide et l'absence donnent le même résultat côté moteur
          // (prouvé) ; n'envoyer que ce qui existe garde les requêtes lisibles.
          preferences: prefs && !preferencesVides(prefs) ? prefs : undefined,
        });
        setMessages((liste) => [...liste, { role: "orbit", texte: reponse.reponse }]);
        // Le compte suit la réponse : il ne bouge donc QUE sur un succès.
        // Une question refusée ou une panne de modèle n'entament rien — le
        // serveur rembourse le crédit, et l'écran ne doit pas prétendre le
        // contraire.
        setRestantes(reponse.questions_restantes);
      } catch (cause) {
        const e = cause as ErreurAssistant;
        setErreur(
          e.reessayerDans
            ? `${e.message} (retry in ${e.reessayerDans}s)`
            : e.message,
        );
      } finally {
        setEnCours(false);
      }
    },
    [enCours, jeton, portefeuille, prefs],
  );

  // Rien à montrer : pas de comptes sur ce déploiement, pas de contrat, ou un
  // assistant fermé/non configuré. Une porte qui ne mène nulle part est pire
  // que pas de porte.
  if (!comptesDisponibles || !contrat?.actif || !contrat.configure) return null;
  // Le récit garde son immersion plein écran, comme pour la navigation.
  if (pathname === "/research") return null;
  // Pendant que la session se relit, on ne montre rien : le bouton
  // apparaîtrait puis changerait de sens sous le curseur.
  if (session.etat === "chargement") return null;

  return (
    <>
      <button
        type="button"
        onClick={() => setOuvert((v) => !v)}
        aria-expanded={ouvert}
        aria-controls="panneau-assistant"
        className={cn(
          "fixed bottom-5 right-5 z-40 min-h-11 rounded-full border border-white/15",
          "bg-black/80 px-4 py-2.5 font-mono text-[10.5px] uppercase tracking-[0.16em]",
          "text-neutral-300 backdrop-blur-md transition-colors",
          "hover:border-quant-cyan/50 hover:text-white",
          "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60",
          ouvert && "border-quant-cyan/50 text-white",
        )}
      >
        {/* ⚠️ Le libellé ne change PAS avec l'état — l'état vit dans
            `aria-expanded`, et la fermeture a son propre bouton dans
            l'en-tête. Une première version affichait « close » une fois
            ouvert : un contrôle dont le NOM ACCESSIBLE change est
            introuvable pour qui le cherche par son nom, à la voix comme au
            script (mesuré : le parcours ne retrouvait plus le bouton après
            l'avoir cliqué). */}
        {`ask ${PRODUIT.nom.toLowerCase()}`}
      </button>

      {ouvert && (
        <section
          id="panneau-assistant"
          aria-label={`${PRODUIT.nom} assistant`}
          className={cn(
            "fixed bottom-20 right-0 z-40 flex w-full flex-col sm:right-5 sm:w-[420px]",
            "max-h-[min(70vh,560px)] border-y border-white/[0.10] bg-black/92",
            "backdrop-blur-xl sm:rounded-lg sm:border-x",
          )}
        >
          <header className="filet-bas px-5 py-3.5">
            <div className="flex items-start justify-between gap-4">
              <p className="surtitre text-neutral-600">Assistant</p>
              <button
                type="button"
                onClick={() => setOuvert(false)}
                aria-label="Close the assistant"
                className="-mr-2 -mt-2 min-h-11 px-2 font-mono text-[12px] text-neutral-500 transition-colors hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
              >
                ×
              </button>
            </div>
            {/* ⚠️ La seconde phrase vient du SERVEUR (`contrat.avertissement`)
                et n'est pas réécrite ici. Elle affirme que les chiffres ne
                viennent pas du modèle : c'est une propriété du code, pas une
                formule d'interface, et deux versions divergeraient au premier
                ajustement. La première phrase, elle, décrit le panneau. */}
            <p className="mt-1.5 text-[12.5px] leading-relaxed text-neutral-400">
              It explains what you see, and it cannot change anything.{" "}
              {contrat.avertissement}
            </p>
          </header>

          <div ref={fil} className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
            {session.etat === "anonyme" ? (
              <div className="space-y-3">
                <p className="text-[13px] leading-relaxed text-neutral-400">
                  The assistant answers about <em>your</em> portfolio and
                  <em> your</em> rules, so it needs an account. Everything else
                  in {PRODUIT.nom} stays open without one.
                </p>
                <Link
                  href="/account"
                  onClick={() => setOuvert(false)}
                  className="inline-block min-h-11 pt-2.5 font-mono text-[10.5px] uppercase tracking-[0.14em] text-quant-cyan transition-colors hover:text-white"
                >
                  sign in or create an account →
                </Link>
              </div>
            ) : (
              <>
                {messages.length === 0 && (
                  <div className="space-y-3">
                    <p className="text-[12.5px] text-neutral-500">
                      {portefeuille
                        ? "It can see the portfolio on screen. Try:"
                        : "No portfolio on this screen — it can still explain how ORBIT works. Try:"}
                    </p>
                    <ul className="space-y-2">
                      {AMORCES.map((amorce) => (
                        <li key={amorce}>
                          <button
                            type="button"
                            onClick={() => void envoyer(amorce)}
                            className="min-h-11 text-left text-[13px] leading-relaxed text-neutral-300 underline decoration-white/25 underline-offset-4 transition-colors hover:text-white hover:decoration-quant-cyan focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-quant-cyan/60"
                          >
                            {amorce}
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {messages.map((message, i) => (
                  <div key={i} className={cn(message.role === "moi" && "text-right")}>
                    <p className="surtitre text-[9.5px] text-neutral-600">
                      {message.role === "moi" ? "You" : PRODUIT.nom}
                    </p>
                    <p
                      className={cn(
                        "mt-1.5 whitespace-pre-wrap text-[13.5px] leading-relaxed",
                        message.role === "moi" ? "text-neutral-400" : "text-white",
                      )}
                    >
                      {message.texte}
                    </p>
                  </div>
                ))}

                {/* `aria-live` : sans lui, une réponse qui arrive après coup
                    n'est jamais annoncée à un lecteur d'écran — la personne
                    resterait sur « thinking… » sans savoir que c'est fini. */}
                <div aria-live="polite" className="space-y-4">
                  {enCours && <OrbitLoader size="sm" texte="thinking…" />}
                  {erreur && (
                    <p className="filet pt-3 text-[12.5px] leading-relaxed text-quant-down/90">
                      {erreur}
                    </p>
                  )}
                </div>
              </>
            )}
          </div>

          {session.etat === "connecte" && (
            <div className="filet px-5 py-3.5">
              <label htmlFor="question-assistant" className="sr-only">
                Your question
              </label>
              <textarea
                id="question-assistant"
                ref={champ}
                rows={2}
                value={question}
                maxLength={contrat.longueur_max_question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  // Entrée envoie, Maj+Entrée passe à la ligne : la
                  // convention de tous les chats, et l'inverse surprend.
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void envoyer(question);
                  }
                }}
                disabled={restantes === 0}
                placeholder={restantes === 0 ? "Daily limit reached" : "Ask about this screen…"}
                className="w-full resize-none bg-transparent text-[13.5px] leading-relaxed text-white placeholder:text-neutral-600 focus:outline-none"
              />
              <div className="mt-2 flex items-center justify-between gap-4">
                <p
                  aria-live="polite"
                  className={cn(
                    "font-mono text-[10px] uppercase tracking-[0.14em]",
                    restantes === 0 ? "text-amber-300/80" : "text-neutral-600",
                  )}
                >
                  {restantes === null
                    ? `${contrat.messages_par_utilisateur} questions / day`
                    : restantes === 0
                    ? `daily limit reached${
                        liberation ? ` — one frees up in ${enDuree(liberation)}` : ""
                      }`
                    : `${contrat.messages_par_utilisateur - restantes} of ${
                        contrat.messages_par_utilisateur
                      } used today · ${restantes} remaining`}
                </p>
                <button
                  type="button"
                  onClick={() => void envoyer(question)}
                  disabled={enCours || !question.trim() || restantes === 0}
                  className="min-h-11 font-mono text-[10.5px] uppercase tracking-[0.14em] text-quant-cyan transition-colors hover:text-white disabled:text-neutral-700 disabled:hover:text-neutral-700"
                >
                  {enCours ? "sending…" : "send →"}
                </button>
              </div>
            </div>
          )}
        </section>
      )}
    </>
  );
}
