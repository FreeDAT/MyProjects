-- Couche de préparation : données brutes → contrats propres → table de tarification.
-- {seuil} est remplacé par le seuil d'écrêtement des sinistres graves (en euros).

CREATE OR REPLACE TABLE stg_sinistres AS
SELECT CAST(IDpol AS BIGINT) AS id_contrat, CAST(ClaimAmount AS DOUBLE) AS montant
FROM raw_sinistres;

CREATE OR REPLACE TABLE stg_contrats AS
SELECT CAST(IDpol AS BIGINT)        AS id_contrat,
       CAST(ClaimNb AS INTEGER)     AS nb_declare,
       CAST(Exposure AS DOUBLE)     AS exposition_brute,
       LEAST(Exposure, 1.0)         AS exposition,          -- une police couvre au plus un an
       VehPower                     AS puissance,
       VehAge                       AS age_vehicule,
       DrivAge                      AS age_conducteur,
       BonusMalus                   AS bonus_malus,
       CAST(VehBrand AS VARCHAR)    AS marque,
       CAST(VehGas AS VARCHAR)      AS carburant,
       CAST(Area AS VARCHAR)        AS zone,
       Density                      AS densite,
       CAST(Region AS VARCHAR)      AS region
FROM raw_contrats;

CREATE OR REPLACE TABLE mart_contrats AS
WITH s AS (
    SELECT id_contrat,
           COUNT(*)                     AS nb_sinistres,
           SUM(montant)                 AS cout_brut,
           SUM(LEAST(montant, {seuil})) AS cout_ecrete
    FROM stg_sinistres
    GROUP BY id_contrat
)
SELECT c.*,
       COALESCE(s.nb_sinistres, 0)              AS nb_sinistres,
       LEAST(COALESCE(s.nb_sinistres, 0), 4)    AS nb_modele,      -- au-delà de 4 sinistres dans l'année : erreurs probables
       COALESCE(s.cout_brut, 0)                 AS cout_brut,
       COALESCE(s.cout_ecrete, 0)               AS cout_ecrete
FROM stg_contrats c
LEFT JOIN s USING (id_contrat);
