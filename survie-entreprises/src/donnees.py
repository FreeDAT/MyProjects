"""Base Sirene : toutes les entreprises créées en France, résumées avec DuckDB.

Source : fichiers stock mensuels de l'Insee au format Parquet (data.gouv.fr) : unités légales (une ligne par
entreprise, plus de 25 millions) et établissements (une ligne par établissement, plus de 40 millions), dont on ne
garde que le siège, pour situer chaque entreprise.

Pour une unité légale cessée, la période en cours commence à la date de cessation : la date de début de période
(dateDebut) donne donc la date de cessation. Les unités purgées (cessées depuis longtemps, sans historique) sont
écartées.

Sorties dans data/ :
- survie.parquet : par année de création × forme juridique × secteur (section NAF) × département du siège,
  nombre d'entreprises créées et nombre de cessées avant 1, 2, 3, 5 et 10 ans ;
- flux.parquet : créations et cessations par mois et par forme juridique.

Usage : python src/donnees.py
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import duckdb
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
API = "https://www.data.gouv.fr/api/1/datasets/5b7ffc618b4c4169d30727e0/"
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}
FICHIERS = {"unites": "StockUniteLegale", "etablissements": "StockEtablissement"}
DEPARTEMENTS_GEOJSON = "https://raw.githubusercontent.com/gregoiredavid/france-geojson/master/departements-version-simplifiee.geojson"

# sections de la NAF rév. 2 à partir de la division (deux premiers chiffres)
SECTIONS = [("A", 1, 3), ("B", 5, 9), ("C", 10, 33), ("D", 35, 35), ("E", 36, 39), ("F", 41, 43), ("G", 45, 47),
            ("H", 49, 53), ("I", 55, 56), ("J", 58, 63), ("K", 64, 66), ("L", 68, 68), ("M", 69, 75), ("N", 77, 82),
            ("O", 84, 84), ("P", 85, 85), ("Q", 86, 88), ("R", 90, 93), ("S", 94, 96), ("T", 97, 98), ("U", 99, 99)]
SQL_SECTION = "CASE " + " ".join(f"WHEN division BETWEEN {a} AND {b} THEN '{s}'" for s, a, b in SECTIONS) + " ELSE '?' END"
SQL_FORME = """CASE WHEN cj LIKE '1%' THEN 'entrepreneur individuel' WHEN cj LIKE '5%' THEN 'société commerciale'
                    WHEN cj LIKE '6%' THEN 'société civile et autre' WHEN cj LIKE '92%' THEN 'association' ELSE 'autre' END"""


def derniers_fichiers() -> dict:
    r = requests.get(API, timeout=120, headers=ENTETES)
    r.raise_for_status()
    out = {}
    for cle, nom in FICHIERS.items():
        res = [x for x in r.json()["resources"] if x["url"].endswith(".parquet") and f"Fichier {nom} -" in x["title"]]
        if not res:
            raise RuntimeError(f"fichier {nom} introuvable")
        out[cle] = {"url": res[0]["url"], "titre": res[0]["title"], "octets": res[0]["filesize"]}
    return out


def telecharger(url: str, chemin: Path) -> None:
    if chemin.exists() and chemin.with_suffix(".url").exists() and chemin.with_suffix(".url").read_text() == url:
        return
    for essai in range(5):
        try:
            with requests.get(url, stream=True, timeout=(30, 600), headers=ENTETES) as r:
                r.raise_for_status()
                with open(chemin, "wb") as f:
                    for morceau in r.iter_content(16 << 20):
                        f.write(morceau)
            chemin.with_suffix(".url").write_text(url)
            return
        except requests.RequestException as e:
            print(f"  nouvel essai ({e.__class__.__name__})")
            time.sleep(15 * (essai + 1))
    raise RuntimeError(f"échec du téléchargement : {url}")


def construire(unites: str, etablissements: str, date_extraction: str, con: duckdb.DuckDBPyConnection | None = None) -> dict:
    con = con or duckdb.connect()
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE sieges AS
        SELECT siren, CASE WHEN codeCommuneEtablissement LIKE '97%' THEN left(codeCommuneEtablissement, 3)
                           ELSE left(codeCommuneEtablissement, 2) END AS departement
        FROM read_parquet('{etablissements}')
        WHERE lower(CAST(etablissementSiege AS VARCHAR)) IN ('true', '1') AND codeCommuneEtablissement IS NOT NULL
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE u AS
        SELECT siren, TRY_CAST(dateCreationUniteLegale AS DATE) AS creation,
               etatAdministratifUniteLegale AS etat,
               CASE WHEN etatAdministratifUniteLegale = 'C' THEN TRY_CAST(dateDebut AS DATE) END AS cessation,
               CAST(categorieJuridiqueUniteLegale AS VARCHAR) AS cj,
               TRY_CAST(left(activitePrincipaleUniteLegale, 2) AS INTEGER) AS division,
               nomenclatureActivitePrincipaleUniteLegale AS nomenclature
        FROM read_parquet('{unites}')
        WHERE coalesce(lower(CAST(unitePurgeeUniteLegale AS VARCHAR)), 'false') NOT IN ('true', '1')
    """)
    lignes = {"unites": con.execute(f"SELECT count(*) FROM read_parquet('{unites}')").fetchone()[0],
              "etablissements": con.execute(f"SELECT count(*) FROM read_parquet('{etablissements}')").fetchone()[0]}
    survie = con.execute(f"""
        WITH x AS (
            SELECT year(creation) AS cohorte, {SQL_FORME} AS forme,
                   CASE WHEN nomenclature = 'NAFRev2' THEN {SQL_SECTION} ELSE '?' END AS section,
                   coalesce(s.departement, '?') AS departement,
                   date_diff('day', creation, cessation) AS jours_vie
            FROM u LEFT JOIN sieges s USING (siren)
            WHERE creation >= DATE '1990-01-01' AND creation < DATE '{date_extraction}'
              AND (etat = 'A' OR cessation >= creation)
        )
        SELECT cohorte, forme, section, departement, count(*) AS creees,
               count_if(coalesce(jours_vie < 365, false)) AS cessees_1an, count_if(coalesce(jours_vie < 730, false)) AS cessees_2ans,
               count_if(coalesce(jours_vie < 1096, false)) AS cessees_3ans, count_if(coalesce(jours_vie < 1826, false)) AS cessees_5ans,
               count_if(coalesce(jours_vie < 3653, false)) AS cessees_10ans
        FROM x GROUP BY ALL
    """).fetchdf()
    flux = con.execute(f"""
        WITH c AS (SELECT strftime(creation, '%Y-%m') AS mois, {SQL_FORME} AS forme, count(*) AS creations
                   FROM u WHERE creation >= DATE '1990-01-01' GROUP BY ALL),
             f AS (SELECT strftime(cessation, '%Y-%m') AS mois, {SQL_FORME} AS forme, count(*) AS cessations
                   FROM u WHERE cessation >= DATE '1990-01-01' GROUP BY ALL)
        SELECT * FROM c FULL JOIN f USING (mois, forme) ORDER BY mois
    """).fetchdf()
    return {"survie": survie, "flux": flux, "lignes": lignes}


def carte_departements() -> None:
    """Contours simplifiés des départements de métropole pour la carte du tableau de bord."""
    try:
        g = requests.get(DEPARTEMENTS_GEOJSON, timeout=120, headers=ENTETES).json()
        for f in g["features"]:
            f["geometry"]["coordinates"] = json.loads(json.dumps(f["geometry"]["coordinates"]), parse_float=lambda x: round(float(x), 3))
        (ROOT / "docs").mkdir(exist_ok=True)
        (ROOT / "docs" / "departements.geojson").write_text(json.dumps(g, separators=(",", ":")))
    except Exception as e:
        print(f"Carte des départements indisponible : {e}")


def main() -> None:
    DATA.mkdir(exist_ok=True)
    carte_departements()
    f = derniers_fichiers()
    for cle, info in f.items():
        print(f"{info['titre']} : {info['octets'] / 1e9:.2f} Go", flush=True)
        telecharger(info["url"], DATA / f"{cle}.parquet")
    date_extraction = f["unites"]["titre"].rsplit("- ", 1)[-1]
    mois = {"janvier": 1, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "août": 8, "septembre": 9,
            "octobre": 10, "novembre": 11, "décembre": 12}
    j, m, a = date_extraction.split()
    date_iso = f"{int(a):04d}-{mois[m.lower()]:02d}-{int(j):02d}"
    con = duckdb.connect()
    con.execute("SET memory_limit = '10GB'; SET preserve_insertion_order = false")
    t0 = time.perf_counter()
    r = construire(str(DATA / "unites.parquet"), str(DATA / "etablissements.parquet"), date_iso, con)
    r["survie"].to_parquet(DATA / "survie.parquet", index=False)
    r["flux"].to_parquet(DATA / "flux.parquet", index=False)
    meta = {"extraction": date_iso, "lignes": r["lignes"], "octets": sum(i["octets"] for i in f.values()),
            "secondes": round(time.perf_counter() - t0, 1)}
    (DATA / "meta.json").write_text(json.dumps(meta))
    print(json.dumps(meta), flush=True)


if __name__ == "__main__":
    main()
