-- Le budget de l'assistant — un SECOND compteur, et c'est délibéré.
--
-- ⚠️ **Pourquoi ne pas réutiliser `reserver_creneau_demo`.** Les deux budgets
-- comptent des choses de nature différente : une exécution de la chaîne vaut
-- **20 appels de modèle et trois minutes**, un message d'assistant vaut **1
-- appel et deux secondes**. Les faire partager un compteur global rendrait le
-- plafond ininterprétable — six messages de chat fermeraient la démo pour la
-- journée, et un lancement de chaîne consommerait l'assistant de tout le
-- monde. Deux ressources, deux quotas, deux plafonds calibrés séparément.
--
-- Le PRIX de cette décision est assumé : le corps de la fonction ci-dessous
-- ressemble beaucoup à celui de la migration 0005. Une fonction générique
-- prenant le nom de la table exigerait du SQL dynamique dans un
-- `SECURITY DEFINER` — précisément l'endroit où l'on n'en veut pas. Le jour
-- où un troisième quota apparaît, c'est la table qui doit gagner une colonne
-- `ressource`, pas la fonction un paramètre de nom de table.
--
-- ⚠️ **Ce que ce budget protège, et le chiffre qui le calibre.** Le palier
-- gratuit Gemini donne **20 requêtes par jour ET PAR MODÈLE**. L'assistant
-- fait UN appel par message. Sans plafond, un script vide le quota du jour en
-- une minute — et, si `ASSISTANT_API_KEY` n'est pas posée, il le vide sur la
-- MÊME clé que la chaîne d'agents, donc il ferme aussi la démo publique.
-- C'est le même modèle de menace que `/api/agents/run`, avec un facteur 20 en
-- moins sur le coût unitaire et un facteur bien plus grand sur la facilité de
-- déclenchement : un message de chat ne demande aucun clic explicite.

CREATE TABLE IF NOT EXISTS public.assistant_calls (
  id          bigserial PRIMARY KEY,
  -- ⚠️ Une EMPREINTE, et cette fois le mot est tenu : le backend envoie un
  -- HMAC (`budget_partage.empreinte`), jamais l'identité en clair. Un vidage
  -- de cette table ne nomme donc personne, et elle ne peut pas se joindre à
  -- `profiles`. C'est un compteur, pas un journal d'usage.
  client_hash text NOT NULL,
  called_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS assistant_calls_fenetre
  ON public.assistant_calls (called_at DESC);
CREATE INDEX IF NOT EXISTS assistant_calls_par_client
  ON public.assistant_calls (client_hash, called_at DESC);

COMMENT ON TABLE public.assistant_calls IS
  'Budget de l''assistant, PARTAGÉ entre instances. Empreintes seulement, '
  'purgées au-delà de deux fenêtres.';

-- RLS activée SANS aucune politique : aucune ligne ne sort, quel que soit le
-- jeton. Le backend y accède par la clé de service, à qui RLS ne s'applique
-- pas — c'est la même séparation que `demo_runs` (migration 0001).
ALTER TABLE public.assistant_calls ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
  -- Et le DROIT est retiré en plus de la politique : sans ça PostgREST
  -- ANNONCE la table et ses colonnes dans le schéma exposé, et un « 200 avec
  -- un tableau vide » ferait croire à une lecture autorisée. Fermer la porte
  -- plutôt que compter sur le fait que personne n'a la clé — la leçon de la
  -- migration 0003, appliquée d'emblée cette fois.
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON public.assistant_calls FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE ALL ON public.assistant_calls FROM authenticated;
  END IF;
END $$;


CREATE OR REPLACE FUNCTION public.reserver_creneau_assistant(
  empreinte_client text,
  plafond_global integer,
  plafond_par_client integer,
  fenetre_s integer,
  attente_s integer
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  debut_fenetre timestamptz := now() - make_interval(secs => fenetre_s);
  total_global integer;
  total_client integer;
  dernier timestamptz;
  restant integer;
BEGIN
  -- Verrou CONSULTATIF, comme pour la démo : on compte des lignes, on n'en
  -- verrouille aucune. Sans lui, deux instances comptent le même état avant
  -- que l'autre n'insère, et le plafond de N en paie N+1. Clé DISTINCTE de
  -- celle du budget de la démo — les partager sérialiserait deux ressources
  -- indépendantes, donc un chat ferait attendre un lancement de chaîne.
  PERFORM pg_advisory_xact_lock(hashtext('orbit:budget-assistant'));

  DELETE FROM public.assistant_calls
   WHERE called_at < now() - make_interval(secs => fenetre_s * 2);

  -- Le budget GLOBAL d'abord : c'est la borne qu'aucune création de compte ne
  -- contourne, donc la seule qui protège réellement le quota du fournisseur.
  SELECT count(*) INTO total_global
    FROM public.assistant_calls WHERE called_at >= debut_fenetre;

  IF total_global >= plafond_global THEN
    SELECT extract(epoch FROM (min(called_at) + make_interval(secs => fenetre_s) - now()))::int + 1
      INTO restant FROM public.assistant_calls WHERE called_at >= debut_fenetre;
    RETURN jsonb_build_object(
      'refus', format(
        'The assistant has reached its daily budget (%s answers across all users). It runs on a free model tier shared with the agent chain, and opens again in about %s hour(s).',
        plafond_global, greatest(1, restant / 3600)),
      'retry_after', greatest(1, restant));
  END IF;

  SELECT count(*), max(called_at) INTO total_client, dernier
    FROM public.assistant_calls
   WHERE client_hash = empreinte_client AND called_at >= debut_fenetre;

  IF dernier IS NOT NULL
     AND dernier > now() - make_interval(secs => attente_s) THEN
    restant := extract(epoch FROM (dernier + make_interval(secs => attente_s) - now()))::int + 1;
    RETURN jsonb_build_object(
      'refus', format(
        'You just asked a question. Please wait %s second(s) before asking another.',
        greatest(1, restant)),
      'retry_after', greatest(1, restant));
  END IF;

  IF total_client >= plafond_par_client THEN
    SELECT extract(epoch FROM (min(called_at) + make_interval(secs => fenetre_s) - now()))::int + 1
      INTO restant FROM public.assistant_calls
     WHERE client_hash = empreinte_client AND called_at >= debut_fenetre;
    RETURN jsonb_build_object(
      'refus', format(
        'You have used your %s assistant questions for this %s-hour window. It opens again in about %s hour(s).',
        plafond_par_client, greatest(1, fenetre_s / 3600), greatest(1, restant / 3600)),
      'retry_after', greatest(1, restant));
  END IF;

  INSERT INTO public.assistant_calls (client_hash) VALUES (empreinte_client);
  RETURN jsonb_build_object('refus', NULL);
END $$;

COMMENT ON FUNCTION public.reserver_creneau_assistant IS
  'Vérifie ET réserve en UNE instruction. Sans atomicité, deux instances '
  'voient le même « il reste un message » et le quota du fournisseur saute.';

-- Le remboursement : un message dont le MODÈLE tombe n'a rien coûté au
-- fournisseur, et le décompter ferait payer à l'utilisateur une panne qui
-- n'est pas la sienne. Appelé dans le `except` de la route.
CREATE OR REPLACE FUNCTION public.annuler_creneau_assistant(empreinte_client text)
RETURNS void
LANGUAGE sql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  DELETE FROM public.assistant_calls
   WHERE id = (SELECT id FROM public.assistant_calls
                WHERE client_hash = empreinte_client
                ORDER BY called_at DESC LIMIT 1);
$$;

-- ⚠️ **`FROM PUBLIC` d'abord, et c'est LE point** — la leçon de la migration
-- 0005, payée une fois et pas deux. Postgres accorde `EXECUTE` à `PUBLIC` sur
-- toute fonction nouvellement créée : révoquer sur `anon` et `authenticated`
-- ne retire RIEN tant que `PUBLIC` le porte. Une fonction `SECURITY DEFINER`
-- ouverte au public est une porte dérobée vers ce qu'elle protège — ici, le
-- droit de consommer le budget de l'assistant sans passer par le backend, et
-- d'écrire dans une table fermée deux blocs plus haut.
REVOKE EXECUTE ON FUNCTION public.reserver_creneau_assistant(text, integer, integer, integer, integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION public.annuler_creneau_assistant(text) FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE EXECUTE ON FUNCTION public.reserver_creneau_assistant(text, integer, integer, integer, integer) FROM anon;
    REVOKE EXECUTE ON FUNCTION public.annuler_creneau_assistant(text) FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE EXECUTE ON FUNCTION public.reserver_creneau_assistant(text, integer, integer, integer, integer) FROM authenticated;
    REVOKE EXECUTE ON FUNCTION public.annuler_creneau_assistant(text) FROM authenticated;
  END IF;
  -- Le backend seul arbitre l'assistant, avec la clé de service.
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    GRANT EXECUTE ON FUNCTION public.reserver_creneau_assistant(text, integer, integer, integer, integer) TO service_role;
    GRANT EXECUTE ON FUNCTION public.annuler_creneau_assistant(text) TO service_role;
  END IF;
END $$;
