/**
 * Les profils de risque et les horizons, déclarés UNE fois.
 *
 * Ces deux tables vivaient dans l'atelier de recommandation. Le compte a
 * désormais besoin des mêmes — pour que l'utilisateur choisisse son profil et
 * son horizon PAR DÉFAUT — et deux listes qui nomment les mêmes identifiants
 * finiraient par les nommer différemment : « Balanced » d'un côté, « Moderate »
 * de l'autre, pour la même valeur envoyée au serveur. Le lecteur remarque ce
 * genre de contradiction avant nous.
 *
 * ⚠️ `valeur` est l'IDENTIFIANT que l'API attend (`risk_guard.PROFILS` côté
 * Python), jamais une étiquette : seul `libelle` est traduit. Traduire la clé
 * enverrait « conservative » sur le réseau et reviendrait en 400.
 *
 * ⚠️ Ce fichier ne porte AUCUNE borne chiffrée. Les plafonds par actif, le
 * plancher du refuge et le nombre effectif d'actifs viennent de
 * `GET /api/profiles`, servis depuis le moteur. Les recopier ici garantirait
 * la divergence au premier ajustement du garde-fou — la règle est déjà écrite
 * dans l'atelier, et elle vaut pour ce fichier-ci en premier.
 */

export const PROFILS = [
  {
    valeur: "prudent",
    libelle: "Conservative",
    detail: "bounded volatility, floor on the safe haven",
  },
  {
    valeur: "modere",
    libelle: "Balanced",
    detail: "the default middle ground",
  },
  {
    valeur: "offensif",
    libelle: "Aggressive",
    detail: "wide bounds, drawdown accepted",
  },
];

/**
 * Trois horizons, pas une glissière.
 *
 * L'horizon ne change PAS la répartition — il chiffre le coût de friction
 * cumulé sur la durée de détention, et l'écran le dit. Une glissière au jour
 * près suggérerait une précision que le calcul n'a pas.
 */
export const HORIZONS = [
  { valeur: 90, libelle: "90 days" },
  { valeur: 180, libelle: "180 days" },
  { valeur: 365, libelle: "1 year" },
];

/** Le libellé d'un profil, ou son identifiant si le moteur en ajoute un que
 *  le front ne connaît pas encore. Montrer `modere` brut est moins bon qu'un
 *  libellé — mais très supérieur à ne rien montrer, ou à inventer un nom. */
export function libelleProfil(valeur: string): string {
  return PROFILS.find((p) => p.valeur === valeur)?.libelle ?? valeur;
}
