"""Toutes les mesures horaires de toutes les stations Météo-France depuis 1950, résumées avec DuckDB.

Source : « Données climatologiques de base - horaires » (Météo-France, data.gouv.fr) : un fichier CSV compressé
par département et par décennie (plus « previous-2020-2024 » et « latest-2025-2026 », mis à jour chaque jour),
206 colonnes, une ligne par station et par heure (heure UTC).

Chaque fichier est téléchargé, lu par DuckDB (seules les colonnes utiles sont converties) puis supprimé. On garde :
- postes : nom, position, altitude, première et dernière mesure ;
- station × année : heures mesurées (année, été de juin à septembre), heures à 30 °C et plus, à 35 °C et plus,
  température moyenne, heures de chaleur humide (température humide ≥ 24 °C, formule de Stull) ;
- station × jour, de mai à septembre : TX du jour (de 6 h UTC à 6 h UTC le lendemain) et TN du jour (de 18 h UTC
  la veille à 18 h UTC), définitions de Météo-France, avec le nombre d'heures mesurées.

Les résumés sont mis en cache ; un fichier n'est relu que si Météo-France l'a modifié.

Usage : python src/donnees.py [--departements 13,75] [--depuis 1990]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import duckdb
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RES = DATA / "resumes"
API = "https://www.data.gouv.fr/api/1/datasets/donnees-climatologiques-de-base-horaires/"
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}
MOTIF = re.compile(r"H_(\w+?)_(?:previous-|latest-)?(\d{4})-(\d{4})\.csv\.gz$")


def ressources(depuis: int = 1950) -> list[dict]:
    r = requests.get(API, timeout=120, headers=ENTETES)
    r.raise_for_status()
    out = []
    for x in r.json()["resources"]:
        nom = x["url"].rsplit("/", 1)[-1]
        m = MOTIF.match(nom)
        if m and int(m.group(3)) >= depuis:
            out.append({"nom": nom, "url": x["url"], "departement": m.group(1), "debut": int(m.group(2)), "fin": int(m.group(3)),
                        "modifie": x.get("last_modified"), "octets": x.get("filesize")})
    return sorted(out, key=lambda x: -(x["octets"] or 0))           # les plus gros d'abord : meilleur équilibrage


# température humide (°C) d'après la température et l'humidité relative : Stull (2011)
TW = ("t * atan(0.151977 * sqrt(u + 8.313659)) + atan(t + u) - atan(u - 1.676331)"
      " + 0.00391838 * pow(u, 1.5) * atan(0.023101 * u) - 4.686035")


def resumer(fichier: str, con: duckdb.DuckDBPyConnection | None = None) -> dict:
    con = con or duckdb.connect()
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE h AS
        SELECT NUM_POSTE AS poste, NOM_USUEL AS nom, TRY_CAST(LAT AS DOUBLE) AS lat, TRY_CAST(LON AS DOUBLE) AS lon,
               TRY_CAST(ALTI AS DOUBLE) AS alti, strptime(AAAAMMJJHH, '%Y%m%d%H') AS ts,
               CASE WHEN TRY_CAST(T AS DOUBLE) BETWEEN -60 AND 55 THEN TRY_CAST(T AS DOUBLE) END AS t,
               CASE WHEN TRY_CAST(TX AS DOUBLE) BETWEEN -60 AND 55 THEN TRY_CAST(TX AS DOUBLE) END AS tx,
               CASE WHEN TRY_CAST(TN AS DOUBLE) BETWEEN -60 AND 55 THEN TRY_CAST(TN AS DOUBLE) END AS tn,
               CASE WHEN TRY_CAST(U AS DOUBLE) BETWEEN 1 AND 100 THEN TRY_CAST(U AS DOUBLE) END AS u
        FROM read_csv('{fichier}', delim = ';', header = true, all_varchar = true, quote = '"')
        WHERE AAAAMMJJHH IS NOT NULL
    """)
    lignes = con.execute("SELECT count(*) FROM h").fetchone()[0]
    postes = con.execute("""
        SELECT poste, any_value(nom) AS nom, avg(lat) AS lat, avg(lon) AS lon, avg(alti) AS alti FROM h GROUP BY 1
    """).fetchdf()
    annees = con.execute(f"""
        SELECT poste, year(ts) AS annee, count(t) AS n_t, count(t) FILTER (WHERE month(ts) BETWEEN 6 AND 9) AS n_t_ete,
               count_if(t >= 30) AS h30, count_if(t >= 35) AS h35, avg(t) AS t_moy,
               count(u) FILTER (WHERE t IS NOT NULL AND month(ts) BETWEEN 6 AND 9) AS n_tu_ete,
               count_if(t IS NOT NULL AND u IS NOT NULL AND ({TW}) >= 24) AS h_tw24,
               min(ts) AS premiere, max(ts) AS derniere
        FROM h GROUP BY ALL
    """).fetchdf()
    jours = con.execute("""
        WITH x AS (SELECT poste, CAST(ts - INTERVAL 6 HOUR AS DATE) AS jour, max(coalesce(tx, t)) AS tx, count(t) AS n_tx
                   FROM h GROUP BY ALL),
             n AS (SELECT poste, CAST(ts + INTERVAL 6 HOUR AS DATE) AS jour, min(coalesce(tn, t)) AS tn, count(t) AS n_tn
                   FROM h GROUP BY ALL)
        SELECT * FROM x FULL JOIN n USING (poste, jour) WHERE month(jour) BETWEEN 5 AND 9
    """).fetchdf()
    con.execute("DROP TABLE h")
    return {"lignes": int(lignes), "postes": postes, "annees": annees, "jours": jours}


def telecharger(url: str, chemin: Path) -> None:
    for essai in range(5):
        try:
            with requests.get(url, stream=True, timeout=(30, 300), headers=ENTETES) as r:
                r.raise_for_status()
                with open(chemin, "wb") as f:
                    for morceau in r.iter_content(8 << 20):
                        f.write(morceau)
            return
        except requests.RequestException as e:
            print(f"  nouvel essai ({e.__class__.__name__}) : {url}")
            time.sleep(10 * (essai + 1))
    raise RuntimeError(f"échec du téléchargement : {url}")


def traiter(res: dict, tmp: Path) -> dict:
    t0 = time.perf_counter()
    base = res["nom"].removesuffix(".csv.gz")
    f = tmp / res["nom"]
    telecharger(res["url"], f)
    taille = f.stat().st_size
    con = duckdb.connect()
    con.execute("SET threads = 2; SET memory_limit = '3GB'; SET preserve_insertion_order = false")
    try:
        r = resumer(str(f), con)
    finally:
        con.close()
        f.unlink(missing_ok=True)
    for cle in ("postes", "annees", "jours"):
        r[cle].assign(departement=res["departement"]).to_parquet(RES / f"{cle}_{base}.parquet", index=False)
    meta = {"nom": res["nom"], "departement": res["departement"], "modifie": res["modifie"], "lignes": r["lignes"],
            "octets": taille, "secondes": round(time.perf_counter() - t0, 1)}
    (RES / f"meta_{base}.json").write_text(json.dumps(meta))
    return meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--departements", default=None)
    ap.add_argument("--depuis", type=int, default=1950)
    ap.add_argument("--paralleles", type=int, default=4)
    args = ap.parse_args()
    RES.mkdir(parents=True, exist_ok=True)
    tout = ressources(args.depuis)
    if args.departements:
        tout = [r for r in tout if r["departement"] in args.departements.split(",")]
    a_faire = []
    for r in tout:
        meta = RES / f"meta_{r['nom'].removesuffix('.csv.gz')}.json"
        if not meta.exists() or json.loads(meta.read_text()).get("modifie") != r["modifie"]:
            a_faire.append(r)
    print(f"{len(tout)} fichiers depuis {args.depuis}, {sum(r['octets'] or 0 for r in tout) / 1e9:.1f} Go compressés ; "
          f"{len(a_faire)} à lire ({sum(r['octets'] or 0 for r in a_faire) / 1e9:.1f} Go)", flush=True)
    debut, erreurs = time.perf_counter(), []
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as tmp, ThreadPoolExecutor(args.paralleles) as pool:
        futurs = {pool.submit(traiter, r, Path(tmp)): r["nom"] for r in a_faire}
        for i, f in enumerate(as_completed(futurs), 1):
            try:
                m = f.result()
                print(f"[{i}/{len(a_faire)}] {m['nom']} : {m['lignes']:,} lignes, {m['octets'] / 1e6:,.0f} Mo, {m['secondes']} s "
                      f"({(time.perf_counter() - debut) / 60:.0f} min)", flush=True)
            except Exception as e:
                erreurs.append(f"{futurs[f]} : {e}")
                print(f"[{i}/{len(a_faire)}] ÉCHEC {futurs[f]} : {e}", flush=True)
    metas = [json.loads(p.read_text()) for p in RES.glob("meta_*.json")]
    print(f"{len(metas)} fichiers résumés, {sum(m['lignes'] for m in metas):,} lignes horaires ; {len(erreurs)} échecs")
    for e in erreurs:
        print("  ", e)


if __name__ == "__main__":
    main()
