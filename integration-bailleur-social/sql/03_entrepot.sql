-- Entrepôt en étoile : données de référence (dimensions) et fait « logement au 1er janvier ».
-- Chargement par MERGE : rejouer un millésime ne crée ni doublon ni perte (idempotence),
-- et chaque exécution est tracée dans dw.journal_chargement.

DROP TABLE IF EXISTS dw.fct_logement;
DROP TABLE IF EXISTS dw.dim_commune;
DROP TABLE IF EXISTS dw.dim_financement;
DROP TABLE IF EXISTS dw.dim_dpe;
DROP TABLE IF EXISTS dw.dim_millesime;
DROP TABLE IF EXISTS dw.journal_chargement;

CREATE TABLE dw.dim_millesime (
    millesime_annee SMALLINT NOT NULL PRIMARY KEY,
    date_reference  DATE     NOT NULL
);

CREATE TABLE dw.dim_commune (
    commune_key     INT IDENTITY(1, 1) PRIMARY KEY,
    code_commune    CHAR(5)       NOT NULL UNIQUE,
    libelle         NVARCHAR(150) NOT NULL,
    epci_code       VARCHAR(12)   NULL,
    epci_libelle    NVARCHAR(150) NULL,
    maj_le          DATETIME2(0)  NOT NULL DEFAULT SYSUTCDATETIME()
);

CREATE TABLE dw.dim_financement (
    financement_key INT IDENTITY(1, 1) PRIMARY KEY,
    code            VARCHAR(10)   NOT NULL UNIQUE,
    libelle         NVARCHAR(200) NOT NULL,
    famille         NVARCHAR(60)  NOT NULL
);

-- Référentiel des étiquettes : rang et échéance d'interdiction de mise en location (loi Climat et résilience).
-- Référentiel métier : regroupement des codes de financement initial RPLS en familles.
-- Un code absent de ce référentiel reste « À classer » et fait échouer la recette.
DROP TABLE IF EXISTS dw.ref_famille_financement;
CREATE TABLE dw.ref_famille_financement (
    code    VARCHAR(10)  NOT NULL PRIMARY KEY,
    famille NVARCHAR(60) NOT NULL
);
INSERT INTO dw.ref_famille_financement (code, famille) VALUES
 ('10', N'PLAI et PLA très social'), ('11', N'PLAI et PLA très social'),
 ('12', N'PLUS et PLA ordinaire'), ('13', N'PLUS et PLA ordinaire'),
 ('14', N'PLS (social intermédiaire)'), ('16', N'PLI (intermédiaire)'),
 ('15', N'Autre financement'), ('17', N'Autre financement'), ('49', N'Autre financement'),
 ('50', N'HLM anciens (avant 1977)'), ('51', N'HLM anciens (avant 1977)'), ('52', N'HLM anciens (avant 1977)'),
 ('53', N'HLM anciens (avant 1977)'), ('54', N'HLM anciens (avant 1977)'), ('55', N'HLM anciens (avant 1977)'),
 ('99', N'HLM anciens (avant 1977)'), ('NR', N'Non renseigné');

CREATE TABLE dw.dim_dpe (
    classe                     CHAR(1)      NOT NULL PRIMARY KEY,
    rang                       TINYINT      NOT NULL,
    libelle                    NVARCHAR(40) NOT NULL,
    annee_interdiction_location SMALLINT    NULL
);
INSERT INTO dw.dim_dpe (classe, rang, libelle, annee_interdiction_location) VALUES
 ('A', 1, N'A', NULL), ('B', 2, N'B', NULL), ('C', 3, N'C', NULL), ('D', 4, N'D', NULL),
 ('E', 5, N'E', 2034), ('F', 6, N'F', 2028), ('G', 7, N'G', 2025), ('X', 8, N'Non renseignée', NULL);

CREATE TABLE dw.fct_logement (
    millesime_annee          SMALLINT      NOT NULL REFERENCES dw.dim_millesime (millesime_annee),
    cle_logement             BINARY(32)    NOT NULL,
    occurrence               SMALLINT      NOT NULL,
    num_ligne                INT           NOT NULL,
    commune_key              INT           NOT NULL REFERENCES dw.dim_commune (commune_key),
    financement_key          INT           NOT NULL REFERENCES dw.dim_financement (financement_key),
    dpe_energie              CHAR(1)       NOT NULL REFERENCES dw.dim_dpe (classe),
    dpe_ges                  CHAR(1)       NOT NULL REFERENCES dw.dim_dpe (classe),
    dpe_date                 DATE          NULL,
    dpe_statut               VARCHAR(10)   NOT NULL,
    type_construction        CHAR(1)       NULL,
    nb_pieces                TINYINT       NULL,
    surface_m2               DECIMAL(7, 1) NULL,
    annee_construction       SMALLINT      NULL,
    annee_entree_patrimoine  SMALLINT      NULL,
    en_qpv                   BIT           NULL,
    conventionne             BIT           NULL,
    nb_avertissements        TINYINT       NOT NULL,
    CONSTRAINT pk_fct_logement PRIMARY KEY (millesime_annee, cle_logement, occurrence)
);
CREATE INDEX ix_fct_logement_commune ON dw.fct_logement (millesime_annee, commune_key) INCLUDE (dpe_energie, dpe_statut);

CREATE TABLE dw.journal_chargement (
    id              INT IDENTITY(1, 1) PRIMARY KEY,
    millesime       NVARCHAR(7)  NOT NULL,
    execute_le      DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME(),
    lignes_source   INT          NOT NULL,
    rejets          INT          NOT NULL,
    inseres         INT          NOT NULL,
    mis_a_jour      INT          NOT NULL,
    supprimes       INT          NOT NULL
);
GO

CREATE OR ALTER PROCEDURE dw.usp_charger_millesime
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @millesime NVARCHAR(7) = (SELECT MAX(millesime) FROM stg.rpls_extraction);
    DECLARE @annee SMALLINT = CONVERT(SMALLINT, LEFT(@millesime, 4));
    DECLARE @actions TABLE (action NVARCHAR(10));

    BEGIN TRANSACTION;

    -- Lignes retenues : sans anomalie bloquante, avec leur nombre d'avertissements.
    SELECT t.*,
           ISNULL(av.n, 0) AS nb_avertissements
    INTO #valides
    FROM stg.v_rpls_type AS t
    LEFT JOIN (SELECT num_ligne, COUNT(*) AS n FROM qual.anomalie
               WHERE millesime = @millesime AND code_regle LIKE 'A%' GROUP BY num_ligne) AS av
           ON av.num_ligne = t.num_ligne
    WHERE NOT EXISTS (SELECT 1 FROM qual.anomalie AS b
                      WHERE b.millesime = @millesime AND b.num_ligne = t.num_ligne AND b.code_regle LIKE 'B%');

    MERGE dw.dim_millesime AS cible
    USING (SELECT @annee, DATEFROMPARTS(@annee, 1, 1)) AS source (millesime_annee, date_reference)
       ON cible.millesime_annee = source.millesime_annee
    WHEN NOT MATCHED THEN INSERT (millesime_annee, date_reference) VALUES (source.millesime_annee, source.date_reference);

    -- Référentiel des communes (type 1 : le libellé le plus récent l'emporte).
    MERGE dw.dim_commune AS cible
    USING (SELECT depcom_code, MAX(depcom_libelle), MAX(epci_code), MAX(epci_libelle)
           FROM #valides GROUP BY depcom_code) AS source (code_commune, libelle, epci_code, epci_libelle)
       ON cible.code_commune = source.code_commune
    WHEN MATCHED AND EXISTS (SELECT source.libelle, source.epci_code, source.epci_libelle
                             EXCEPT SELECT cible.libelle, cible.epci_code, cible.epci_libelle)
        THEN UPDATE SET libelle = source.libelle, epci_code = source.epci_code,
                        epci_libelle = source.epci_libelle, maj_le = SYSUTCDATETIME()
    WHEN NOT MATCHED THEN INSERT (code_commune, libelle, epci_code, epci_libelle)
        VALUES (source.code_commune, ISNULL(source.libelle, source.code_commune), source.epci_code, source.epci_libelle);

    -- Référentiel des financements, regroupés en familles lisibles par les équipes métier.
    MERGE dw.dim_financement AS cible
    USING (SELECT finan_code, ISNULL(MAX(finan_libelle), N'Non renseigné') FROM #valides GROUP BY finan_code)
          AS source (code, libelle)
       ON cible.code = source.code
    WHEN MATCHED AND cible.libelle <> source.libelle THEN UPDATE SET libelle = source.libelle
    WHEN NOT MATCHED THEN INSERT (code, libelle, famille) VALUES (source.code, source.libelle, N'À classer');

    UPDATE d SET famille = ISNULL(r.famille, N'À classer')
    FROM dw.dim_financement AS d
    LEFT JOIN dw.ref_famille_financement AS r ON r.code = d.code;

    -- Clé de rapprochement sans identifiant : adresse, étage et caractéristiques physiques stables
    -- (les coordonnées et l'année de première location, recalculées d'un millésime à l'autre, en sont exclues).
    WITH source AS (
        SELECT
            v.millesime_annee,
            HASHBYTES('SHA2_256', CONCAT(v.depcom_code, '|', v.numvoie, '|', v.indrep, '|', v.typvoie, '|', v.nomvoie, '|',
                      v.etage, '|', v.typeconst_code, '|', v.nb_pieces, '|', v.surface_m2, '|', v.annee_construction)) AS cle_logement,
            v.num_ligne,
            c.commune_key,
            f.financement_key,
            CASE WHEN v.dpe_energie_brut IN ('A', 'B', 'C', 'D', 'E', 'F', 'G') THEN v.dpe_energie_brut ELSE 'X' END AS dpe_energie,
            CASE WHEN v.dpe_ges_brut IN ('A', 'B', 'C', 'D', 'E', 'F', 'G') THEN v.dpe_ges_brut ELSE 'X' END AS dpe_ges,
            v.dpe_date,
            qual.fn_statut_dpe(v.dpe_energie_brut, v.dpe_date, v.date_reference) AS dpe_statut,
            CASE WHEN v.typeconst_code IN ('I', 'C', 'E') THEN v.typeconst_code END AS type_construction,
            CASE WHEN v.nb_pieces BETWEEN 1 AND 9 THEN v.nb_pieces END AS nb_pieces,
            CASE WHEN v.surface_m2 > 0 THEN v.surface_m2 END AS surface_m2,
            CASE WHEN v.annee_construction BETWEEN 1850 AND v.millesime_annee THEN v.annee_construction END AS annee_construction,
            v.annee_entree_patrimoine,
            v.en_qpv,
            v.conventionne,
            v.nb_avertissements
        FROM #valides AS v
        JOIN dw.dim_commune AS c ON c.code_commune = v.depcom_code
        JOIN dw.dim_financement AS f ON f.code = v.finan_code
    ),
    numerote AS (
        SELECT s.*, CONVERT(SMALLINT, ROW_NUMBER() OVER (PARTITION BY s.cle_logement
                   ORDER BY s.dpe_date, s.dpe_energie, s.dpe_ges, s.financement_key, s.num_ligne)) AS occurrence
        FROM source AS s
    ),
    cible AS (
        SELECT * FROM dw.fct_logement WHERE millesime_annee = @annee
    )
    MERGE cible
    USING numerote AS source
       ON cible.cle_logement = source.cle_logement AND cible.occurrence = source.occurrence
    WHEN MATCHED AND EXISTS (
            SELECT source.commune_key, source.financement_key, source.dpe_energie, source.dpe_ges, source.dpe_date,
                   source.dpe_statut, source.annee_entree_patrimoine, source.en_qpv, source.conventionne, source.nb_avertissements
            EXCEPT
            SELECT cible.commune_key, cible.financement_key, cible.dpe_energie, cible.dpe_ges, cible.dpe_date,
                   cible.dpe_statut, cible.annee_entree_patrimoine, cible.en_qpv, cible.conventionne, cible.nb_avertissements)
        THEN UPDATE SET commune_key = source.commune_key, financement_key = source.financement_key,
                        dpe_energie = source.dpe_energie, dpe_ges = source.dpe_ges, dpe_date = source.dpe_date,
                        dpe_statut = source.dpe_statut, annee_entree_patrimoine = source.annee_entree_patrimoine,
                        en_qpv = source.en_qpv, conventionne = source.conventionne,
                        nb_avertissements = source.nb_avertissements, num_ligne = source.num_ligne
    WHEN NOT MATCHED BY TARGET THEN
        INSERT (millesime_annee, cle_logement, occurrence, num_ligne, commune_key, financement_key, dpe_energie, dpe_ges,
                dpe_date, dpe_statut, type_construction, nb_pieces, surface_m2, annee_construction, annee_entree_patrimoine,
                en_qpv, conventionne, nb_avertissements)
        VALUES (@annee, source.cle_logement, source.occurrence, source.num_ligne, source.commune_key, source.financement_key,
                source.dpe_energie, source.dpe_ges, source.dpe_date, source.dpe_statut, source.type_construction,
                source.nb_pieces, source.surface_m2, source.annee_construction, source.annee_entree_patrimoine,
                source.en_qpv, source.conventionne, source.nb_avertissements)
    WHEN NOT MATCHED BY SOURCE THEN DELETE
    OUTPUT $action INTO @actions;

    INSERT INTO dw.journal_chargement (millesime, lignes_source, rejets, inseres, mis_a_jour, supprimes)
    SELECT @millesime,
           (SELECT COUNT(*) FROM stg.rpls_extraction),
           (SELECT COUNT(DISTINCT num_ligne) FROM qual.anomalie WHERE millesime = @millesime AND code_regle LIKE 'B%'),
           ISNULL(SUM(CASE WHEN action = 'INSERT' THEN 1 ELSE 0 END), 0),
           ISNULL(SUM(CASE WHEN action = 'UPDATE' THEN 1 ELSE 0 END), 0),
           ISNULL(SUM(CASE WHEN action = 'DELETE' THEN 1 ELSE 0 END), 0)
    FROM @actions;

    COMMIT TRANSACTION;

    SELECT TOP (1) * FROM dw.journal_chargement ORDER BY id DESC;
END;
GO
