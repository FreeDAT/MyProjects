-- Masques de colonnes et filtres de lignes Unity Catalog sur la couche silver.
-- Exécutés par le propriétaire du catalogue après `terraform apply` (les fonctions SQL ne sont pas gérées par le provider).

-- L'horodatage exact de prise en charge est un quasi-identifiant : seuls les ingénieurs et le DPO le voient,
-- les autres lecteurs obtiennent l'heure tronquée.
CREATE OR REPLACE FUNCTION pricing_vtc.silver.masque_horodatage(ts TIMESTAMP)
RETURNS TIMESTAMP
RETURN CASE WHEN is_account_group_member('data-engineers') OR is_account_group_member('dpo') THEN ts
            ELSE date_trunc('HOUR', ts) END;

ALTER TABLE pricing_vtc.silver.courses ALTER COLUMN pickup_datetime SET MASK pricing_vtc.silver.masque_horodatage;

-- Les pourboires et la rémunération individuelle d'une course ne sont visibles que des ingénieurs.
CREATE OR REPLACE FUNCTION pricing_vtc.silver.masque_montant(x DOUBLE)
RETURN CASE WHEN is_account_group_member('data-engineers') THEN x ELSE NULL END;

ALTER TABLE pricing_vtc.silver.courses ALTER COLUMN tips SET MASK pricing_vtc.silver.masque_montant;
ALTER TABLE pricing_vtc.silver.courses ALTER COLUMN driver_pay SET MASK pricing_vtc.silver.masque_montant;

-- Rétention : les versions Delta de plus de 7 jours sont purgées (droit à l'effacement effectif après VACUUM).
ALTER TABLE pricing_vtc.silver.courses SET TBLPROPERTIES ('delta.deletedFileRetentionDuration' = 'interval 7 days');
