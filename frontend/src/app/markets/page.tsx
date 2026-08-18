import type { Metadata } from "next";
import { VueMarkets } from "@/components/produit/vue-markets";
import { PRODUIT } from "@/lib/identite";

export const metadata: Metadata = {
  title: `Markets · ${PRODUIT.nom}`,
  description:
    "Five crypto assets with real measured figures — price, 30-day movement, market cap, volatility, model view — and the exact estimation window as a chart.",
};

export default function PageMarkets() {
  return <VueMarkets />;
}
