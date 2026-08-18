/**
 * Ce qu'un agent RAPPORTE — la forme du journal, et rien d'autre.
 *
 * Ce fichier ne contient aucun rendu, et c'est délibéré : la salle, la scène
 * 3D et le flux abstrait lisent tous le même journal. Tant que le type vivait
 * dans un composant de rendu, importer « la forme des données » obligeait à
 * importer le rendu avec — et supprimer un visage aurait cassé les deux
 * autres. Le type est la seule chose qu'ils partagent, il est donc seul ici.
 *
 * Les champs viennent de `agents_run_progress.json`, écrit par
 * `backend/agents/progress.py` pendant l'exécution.
 */

/**
 * `non_atteint` : la course s'est arrêtée AVANT cet agent, il n'aura pas lieu.
 *
 * Distinct de `en_attente`, et la distinction se voit à l'écran. Sur une
 * course finie, « en attente » se lit « il va démarrer » : onze agents dans
 * cette posture donnaient l'impression d'une vue en direct gelée — c'est
 * exactement le retour « la carte des agents ne fonctionne pas ».
 */
export type EtatAgent =
  | "en_attente"
  | "en_cours"
  | "termine"
  | "echec"
  | "non_atteint";

export type AgentEnDirect = {
  nom: string;
  role: string;
  libelle: string;
  etat: EtatAgent;
  debut: number | null;
  fin: number | null;
  detail: string | null;
  echantillons: number | null;
  vue_pct: number | null;
  dispersion_pct: number | null;
  message: string | null;
};
