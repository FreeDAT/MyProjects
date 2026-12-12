-- Contrôles de qualité : chaque requête compte les lignes en anomalie (0 attendu).
-- name: identifiant de contrat unique
SELECT COUNT(*) - COUNT(DISTINCT id_contrat) FROM stg_contrats;
-- name: exposition strictement positive
SELECT COUNT(*) FROM stg_contrats WHERE exposition <= 0 OR exposition IS NULL;
-- name: sinistres rattachés à un contrat
SELECT COUNT(*) FROM stg_sinistres s LEFT JOIN stg_contrats c USING (id_contrat) WHERE c.id_contrat IS NULL;
-- name: montants de sinistre positifs
SELECT COUNT(*) FROM stg_sinistres WHERE montant <= 0 OR montant IS NULL;
-- name: nombre de sinistres déclaré = sinistres chiffrés
SELECT COUNT(*) FROM mart_contrats WHERE nb_declare <> nb_sinistres;
-- name: bonus-malus entre 50 et 350
SELECT COUNT(*) FROM stg_contrats WHERE bonus_malus NOT BETWEEN 50 AND 350;
-- name: conducteur majeur
SELECT COUNT(*) FROM stg_contrats WHERE age_conducteur < 18;
-- name: variables tarifaires renseignées
SELECT COUNT(*) FROM stg_contrats WHERE puissance IS NULL OR age_vehicule IS NULL OR age_conducteur IS NULL OR marque IS NULL OR carburant IS NULL OR zone IS NULL OR region IS NULL OR densite IS NULL;
