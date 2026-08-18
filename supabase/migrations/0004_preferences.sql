-- Les préférences de contraintes de l'utilisateur.
--
-- **Une colonne, pas une table.** Une préférence est un ATTRIBUT du profil,
-- pas une entité : elle n'a pas de cycle de vie propre, on ne la requête
-- jamais indépendamment de son propriétaire, et il y en a exactement une par
-- personne. Une table `user_preferences` imposerait une jointure à chaque
-- chargement d'écran pour zéro gain de requêtabilité — c'est la raison déjà
-- écrite dans `database-design.md`, appliquée.
--
-- **Du JSONB, parce qu'on le relit en BLOC.** On ne filtre jamais « tous les
-- utilisateurs qui excluent USDT » ; on charge les préférences d'UNE personne
-- pour les envoyer au moteur. C'est exactement le côté « relu en bloc » de la
-- règle de partage du projet.
--
-- ⚠️ **Ce sont des préférences PAR DÉFAUT, pas la vérité d'un portefeuille.**
-- Les contraintes qui ont réellement produit une allocation sont figées dans
-- `portfolio_versions.constraints`, immuables avec elle. Si l'utilisateur
-- change d'avis demain, ses portefeuilles d'hier gardent les leurs — sinon
-- « ce portefeuille a été généré avec ces préférences » deviendrait faux
-- rétroactivement, et c'est tout l'argument de la reproductibilité qui
-- tomberait.

ALTER TABLE public.profiles
  ADD COLUMN IF NOT EXISTS default_constraints jsonb NOT NULL DEFAULT '{}'::jsonb;

-- La forme est bornée par la BASE, pas seulement par le client : un objet,
-- jamais un tableau ni un scalaire. La sémantique (une part est entre 0 et 1,
-- un actif inconnu est refusé, un minimum ne dépasse pas un maximum) reste
-- dans `backend/contraintes.py` — deux endroits qui valident la même règle
-- finissent par diverger, et c'est le moteur qui doit avoir le dernier mot
-- puisque les quatre clients l'empruntent.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'preferences_sont_un_objet'
  ) THEN
    ALTER TABLE public.profiles
      ADD CONSTRAINT preferences_sont_un_objet
      CHECK (jsonb_typeof(default_constraints) = 'object');
  END IF;
END $$;

-- ⚠️ Borne de TAILLE, et elle n'est pas décorative : sans elle, un client
-- authentifié peut écrire un JSON de plusieurs mégaoctets dans SON profil et
-- transformer une table de préférences en espace de stockage gratuit. RLS
-- l'autorise — c'est bien sa ligne — donc c'est ici que la borne doit vivre.
-- 4 Ko laisse largement la place aux cinq actifs et à leurs bornes.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'preferences_sont_bornees'
  ) THEN
    ALTER TABLE public.profiles
      ADD CONSTRAINT preferences_sont_bornees
      CHECK (pg_column_size(default_constraints) <= 4096);
  END IF;
END $$;

COMMENT ON COLUMN public.profiles.default_constraints IS
  'Préférences PAR DÉFAUT (exclus, poids_min, poids_max). Les contraintes '
  'ayant réellement produit une allocation vivent dans portfolio_versions, '
  'immuables avec elle.';
