-- Qualification de l'extraction : un catalogue de règles, une procédure qui les applique,
-- une synthèse par millésime. Une anomalie bloquante écarte le logement de l'entrepôt ;
-- un avertissement le laisse passer mais reste tracé et compté.

DROP TABLE IF EXISTS qual.anomalie;
DROP TABLE IF EXISTS qual.regle;
CREATE TABLE qual.regle (
    code_regle  VARCHAR(4)    NOT NULL PRIMARY KEY,
    libelle     NVARCHAR(200) NOT NULL,
    gravite     VARCHAR(13)   NOT NULL CHECK (gravite IN ('bloquante', 'avertissement')),
    domaine     VARCHAR(12)   NOT NULL CHECK (domaine IN ('Qualité', 'Conformité'))
);

INSERT INTO qual.regle (code_regle, libelle, gravite, domaine) VALUES
 ('B01', N'Commune absente, non conforme ou hors département', 'bloquante', 'Qualité'),
 ('A01', N'Type de construction hors I, C, E', 'avertissement', 'Qualité'),
 ('A02', N'Nombre de pièces hors 1 à 9', 'avertissement', 'Qualité'),
 ('A03', N'Surface habitable non renseignée', 'avertissement', 'Qualité'),
 ('A04', N'Surface habitable hors 9 à 250 m²', 'avertissement', 'Qualité'),
 ('A05', N'Surface par pièce incohérente (moins de 7 ou plus de 70 m²)', 'avertissement', 'Qualité'),
 ('A06', N'Année de construction absente ou hors 1850 à l''année du millésime', 'avertissement', 'Qualité'),
 ('A07', N'Première mise en location antérieure à la construction', 'avertissement', 'Qualité'),
 ('A08', N'Étiquette DPE énergie absente', 'avertissement', 'Conformité'),
 ('A09', N'Étiquette DPE énergie hors A à G', 'avertissement', 'Qualité'),
 ('A10', N'DPE périmé à la date du millésime', 'avertissement', 'Conformité'),
 ('A11', N'DPE daté après la date du millésime', 'avertissement', 'Qualité'),
 ('A12', N'Logement non géolocalisé', 'avertissement', 'Qualité');

CREATE TABLE qual.anomalie (
    millesime   NVARCHAR(7) NOT NULL,
    num_ligne   INT         NOT NULL,
    code_regle  VARCHAR(4)  NOT NULL REFERENCES qual.regle (code_regle),
    CONSTRAINT pk_anomalie PRIMARY KEY (millesime, num_ligne, code_regle)
);
GO

-- Validité d'un DPE à une date de référence (décret 2020-1610 et loi Climat et résilience) :
-- établis avant 2018, valables jusqu'au 31/12/2022 ; du 01/01/2018 au 30/06/2021, jusqu'au 31/12/2024 ;
-- depuis le 01/07/2021, dix ans.
CREATE OR ALTER FUNCTION qual.fn_statut_dpe (@classe NVARCHAR(20), @date_dpe DATE, @date_reference DATE)
RETURNS VARCHAR(10)
WITH SCHEMABINDING
AS
BEGIN
    RETURN CASE
        WHEN @classe IS NULL OR @classe NOT IN ('A', 'B', 'C', 'D', 'E', 'F', 'G') THEN 'Absent'
        WHEN @date_dpe IS NULL THEN 'Non daté'
        WHEN @date_dpe > @date_reference THEN 'Incohérent'
        WHEN @date_dpe < '2018-01-01' AND @date_reference > '2022-12-31' THEN 'Périmé'
        WHEN @date_dpe < '2021-07-01' AND @date_reference > '2024-12-31' THEN 'Périmé'
        WHEN DATEADD(YEAR, 10, @date_dpe) <= @date_reference THEN 'Périmé'
        ELSE 'Valide'
    END;
END;
GO

CREATE OR ALTER PROCEDURE qual.usp_qualifier
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @millesime NVARCHAR(7) = (SELECT MAX(millesime) FROM stg.rpls_extraction);
    DELETE FROM qual.anomalie WHERE millesime = @millesime;

    MERGE qual.extraction AS cible
    USING (SELECT @millesime, COUNT(*) FROM stg.rpls_extraction) AS source (millesime, lignes)
       ON cible.millesime = source.millesime
    WHEN MATCHED THEN UPDATE SET lignes = source.lignes, charge_le = SYSUTCDATETIME()
    WHEN NOT MATCHED THEN INSERT (millesime, lignes) VALUES (source.millesime, source.lignes);

    INSERT INTO qual.anomalie (millesime, num_ligne, code_regle)
    SELECT t.millesime, t.num_ligne, r.code_regle
    FROM stg.v_rpls_type AS t
    CROSS APPLY (VALUES
        (CASE WHEN t.depcom_code IS NULL OR t.depcom_code IN ('99999', '00000') OR LEN(t.depcom_code) <> 5
                   OR LEFT(t.depcom_code, 2) <> ISNULL(t.dep_code, '') THEN 'B01' END),
        (CASE WHEN t.typeconst_code IS NULL OR t.typeconst_code NOT IN ('I', 'C', 'E') THEN 'A01' END),
        (CASE WHEN t.nb_pieces IS NULL OR t.nb_pieces NOT BETWEEN 1 AND 9 THEN 'A02' END),
        (CASE WHEN t.surface_m2 IS NULL OR t.surface_m2 = 0 THEN 'A03' END),
        (CASE WHEN t.surface_m2 > 0 AND (t.surface_m2 < 9 OR t.surface_m2 > 250) THEN 'A04' END),
        (CASE WHEN t.surface_m2 > 0 AND t.nb_pieces BETWEEN 1 AND 9
                   AND (t.surface_m2 / t.nb_pieces < 7 OR t.surface_m2 / t.nb_pieces > 70) THEN 'A05' END),
        (CASE WHEN t.annee_construction IS NULL OR t.annee_construction NOT BETWEEN 1850 AND t.millesime_annee THEN 'A06' END),
        (CASE WHEN t.annee_premiere_location < t.annee_construction THEN 'A07' END),
        (CASE WHEN t.dpe_energie_brut IS NULL THEN 'A08' END),
        (CASE WHEN t.dpe_energie_brut IS NOT NULL AND t.dpe_energie_brut NOT IN ('A', 'B', 'C', 'D', 'E', 'F', 'G') THEN 'A09' END),
        (CASE WHEN qual.fn_statut_dpe(t.dpe_energie_brut, t.dpe_date, t.date_reference) = 'Périmé' THEN 'A10' END),
        (CASE WHEN qual.fn_statut_dpe(t.dpe_energie_brut, t.dpe_date, t.date_reference) = 'Incohérent' THEN 'A11' END),
        (CASE WHEN t.x IS NULL OR t.y IS NULL THEN 'A12' END)
    ) AS r (code_regle)
    WHERE r.code_regle IS NOT NULL;
END;
GO

-- Volume de chaque extraction chargée, pour rapporter les anomalies à l'ensemble des lignes.
DROP TABLE IF EXISTS qual.extraction;
CREATE TABLE qual.extraction (
    millesime      NVARCHAR(7)  NOT NULL PRIMARY KEY,
    lignes         INT          NOT NULL,
    charge_le      DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

CREATE OR ALTER VIEW qual.v_synthese AS
SELECT
    e.millesime,
    r.code_regle,
    r.libelle,
    r.gravite,
    r.domaine,
    COUNT(a.num_ligne)                                              AS lignes_concernees,
    e.lignes                                                        AS lignes_extraction,
    CAST(100.0 * COUNT(a.num_ligne) / NULLIF(e.lignes, 0) AS DECIMAL(5, 2)) AS part_pct
FROM qual.extraction AS e
CROSS JOIN qual.regle AS r
LEFT JOIN qual.anomalie AS a ON a.millesime = e.millesime AND a.code_regle = r.code_regle
GROUP BY e.millesime, r.code_regle, r.libelle, r.gravite, r.domaine, e.lignes;
GO
