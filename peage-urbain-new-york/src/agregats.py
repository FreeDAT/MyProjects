"""Tous les trajets en taxi et en VTC de New York depuis 2009, résumés avec DuckDB.

Les fichiers mensuels de la Taxi & Limousine Commission (format Parquet) sont téléchargés un par un, résumés par
DuckDB puis supprimés : plusieurs milliards de lignes passent ainsi sur une petite machine. Pour chaque fichier on
garde des agrégats :

- quotidiens : jour × heure × catégorie de départ × catégorie d'arrivée (zone de péage, reste de Manhattan, autres
  arrondissements, aéroports), avec le nombre de trajets, le nombre et le montant des péages, la distance et la durée
  des trajets plausibles (pour les vitesses), le prix et les pourboires ;
- mensuels par zone de taxi : départs, arrivées, et vitesse des trajets internes à Manhattan.

Services : taxis jaunes (depuis 2009), taxis verts (depuis 2014), VTC à grand volume : Uber, Lyft... (depuis 2019).
Les noms de colonnes ont changé au fil des années : ils sont détectés fichier par fichier.

Les agrégats déjà calculés (data/agregats/) sont réutilisés ; seuls les mois manquants et les quatre derniers mois
publiés (que la TLC peut compléter) sont recalculés.

Usage : python src/agregats.py [--services yellow,fhvhv] [--depuis 2023-01]
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "outputs"
AGR = DATA / "agregats"
URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/{service}_tripdata_{mois}.parquet"
DEBUT = {"yellow": "2009-01", "green": "2014-01", "fhvhv": "2019-02"}
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}

# noms possibles des colonnes utiles, du plus récent au plus ancien
COLONNES = {
    "depart": ["tpep_pickup_datetime", "lpep_pickup_datetime", "pickup_datetime", "trip_pickup_datetime"],
    "arrivee": ["tpep_dropoff_datetime", "lpep_dropoff_datetime", "dropoff_datetime", "trip_dropoff_datetime"],
    "duree": ["trip_time"],
    "distance": ["trip_distance", "trip_miles"],
    "pu": ["pulocationid"],
    "do": ["dolocationid"],
    "peage": ["cbd_congestion_fee"],
    "prix": ["fare_amount", "base_passenger_fare", "fare_amt"],
    "pourboire": ["tip_amount", "tips", "tip_amt"],
}
# trajet plausible pour calculer une vitesse : 1 min à 3 h, 0,1 à 50 miles, 1 à 60 mph
VALIDE = "duree BETWEEN 60 AND 10800 AND dist BETWEEN 0.1 AND 50 AND dist / (duree / 3600.0) BETWEEN 1 AND 60"


def mois_entre(debut: str, fin: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(debut, fin, freq="M")]


def colonnes(con: duckdb.DuckDBPyConnection, fichier: str) -> dict[str, str | None]:
    """Nom réel de chaque colonne utile dans ce fichier (None si absente)."""
    reelles = {c.lower(): c for c in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{fichier}')").fetchdf()["column_name"]}
    return {cle: next((reelles[n] for n in noms if n in reelles), None) for cle, noms in COLONNES.items()}


def _q(nom: str | None, defaut: str = "NULL") -> str:
    return f'"{nom}"' if nom else defaut


def requete_trajets(fichier: str, c: dict, mois: str) -> str:
    """Trajets du mois avec catégories de départ et d'arrivée (table `zones` : id → cat)."""
    debut = pd.Period(mois, "M").start_time.date()
    fin = (pd.Period(mois, "M") + 1).start_time.date()
    if c["duree"]:
        duree = f'TRY_CAST({_q(c["duree"])} AS DOUBLE)'
    else:
        duree = (f'epoch(TRY_CAST({_q(c["arrivee"])} AS TIMESTAMP)) - epoch(TRY_CAST({_q(c["depart"])} AS TIMESTAMP))'
                 if c["arrivee"] else "NULL")
    return f"""
        WITH brut AS (
            SELECT TRY_CAST({_q(c['depart'])} AS TIMESTAMP) AS ts,
                   CAST({duree} AS DOUBLE) AS duree,
                   TRY_CAST({_q(c['distance'])} AS DOUBLE) AS dist,
                   TRY_CAST({_q(c['pu'])} AS INTEGER) AS pu,
                   TRY_CAST({_q(c['do'])} AS INTEGER) AS do_,
                   coalesce(TRY_CAST({_q(c['peage'])} AS DOUBLE), 0) AS peage,
                   TRY_CAST({_q(c['prix'])} AS DOUBLE) AS prix,
                   TRY_CAST({_q(c['pourboire'])} AS DOUBLE) AS pourboire
            FROM read_parquet('{fichier}')
        )
        SELECT b.*, coalesce(zp.cat, 'X') AS o, coalesce(zd.cat, 'X') AS d,
               ({VALIDE}) AS valide
        FROM brut b LEFT JOIN zones zp ON b.pu = zp.id LEFT JOIN zones zd ON b.do_ = zd.id
        WHERE ts >= DATE '{debut}' AND ts < DATE '{fin}'
    """


def agreger_fichier(fichier: str, mois: str, zones: pd.DataFrame, con: duckdb.DuckDBPyConnection | None = None) -> dict:
    """Agrégats quotidiens et mensuels d'un fichier de trajets. Retourne aussi le nombre de lignes lues."""
    con = con or duckdb.connect()
    con.register("zones", zones[["id", "cat"]])
    c = colonnes(con, fichier)
    if not c["depart"]:
        raise ValueError(f"pas de colonne de date de départ dans {fichier}")
    lignes = con.execute(f"SELECT count(*) FROM read_parquet('{fichier}')").fetchone()[0]
    con.execute(f"CREATE OR REPLACE TEMP TABLE t AS {requete_trajets(fichier, c, mois)}")
    quotidien = con.execute("""
        SELECT CAST(ts AS DATE) AS jour, hour(ts) AS heure, o, d,
               count(*) AS n, count_if(peage > 0) AS n_peage, sum(peage) AS peage,
               count_if(valide) AS n_valides, sum(dist) FILTER (WHERE valide) AS dist_valides,
               sum(duree) FILTER (WHERE valide) AS duree_valides,
               sum(prix) AS prix, sum(pourboire) AS pourboire
        FROM t GROUP BY ALL
    """).fetchdf()
    zones_mois = con.execute("""
        WITH dep AS (SELECT pu AS zone, count(*) AS departs, count_if(peage > 0) AS departs_peage,
                            count_if(valide AND o IN ('Z', 'M') AND d IN ('Z', 'M')) AS n_valides_manhattan,
                            sum(dist) FILTER (WHERE valide AND o IN ('Z', 'M') AND d IN ('Z', 'M')) AS dist_manhattan,
                            sum(duree) FILTER (WHERE valide AND o IN ('Z', 'M') AND d IN ('Z', 'M')) AS duree_manhattan
                     FROM t WHERE pu IS NOT NULL GROUP BY pu),
             arr AS (SELECT do_ AS zone, count(*) AS arrivees FROM t WHERE do_ IS NOT NULL GROUP BY do_),
             intra AS (SELECT pu AS zone, count(*) AS n_intra, count_if(peage > 0) AS n_intra_peage
                       FROM t WHERE pu = do_ GROUP BY pu)
        SELECT * FROM dep FULL JOIN arr USING (zone) FULL JOIN intra USING (zone)
    """).fetchdf()
    con.execute("DROP TABLE t")
    return {"quotidien": quotidien, "zones": zones_mois, "lignes": int(lignes), "colonnes": c}


def disponible(service: str, mois: str) -> bool:
    for essai in range(3):
        try:
            r = requests.head(URL.format(service=service, mois=mois), timeout=30, headers=ENTETES)
            return r.status_code == 200
        except requests.RequestException:
            time.sleep(5 * (essai + 1))
    return False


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


def traiter(service: str, mois: str, zones: pd.DataFrame, tmp: Path) -> dict:
    t0 = time.perf_counter()
    f = tmp / f"{service}_{mois}.parquet"
    telecharger(URL.format(service=service, mois=mois), f)
    taille = f.stat().st_size
    con = duckdb.connect()
    con.execute("SET threads = 2; SET memory_limit = '3GB'; SET preserve_insertion_order = false")
    try:
        r = agreger_fichier(str(f), mois, zones, con)
    finally:
        con.close()
        f.unlink(missing_ok=True)
    r["quotidien"].assign(service=service).to_parquet(AGR / f"quotidien_{service}_{mois}.parquet", index=False)
    r["zones"].assign(service=service, mois=mois).to_parquet(AGR / f"zones_{service}_{mois}.parquet", index=False)
    meta = {"service": service, "mois": mois, "lignes": r["lignes"], "trajets_du_mois": int(r["quotidien"]["n"].sum()),
            "octets": taille, "secondes": round(time.perf_counter() - t0, 1), "colonnes": r["colonnes"]}
    (AGR / f"meta_{service}_{mois}.json").write_text(json.dumps(meta))
    return meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--services", default="yellow,green,fhvhv")
    ap.add_argument("--depuis", default=None, help="premier mois à traiter (AAAA-MM), pour un essai rapide")
    ap.add_argument("--paralleles", type=int, default=3)
    args = ap.parse_args()
    AGR.mkdir(parents=True, exist_ok=True)
    zones = pd.read_csv(OUT / "zones.csv")
    aujourdhui = date.today().strftime("%Y-%m")
    taches = []
    for s in args.services.split(","):
        tous = mois_entre(max(DEBUT[s], args.depuis or DEBUT[s]), aujourdhui)
        # mois publiés : on cherche le dernier en remontant depuis aujourd'hui
        dernier = next((m for m in reversed(tous[-8:]) if disponible(s, m)), None)
        publies = tous[: tous.index(dernier) + 1] if dernier else tous[:-8]
        recents = set(publies[-4:])
        for m in publies:
            if m in recents or not (AGR / f"meta_{s}_{m}.json").exists():
                taches.append((s, m))
        print(f"{s} : {len(publies)} mois publiés jusqu'à {publies[-1] if publies else '?'}, {sum(t[0] == s for t in taches)} à calculer")
    debut = time.perf_counter()
    erreurs = []
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as tmp, ThreadPoolExecutor(args.paralleles) as pool:
        futurs = {pool.submit(traiter, s, m, zones, Path(tmp)): (s, m) for s, m in taches}
        for i, f in enumerate(as_completed(futurs), 1):
            s, m = futurs[f]
            try:
                meta = f.result()
                print(f"[{i}/{len(taches)}] {s} {m} : {meta['lignes']:,} lignes, {meta['octets'] / 1e6:,.0f} Mo, {meta['secondes']} s"
                      f" ({(time.perf_counter() - debut) / 60:.0f} min)", flush=True)
            except Exception as e:                                   # un mois en échec n'arrête pas les autres
                erreurs.append((s, m))
                print(f"[{i}/{len(taches)}] ÉCHEC {s} {m} : {e}", flush=True)
        # deuxième passage, un fichier à la fois, pour les échecs (le plus souvent un téléchargement interrompu)
        reste = []
        for s, m in erreurs:
            time.sleep(30)
            try:
                meta = traiter(s, m, zones, Path(tmp))
                print(f"repris : {s} {m} ({meta['lignes']:,} lignes)", flush=True)
            except Exception as e:
                reste.append(f"{s} {m} : {e}")
        erreurs = reste
    metas = [json.loads(p.read_text()) for p in sorted(AGR.glob("meta_*.json"))]
    total = sum(m["lignes"] for m in metas)
    print(f"{len(metas)} fichiers résumés, {total:,} lignes au total ; {len(erreurs)} échecs")
    for e in erreurs:
        print("  ", e)


if __name__ == "__main__":
    main()
