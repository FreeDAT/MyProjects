"""Extraction du référentiel d'entreprises des Bouches-du-Rhône depuis les stocks Sirene (Insee).

Entrée : les deux stocks Parquet complets (établissements et unités légales, plus de 2,5 Go),
téléchargés dans data/brut/ par la CI. Sortie : data/sirene_13.parquet, quelques Mo, versionné.

Trois populations :
- cible    : établissements actifs d'au moins 10 salariés, ceux que le CRM doit couvrir ;
- ferme    : établissements de 10 salariés ou plus fermés depuis le 1er janvier 2023,
             pour repérer les comptes à archiver dans l'ancien CRM ;
- hors_cible : un échantillon d'établissements actifs de moins de 10 salariés, qui sert
             à vérifier que le rapprochement ne fabrique pas de faux positifs.

Les entrepreneurs individuels (catégorie juridique 1000) et les établissements en diffusion
partielle sont exclus : ce sont des données personnelles, qu'un CRM B2B n'a pas à reprendre.
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb

RACINE = Path(__file__).resolve().parents[1]
BRUT = RACINE / "data" / "brut"
SORTIE = RACINE / "data" / "sirene_13.parquet"

TRANCHES_CIBLE = ("11", "12", "21", "22", "31", "32", "41", "42", "51", "52", "53")
TRANCHES_PETITES = ("00", "01", "02", "03", "NN")
ECHANTILLON_PETITS = 3000

COLONNES_ETAB = {
    "siret": "siret", "siren": "siren", "nic": "nic",
    "etablissementSiege": "siege", "etatAdministratifEtablissement": "etat",
    "dateCreationEtablissement": "date_creation", "dateDebut": "date_debut",
    "trancheEffectifsEtablissement": "tranche", "anneeEffectifsEtablissement": "annee_effectif",
    "activitePrincipaleEtablissement": "naf",
    "enseigne1Etablissement": "enseigne", "denominationUsuelleEtablissement": "denomination_usuelle",
    "complementAdresseEtablissement": "complement", "numeroVoieEtablissement": "numero_voie",
    "indiceRepetitionEtablissement": "indice", "typeVoieEtablissement": "type_voie",
    "libelleVoieEtablissement": "libelle_voie", "codePostalEtablissement": "code_postal",
    "libelleCommuneEtablissement": "commune", "codeCommuneEtablissement": "code_commune",
    "coordonneeLambertAbscisseEtablissement": "x", "coordonneeLambertOrdonneeEtablissement": "y",
    "statutDiffusionEtablissement": "diffusion",
}
COLONNES_UL = {
    "siren": "siren", "denominationUniteLegale": "denomination", "sigleUniteLegale": "sigle",
    "categorieJuridiqueUniteLegale": "categorie_juridique",
    "categorieEntrepriseUniteLegale": "categorie_entreprise",
    "activitePrincipaleUniteLegale": "naf_ul", "trancheEffectifsUniteLegale": "tranche_ul",
    "etatAdministratifUniteLegale": "etat_ul", "economieSocialeSolidaireUniteLegale": "ess",
    "nicSiegeUniteLegale": "nic_siege", "dateCreationUniteLegale": "date_creation_ul",
}


def fichier(motif: str) -> Path:
    trouves = sorted(BRUT.glob(motif))
    if not trouves:
        sys.exit(f"Fichier introuvable dans {BRUT} : {motif}")
    return trouves[0]


def selection(con, chemin: Path, colonnes: dict[str, str], alias: str) -> str:
    """SELECT robuste au schéma : colonnes castées en texte, absentes remplacées par NULL."""
    presentes = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{chemin}')").fetchall()}
    manquantes = [c for c in colonnes if c not in presentes]
    if manquantes:
        print(f"  {chemin.name} : colonnes absentes {manquantes}")
    morceaux = [
        (f"CAST({alias}.\"{src}\" AS VARCHAR) AS {dst}" if src in presentes else f"NULL::VARCHAR AS {dst}")
        for src, dst in colonnes.items()
    ]
    return ", ".join(morceaux)


def main() -> None:
    etab = fichier("*tablissement*.parquet")
    ul = fichier("*nite*egale*.parquet")
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    sel_e = selection(con, etab, COLONNES_ETAB, "e")
    sel_u = selection(con, ul, {k: v for k, v in COLONNES_UL.items() if k != "siren"}, "u")

    con.execute(f"""
        CREATE TABLE etab AS
        SELECT {sel_e} FROM read_parquet('{etab}') e
        WHERE CAST(e."codeCommuneEtablissement" AS VARCHAR) LIKE '13%'
    """)
    print("Établissements du département :", con.execute("SELECT count(*) FROM etab").fetchone()[0])

    con.execute(f"""
        CREATE TABLE ul AS
        SELECT CAST(u.siren AS VARCHAR) AS siren, {sel_u} FROM read_parquet('{ul}') u
        WHERE CAST(u.siren AS VARCHAR) IN (SELECT DISTINCT siren FROM etab)
    """)

    cible = ", ".join(f"'{t}'" for t in TRANCHES_CIBLE)
    petites = ", ".join(f"'{t}'" for t in TRANCHES_PETITES)
    con.execute(f"""
        CREATE TABLE base AS
        SELECT e.*, u.* EXCLUDE (siren)
        FROM etab e JOIN ul u USING (siren)
        WHERE coalesce(e.diffusion, 'O') = 'O'
          AND coalesce(u.categorie_juridique, '') NOT LIKE '1%'
    """)
    con.execute(f"""
        CREATE TABLE sortie AS
        SELECT 'cible' AS population, * FROM base WHERE etat = 'A' AND tranche IN ({cible})
        UNION ALL
        SELECT 'ferme', * FROM base WHERE etat = 'F' AND tranche IN ({cible}) AND date_debut >= '2023-01-01'
        UNION ALL
        SELECT 'hors_cible', * FROM (
            SELECT * FROM base WHERE etat = 'A' AND (tranche IN ({petites}) OR tranche IS NULL)
            ORDER BY hash(siret) LIMIT {ECHANTILLON_PETITS}
        )
    """)
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY (SELECT * FROM sortie ORDER BY population, siret) TO '{SORTIE}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    for pop, n in con.execute("SELECT population, count(*) FROM sortie GROUP BY 1 ORDER BY 1").fetchall():
        print(f"  {pop:<11} {n:>7}")
    print("Écrit :", SORTIE.relative_to(RACINE))


if __name__ == "__main__":
    main()
