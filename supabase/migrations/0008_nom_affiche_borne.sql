-- ─────────────────────────────────────────────────────────────────────────
-- 0008 — le nom affiché est BORNÉ, et par la base
-- ─────────────────────────────────────────────────────────────────────────
--
-- `profiles.display_name` existe depuis la migration 0001 et n'a jamais porté
-- de borne, parce que rien ne l'écrivait : aucune ligne du produit ne lisait
-- ni ne posait cette colonne. Elle est désormais éditable depuis l'écran du
-- compte, donc elle devient une surface d'écriture.
--
-- ⚠️ Le front la borne déjà à 60 caractères (`NOM_MAX`). Cela ne suffit pas :
-- l'écriture passe par PostgREST avec le jeton de l'utilisateur, et RLS
-- autorise très légitimement quelqu'un à écrire dans SON propre profil. Sans
-- borne côté base, un compte authentifié y écrit des mégaoctets — exactement
-- le raisonnement qui a donné les 4 Ko de `default_constraints` en 0004.
--
-- La borne est posée en CARACTÈRES et non en octets, contrairement à
-- `default_constraints` : ici c'est une longueur affichable qu'on limite, pas
-- un volume de stockage, et `char_length` compte les caractères Unicode —
-- un nom vietnamien ou accentué n'est donc pas pénalisé par son encodage.
--
-- Idempotente : ce dépôt rejoue ses migrations deux fois dans `verifier.sh`,
-- et une migration non idempotente casse tout redéploiement.

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'nom_affiche_borne'
  ) THEN
    ALTER TABLE public.profiles
      ADD CONSTRAINT nom_affiche_borne
      CHECK (display_name IS NULL OR char_length(display_name) <= 60);
  END IF;
END $$;

-- ⚠️ Une chaîne vide et NULL diraient tous deux « pas de nom », et chaque
-- lecteur devrait alors connaître les deux formes. Le front écrit NULL ; la
-- base l'impose, pour que ce soit vrai aussi des écritures qui ne passent
-- pas par lui.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'nom_affiche_jamais_vide'
  ) THEN
    ALTER TABLE public.profiles
      ADD CONSTRAINT nom_affiche_jamais_vide
      CHECK (display_name IS NULL OR btrim(display_name) <> '');
  END IF;
END $$;

COMMENT ON COLUMN public.profiles.display_name IS
  'Le nom que l''utilisateur choisit de voir. NULL = pas encore choisi ; '
  'l''écran retombe alors sur l''adresse, jamais sur un nom inventé.';
