"""Génère le tableau de bord interactif docs/index.html (publiable avec GitHub Pages).

Les temps de trajet sont pré-calculés depuis chaque station de métro et quelques lieux clés,
à 8 h et à 21 h, puis intégrés dans une page HTML autonome (sans dépendance externe).

Usage : python src/dashboard.py --gtfs data/rtm_gtfs.zip --date 2026-12-15
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from isochrones import MARCHE_MAX_ACCES, ORIGINES, charger, csa, projeter, telecharger_gtfs, temps_grille

ROOT = Path(__file__).resolve().parents[1]
HEURES = (8, 21)
PAS = 200


def stations_metro(gtfs: Path, stops: pd.DataFrame) -> dict[str, tuple[float, float]]:
    with zipfile.ZipFile(gtfs) as z:
        lire = lambda n: pd.read_csv(io.BytesIO(z.read(n)), dtype=str)
        routes, trips = lire("routes.txt"), lire("trips.txt")
        metro = trips[trips["route_id"].isin(routes.loc[routes["route_type"] == "1", "route_id"])]["trip_id"]
        st = pd.read_csv(io.BytesIO(z.read("stop_times.txt")), dtype=str, usecols=["trip_id", "stop_id"])
    ids = st.loc[st["trip_id"].isin(set(metro)), "stop_id"].unique()
    s = stops[stops["stop_id"].isin(ids)]
    s = s.groupby("stop_name")[["stop_lat", "stop_lon"]].mean()
    return {f"Métro {nom.title()}": (r.stop_lat, r.stop_lon) for nom, r in s.iterrows()}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--gtfs", type=Path)
    p.add_argument("--date", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), required=True)
    args = p.parse_args()
    gtfs = args.gtfs or telecharger_gtfs()
    stops, conn = charger(gtfs, args.date)
    xy_stops = projeter(stops["stop_lat"].to_numpy(), stops["stop_lon"].to_numpy())

    lat0, lat1 = stops["stop_lat"].quantile([0.002, 0.998])
    lon0, lon1 = stops["stop_lon"].quantile([0.002, 0.998])
    g = projeter(np.array([lat0, lat1]), np.array([lon0, lon1]))
    xs, ys = np.arange(g[0, 0], g[1, 0], PAS), np.arange(g[0, 1], g[1, 1], PAS)
    gx, gy = np.meshgrid(xs, ys)
    tous = np.c_[gx.ravel(), gy.ravel()]
    desservi = cKDTree(xy_stops).query(tous)[0] <= MARCHE_MAX_ACCES
    grille = tous[desservi]
    idx = np.flatnonzero(desservi)

    origines = {**ORIGINES, **stations_metro(gtfs, stops)}
    donnees = {}
    for nom, o in origines.items():
        for h in HEURES:
            t = temps_grille(csa(stops, conn, xy_stops, o, h * 3600), xy_stops, grille, o)
            minutes = np.where(np.isfinite(t), np.clip(np.ceil(t), 0, 254), 255).astype(np.uint8)
            donnees[f"{nom}|{h}"] = base64.b64encode(minutes.tobytes()).decode()
        print(nom)

    xo = {nom: ((projeter(*o)[0][0] - xs[0]) / PAS, (ys[-1] - projeter(*o)[0][1]) / PAS) for nom, o in origines.items()}
    payload = {"largeur": len(xs), "hauteur": len(ys), "cellules": idx.tolist(), "heures": HEURES,
               "origines": {k: [round(v[0], 1), round(v[1], 1)] for k, v in xo.items()},
               "temps": donnees, "date": args.date.strftime("%d/%m/%Y"), "km2": (PAS / 1000) ** 2}
    html = (ROOT / "src" / "dashboard_template.html").read_text(encoding="utf-8")
    sortie = ROOT / "docs" / "index.html"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(html.replace("/*__DONNEES__*/null", json.dumps(payload, ensure_ascii=False)), encoding="utf-8")
    print("Tableau de bord :", sortie, f"({sortie.stat().st_size / 1e6:.1f} Mo)")


if __name__ == "__main__":
    main()
