import type { Metadata } from "next";
import { VueDashboard } from "@/components/produit/vue-dashboard";
import { PRODUIT } from "@/lib/identite";

export const metadata: Metadata = {
  title: `Overview · ${PRODUIT.nom}`,
  description:
    "Today's market, the model's current views and their age, and the portfolio Black-Litterman would hold with them.",
};

export default function PageDashboard() {
  return <VueDashboard />;
}
