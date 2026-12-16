-- Schémas et zone de staging : l'extraction est chargée telle quelle, en texte large, avant tout contrôle
-- (un code plus long que prévu ne doit pas faire échouer le chargement : il sera signalé par la qualification).
IF SCHEMA_ID('stg') IS NULL EXEC('CREATE SCHEMA stg');
GO
IF SCHEMA_ID('qual') IS NULL EXEC('CREATE SCHEMA qual');
GO
IF SCHEMA_ID('dw') IS NULL EXEC('CREATE SCHEMA dw');
GO
IF SCHEMA_ID('rapport') IS NULL EXEC('CREATE SCHEMA rapport');
GO

DROP TABLE IF EXISTS stg.rpls_extraction;
CREATE TABLE stg.rpls_extraction (
    millesime       NVARCHAR(7)   NOT NULL,
    num_ligne       NVARCHAR(10)  NOT NULL,
    dep_code        NVARCHAR(60)   NULL,
    epci_code       NVARCHAR(60)  NULL,
    epci_libelle    NVARCHAR(150) NULL,
    depcom_code     NVARCHAR(60)  NULL,
    depcom_libelle  NVARCHAR(150) NULL,
    code_postal     NVARCHAR(60)  NULL,
    numvoie         NVARCHAR(60)  NULL,
    indrep          NVARCHAR(60)  NULL,
    typvoie         NVARCHAR(60)  NULL,
    nomvoie         NVARCHAR(200) NULL,
    etage           NVARCHAR(60)  NULL,
    qpv_code        NVARCHAR(60)  NULL,
    typeconst_code  NVARCHAR(60)   NULL,
    nbpiece         NVARCHAR(60)  NULL,
    surfhab         NVARCHAR(60)  NULL,
    construct       NVARCHAR(60)  NULL,
    locat           NVARCHAR(60)  NULL,
    patrimoine      NVARCHAR(60)  NULL,
    origine         NVARCHAR(60)  NULL,
    finan_code      NVARCHAR(60)  NULL,
    finan_libelle   NVARCHAR(200) NULL,
    conv            NVARCHAR(60)  NULL,
    dpedate         NVARCHAR(60)  NULL,
    dpeenergie      NVARCHAR(60)  NULL,
    dpeserre        NVARCHAR(60)  NULL,
    codsegpatrim    NVARCHAR(60)  NULL,
    libsegpatrim    NVARCHAR(200) NULL,
    pmr_code        NVARCHAR(60)  NULL,
    x               NVARCHAR(60)  NULL,
    y               NVARCHAR(60)  NULL,
    epsg            NVARCHAR(60)  NULL,
    qualite_xy      NVARCHAR(60)  NULL
);
GO

-- Vue typée : conversions tolérantes (TRY_CONVERT), valeurs vides ramenées à NULL.
CREATE OR ALTER VIEW stg.v_rpls_type AS
SELECT
    e.millesime,
    CONVERT(SMALLINT, LEFT(e.millesime, 4))                       AS millesime_annee,
    DATEFROMPARTS(CONVERT(INT, LEFT(e.millesime, 4)), 1, 1)        AS date_reference,
    CONVERT(INT, e.num_ligne)                                      AS num_ligne,
    NULLIF(e.dep_code, '')                                         AS dep_code,
    NULLIF(e.epci_code, '')                                        AS epci_code,
    NULLIF(e.epci_libelle, '')                                     AS epci_libelle,
    NULLIF(e.depcom_code, '')                                      AS depcom_code,
    NULLIF(e.depcom_libelle, '')                                   AS depcom_libelle,
    NULLIF(e.numvoie, '')                                          AS numvoie,
    NULLIF(e.indrep, '')                                           AS indrep,
    NULLIF(e.typvoie, '')                                          AS typvoie,
    NULLIF(e.nomvoie, '')                                          AS nomvoie,
    TRY_CONVERT(SMALLINT, e.etage)                                 AS etage,
    CASE e.qpv_code WHEN '1' THEN 1 WHEN '2' THEN 0 END            AS en_qpv,
    UPPER(NULLIF(e.typeconst_code, ''))                            AS typeconst_code,
    TRY_CONVERT(SMALLINT, e.nbpiece)                               AS nb_pieces,
    TRY_CONVERT(DECIMAL(7, 1), REPLACE(e.surfhab, ',', '.'))       AS surface_m2,
    TRY_CONVERT(SMALLINT, e.construct)                             AS annee_construction,
    TRY_CONVERT(SMALLINT, e.locat)                                 AS annee_premiere_location,
    TRY_CONVERT(SMALLINT, e.patrimoine)                            AS annee_entree_patrimoine,
    NULLIF(e.origine, '')                                          AS origine,
    ISNULL(NULLIF(e.finan_code, ''), 'NR')                         AS finan_code,
    NULLIF(e.finan_libelle, '')                                    AS finan_libelle,
    CASE e.conv WHEN '1' THEN 1 WHEN '2' THEN 0 END                AS conventionne,
    TRY_CONVERT(DATE, LEFT(e.dpedate, 7) + '-01')                  AS dpe_date,
    UPPER(LTRIM(RTRIM(NULLIF(e.dpeenergie, ''))))                  AS dpe_energie_brut,
    UPPER(LTRIM(RTRIM(NULLIF(e.dpeserre, ''))))                    AS dpe_ges_brut,
    NULLIF(e.codsegpatrim, '')                                     AS codsegpatrim,
    TRY_CONVERT(FLOAT, REPLACE(e.x, ',', '.'))                     AS x,
    TRY_CONVERT(FLOAT, REPLACE(e.y, ',', '.'))                     AS y,
    NULLIF(e.epsg, '')                                             AS epsg,
    e.surfhab                                                      AS surfhab_brut,
    e.construct                                                    AS construct_brut,
    e.dpedate                                                      AS dpedate_brut
FROM stg.rpls_extraction AS e;
GO
