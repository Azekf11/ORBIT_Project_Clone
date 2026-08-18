import type { Metadata } from "next";
import { VueAI } from "@/components/produit/vue-ai";
import { PRODUIT } from "@/lib/identite";

export const metadata: Metadata = {
  title: `AI · ${PRODUIT.nom}`,
  description:
    "LLM agents produce numeric market views under code-enforced bounds; Black-Litterman turns them into weights. Includes the optional live agent demonstration.",
};

export default function PageAI() {
  return <VueAI />;
}
