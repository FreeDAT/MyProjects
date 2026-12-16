-- Vues de restitution, lues par le tableau de bord et par Power BI.

CREATE OR ALTER VIEW rapport.v_parc_millesime AS
SELECT
    f.millesime_annee,
    COUNT(*)                                                                     AS logements,
    SUM(CASE WHEN f.dpe_energie = 'G' THEN 1 ELSE 0 END)                          AS dpe_g,
    SUM(CASE WHEN f.dpe_energie = 'F' THEN 1 ELSE 0 END)                          AS dpe_f,
    SUM(CASE WHEN f.dpe_energie = 'E' THEN 1 ELSE 0 END)                          AS dpe_e,
    SUM(CASE WHEN f.dpe_energie IN ('A', 'B') THEN 1 ELSE 0 END)                  AS dpe_ab,
    SUM(CASE WHEN f.dpe_energie IN ('C', 'D') THEN 1 ELSE 0 END)                  AS dpe_cd,
    SUM(CASE WHEN f.dpe_energie = 'X' THEN 1 ELSE 0 END)                          AS dpe_absent,
    SUM(CASE WHEN f.dpe_statut = 'Périmé' THEN 1 ELSE 0 END)                      AS dpe_perime,
    SUM(CASE WHEN f.dpe_statut = 'Valide' THEN 1 ELSE 0 END)                      AS dpe_valide,
    SUM(CASE WHEN f.en_qpv = 1 THEN 1 ELSE 0 END)                                 AS en_qpv,
    CAST(AVG(f.surface_m2) AS DECIMAL(6, 1))                                      AS surface_moyenne_m2,
    SUM(CASE WHEN f.annee_entree_patrimoine = f.millesime_annee - 1 THEN 1 ELSE 0 END) AS entres_annee_precedente
FROM dw.fct_logement AS f
GROUP BY f.millesime_annee;
GO

CREATE OR ALTER VIEW rapport.v_echeances_commune AS
WITH dernier AS (SELECT MAX(millesime_annee) AS a FROM dw.fct_logement)
SELECT
    c.code_commune,
    c.libelle                                                                     AS commune,
    c.epci_libelle,
    COUNT(*)                                                                      AS logements,
    SUM(CASE WHEN f.dpe_energie = 'G' THEN 1 ELSE 0 END)                          AS dpe_g,
    SUM(CASE WHEN f.dpe_energie = 'F' THEN 1 ELSE 0 END)                          AS dpe_f,
    SUM(CASE WHEN f.dpe_energie = 'E' THEN 1 ELSE 0 END)                          AS dpe_e,
    SUM(CASE WHEN f.dpe_energie = 'X' THEN 1 ELSE 0 END)                          AS dpe_absent,
    SUM(CASE WHEN f.dpe_statut = 'Périmé' THEN 1 ELSE 0 END)                      AS dpe_perime,
    SUM(CASE WHEN f.en_qpv = 1 THEN 1 ELSE 0 END)                                 AS en_qpv
FROM dw.fct_logement AS f
JOIN dw.dim_commune AS c ON c.commune_key = f.commune_key
WHERE f.millesime_annee = (SELECT a FROM dernier)
GROUP BY c.code_commune, c.libelle, c.epci_libelle;
GO

CREATE OR ALTER VIEW rapport.v_financement AS
WITH dernier AS (SELECT MAX(millesime_annee) AS a FROM dw.fct_logement)
SELECT
    d.famille,
    COUNT(*)                                                                      AS logements,
    SUM(CASE WHEN f.dpe_energie IN ('F', 'G') THEN 1 ELSE 0 END)                  AS dpe_fg,
    SUM(CASE WHEN f.dpe_energie = 'X' THEN 1 ELSE 0 END)                          AS dpe_absent,
    CAST(AVG(f.surface_m2) AS DECIMAL(6, 1))                                      AS surface_moyenne_m2,
    CAST(AVG(CAST(f.annee_construction AS FLOAT)) AS DECIMAL(6, 0))               AS annee_construction_moyenne
FROM dw.fct_logement AS f
JOIN dw.dim_financement AS d ON d.financement_key = f.financement_key
WHERE f.millesime_annee = (SELECT a FROM dernier)
GROUP BY d.famille;
GO

-- Suivi des logements d'un millésime au suivant : seules les clés présentes une fois de chaque côté
-- sont rapprochées, pour ne jamais apparier deux logements identiques d'un même immeuble au hasard.
CREATE OR ALTER VIEW rapport.v_rapprochement AS
WITH bornes AS (
    SELECT MAX(millesime_annee) AS apres, MAX(millesime_annee) - 1 AS avant FROM dw.fct_logement
),
avant AS (
    SELECT f.cle_logement, MAX(f.dpe_energie) AS dpe, COUNT(*) AS n
    FROM dw.fct_logement AS f CROSS JOIN bornes AS b WHERE f.millesime_annee = b.avant GROUP BY f.cle_logement
),
apres AS (
    SELECT f.cle_logement, MAX(f.dpe_energie) AS dpe, COUNT(*) AS n
    FROM dw.fct_logement AS f CROSS JOIN bornes AS b WHERE f.millesime_annee = b.apres GROUP BY f.cle_logement
)
SELECT
    (SELECT avant FROM bornes)                                                    AS millesime_avant,
    (SELECT apres FROM bornes)                                                    AS millesime_apres,
    av.dpe                                                                        AS dpe_avant,
    ap.dpe                                                                        AS dpe_apres,
    COUNT(*)                                                                      AS logements
FROM avant AS av
JOIN apres AS ap ON ap.cle_logement = av.cle_logement
WHERE av.n = 1 AND ap.n = 1
GROUP BY av.dpe, ap.dpe;
GO

CREATE OR ALTER VIEW rapport.v_taux_rapprochement AS
WITH bornes AS (
    SELECT MAX(millesime_annee) AS apres, MAX(millesime_annee) - 1 AS avant FROM dw.fct_logement
)
SELECT
    b.avant AS millesime_avant,
    b.apres AS millesime_apres,
    (SELECT COUNT(*) FROM dw.fct_logement WHERE millesime_annee = b.avant)        AS logements_avant,
    (SELECT COUNT(*) FROM dw.fct_logement WHERE millesime_annee = b.apres)        AS logements_apres,
    (SELECT SUM(logements) FROM rapport.v_rapprochement)                          AS logements_rapproches
FROM bornes AS b;
GO
