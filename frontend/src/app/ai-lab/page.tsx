import type { Metadata } from "next";
import { VueAiLab } from "@/components/produit/vue-ai-lab";
import { PRODUIT } from "@/lib/identite";

export const metadata: Metadata = {
  title: `AI Lab · ${PRODUIT.nom}`,
  description:
    "The agent chain step by step: what each agent does, which steps are AI and which are deterministic code — including the one that decides the allocation.",
};

/**
 * `/ai-lab` — la chaîne EXPLIQUÉE, sans dépendre d'une exécution.
 *
 * Route statique et sans appel réseau, volontairement : `/ai` montre la chaîne
 * en train de tourner, ce qui suppose qu'on ait payé un lancement. Comprendre
 * le mécanisme ne doit pas coûter du quota, et ne doit pas être vide en
 * attendant.
 */
export default function PageAiLab() {
  return <VueAiLab />;
}
