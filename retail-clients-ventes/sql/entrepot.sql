-- Entrepôt en étoile construit à partir des lignes de ticket (DuckDB).

CREATE OR REPLACE TABLE dim_client AS
SELECT client_id,
       CASE WHEN age BETWEEN 14 AND 100 THEN age END                AS age,
       gender                                                         AS genre,
       CAST(first_issue_date AS DATE)                                 AS date_carte,
       CAST(first_redeem_date AS DATE)                                AS date_premiere_utilisation_points
FROM raw_clients;

-- 28 identifiants de ticket sont partagés par deux clients : collisions d'identifiants, tickets écartés
CREATE OR REPLACE TABLE tickets_ambigus AS
SELECT transaction_id FROM raw_lignes GROUP BY 1 HAVING COUNT(DISTINCT client_id) > 1 OR COUNT(DISTINCT store_id) > 1;

CREATE OR REPLACE TABLE fait_transactions AS
SELECT transaction_id,
       ANY_VALUE(client_id)                                           AS client_id,
       ANY_VALUE(store_id)                                            AS magasin_id,
       MIN(transaction_datetime)                                      AS horodatage,
       CAST(MIN(transaction_datetime) AS DATE)                        AS jour,
       MAX(purchase_sum)                                              AS montant,
       COUNT(*)                                                       AS lignes,
       COUNT(DISTINCT product_id)                                     AS produits,
       SUM(trn_sum_from_iss)                                          AS montant_lignes,
       MAX(regular_points_received + express_points_received)         AS points_gagnes,
       MAX(-(regular_points_spent + express_points_spent))            AS points_depenses,
       MAX(express_points_received)                                   AS points_promo
FROM raw_lignes
WHERE transaction_id NOT IN (SELECT transaction_id FROM tickets_ambigus)
GROUP BY transaction_id;

CREATE OR REPLACE TABLE dim_magasin AS
SELECT magasin_id, COUNT(*) AS transactions, SUM(montant) AS chiffre_affaires, COUNT(DISTINCT client_id) AS clients,
       MIN(jour) AS premier_jour, MAX(jour) AS dernier_jour
FROM fait_transactions GROUP BY magasin_id;

CREATE OR REPLACE TABLE fait_ventes_jour AS
SELECT magasin_id, jour, COUNT(*) AS transactions, SUM(montant) AS chiffre_affaires
FROM fait_transactions GROUP BY magasin_id, jour;
