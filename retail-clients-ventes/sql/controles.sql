-- name: lignes sans client, ticket, magasin ou date
SELECT COUNT(*) FROM raw_lignes WHERE client_id IS NULL OR transaction_id IS NULL OR store_id IS NULL OR transaction_datetime IS NULL;
-- name: tickets gardés avec plusieurs montants totaux
SELECT COUNT(*) FROM (SELECT transaction_id FROM raw_lignes WHERE transaction_id NOT IN (SELECT transaction_id FROM tickets_ambigus) GROUP BY 1 HAVING COUNT(DISTINCT purchase_sum) > 1);
-- name: tickets rattachés à plusieurs clients ou magasins (écartés)
SELECT COUNT(*) FROM (SELECT transaction_id FROM raw_lignes GROUP BY 1 HAVING COUNT(DISTINCT client_id) > 1 OR COUNT(DISTINCT store_id) > 1);
-- name: montants de ticket négatifs ou nuls
SELECT COUNT(*) FROM fait_transactions WHERE montant <= 0;
-- name: clients des tickets absents du référentiel
SELECT COUNT(DISTINCT t.client_id) FROM fait_transactions t LEFT JOIN dim_client c USING (client_id) WHERE c.client_id IS NULL;
-- name: âges hors de 14 à 100 ans (mis à vide)
SELECT COUNT(*) FROM raw_clients WHERE age NOT BETWEEN 14 AND 100;
-- name: tickets dont la somme des lignes s'écarte de plus de 5 % du total
SELECT COUNT(*) FROM fait_transactions WHERE ABS(montant_lignes - montant) > 0.05 * montant;
