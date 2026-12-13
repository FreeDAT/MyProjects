"""Ingestion des Demandes de valeurs foncières (DVF) de toute la France dans une base SQLite.

Les fichiers annuels (environ 4,7 millions de lignes chacun) sont lus par blocs pour tenir en
mémoire, puis agrégés au niveau de la mutation (une vente = une ligne), seule unité où le prix
a un sens : DVF répète la valeur foncière sur chaque lot et chaque parcelle d'une même vente.

Usage :
    python src/ingestion.py                         # télécharge et charge 2022 à 2025
    python src/ingestion.py --annees 2024 2025 --taille-bloc 500000
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "outputs"
DB = DATA / "dvf.sqlite"
API = "https://www.data.gouv.fr/api/1/datasets/demandes-de-valeurs-foncieres-geolocalisees/"
COLS = ["id_mutation", "date_mutation", "nature_mutation", "valeur_fonciere", "code_commune", "nom_commune",
        "code_departement", "type_local", "surface_reelle_bati", "nombre_pieces_principales",
        "surface_terrain", "longitude", "latitude"]
TYPES = {"id_mutation": "string", "code_commune": "string", "nom_commune": "string", "code_departement": "string",
         "nature_mutation": "category", "type_local": "category", "date_mutation": "string"}
LOGEMENTS = ("Appartement", "Maison")


def telecharger(annee: int) -> Path:
    cible = DATA / f"dvf-full-{annee}.csv.gz"
    if cible.exists():
        return cible
    jeu = requests.get(API, timeout=60).json()
    res = next(r for r in jeu["resources"] if r["title"].strip() == f"DVF {annee}")
    print(f"Téléchargement de {res['title']} ({res['filesize'] / 1e6:.0f} Mo)…")
    with requests.get(res["url"], stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(cible, "wb") as f:
            for morceau in r.iter_content(1 << 20):
                f.write(morceau)
    return cible


def agreger(bloc: pd.DataFrame) -> pd.DataFrame:
    """Agrège un bloc de lignes DVF au niveau de la mutation.

    Une mutation est une vente de logement si elle porte sur des appartements ou des maisons et
    aucun local d'activité ; les dépendances (caves, garages) et le terrain sont acceptés.
    """
    b = bloc
    est_logement = b["type_local"].isin(LOGEMENTS)
    surf_logement = b["surface_reelle_bati"].where(est_logement, 0)
    g = b.assign(
        n_appart=(b["type_local"] == "Appartement").astype("int16"),
        n_maison=(b["type_local"] == "Maison").astype("int16"),
        n_local=(b["type_local"] == "Local industriel. commercial ou assimilé").astype("int16"),
        surface_logement=surf_logement,
        pieces=b["nombre_pieces_principales"].where(est_logement, 0),
    ).groupby("id_mutation", sort=False)
    m = g.agg(date=("date_mutation", "first"), nature=("nature_mutation", "first"), valeur=("valeur_fonciere", "first"),
              code_commune=("code_commune", "first"), commune=("nom_commune", "first"), dep=("code_departement", "first"),
              n_appart=("n_appart", "sum"), n_maison=("n_maison", "sum"), n_local=("n_local", "sum"),
              surface=("surface_logement", "sum"), pieces=("pieces", "sum"), terrain=("surface_terrain", "sum"),
              lon=("longitude", "mean"), lat=("latitude", "mean"), lignes=("date_mutation", "size"))
    return m.reset_index()


def charger(fichiers: list[Path], taille_bloc: int) -> dict:
    DATA.mkdir(exist_ok=True)
    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    con.execute("PRAGMA journal_mode=OFF"); con.execute("PRAGMA synchronous=OFF")
    stats = {"fichiers": [], "lignes_lues": 0}
    debut = time.perf_counter()
    reste = None  # une mutation peut être coupée entre deux blocs : on reporte la dernière
    for fichier in fichiers:
        t0, n = time.perf_counter(), 0
        for bloc in pd.read_csv(fichier, usecols=COLS, dtype=TYPES, chunksize=taille_bloc, low_memory=False):
            n += len(bloc)
            if reste is not None:
                bloc = pd.concat([reste, bloc], ignore_index=True)
            dernier = bloc["id_mutation"].iloc[-1]
            reste, bloc = bloc[bloc["id_mutation"] == dernier], bloc[bloc["id_mutation"] != dernier]
            agreger(bloc).to_sql("mutations", con, if_exists="append", index=False)
        duree = time.perf_counter() - t0
        stats["fichiers"].append({"fichier": fichier.name, "lignes": n, "secondes": round(duree, 1),
                                  "lignes_par_seconde": round(n / duree)})
        stats["lignes_lues"] += n
        print(f"{fichier.name}: {n:,} lignes en {duree:.0f} s ({n / duree:,.0f} lignes/s)")
    if reste is not None and len(reste):
        agreger(reste).to_sql("mutations", con, if_exists="append", index=False)

    # Table des ventes de logements, prête pour l'analyse
    con.executescript("""
        DROP TABLE IF EXISTS ventes_logement;
        CREATE TABLE ventes_logement AS
        SELECT id_mutation, date, CAST(SUBSTR(date, 1, 4) AS INTEGER) AS annee,
               CAST((CAST(SUBSTR(date, 6, 2) AS INTEGER) + 2) / 3 AS INTEGER) AS trimestre,
               dep, code_commune, commune, valeur, surface, pieces, lon, lat,
               CASE WHEN n_appart > 0 AND n_maison = 0 THEN 'Appartement'
                    WHEN n_maison > 0 AND n_appart = 0 THEN 'Maison' ELSE 'Mixte' END AS type,
               n_appart + n_maison AS n_logements,
               valeur / surface AS prix_m2
        FROM mutations
        WHERE nature IN ('Vente', 'Vente en l''état futur d''achèvement')
          AND n_local = 0 AND (n_appart + n_maison) >= 1
          AND valeur > 0 AND surface > 0;
        CREATE INDEX i_vl_annee ON ventes_logement(annee, dep);
        CREATE INDEX i_vl_commune ON ventes_logement(code_commune, annee);
        CREATE INDEX i_mut_id ON mutations(id_mutation);
    """)
    stats["secondes_totales"] = round(time.perf_counter() - debut, 1)
    stats["mutations"] = con.execute("SELECT COUNT(*) FROM mutations").fetchone()[0]
    stats["ventes_logement"] = con.execute("SELECT COUNT(*) FROM ventes_logement").fetchone()[0]
    con.close()
    stats["taille_base_mo"] = round(DB.stat().st_size / 1e6)
    return stats


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--annees", nargs="+", type=int, default=[2022, 2023, 2024, 2025])
    p.add_argument("--taille-bloc", type=int, default=500_000)
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)
    stats = charger([telecharger(a) for a in args.annees], args.taille_bloc)
    (OUT / "ingestion.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in stats.items() if k != "fichiers"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
