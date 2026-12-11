"""Isochrones en transports en commun à Marseille, calculées à partir du GTFS de la RTM.

Algorithme : Connection Scan Algorithm (CSA) sur les horaires réels d'un jour de semaine,
avec marche à pied en accès, en correspondance et en sortie.
Sorties : carte des temps de trajet, isochrones 15/30/45 min et indicateur d'accessibilité
(surface du territoire atteignable) pour plusieurs points de départ.

Usage :
    python src/isochrones.py                          # télécharge le GTFS RTM
    python src/isochrones.py --gtfs data/rtm_gtfs.zip --date 2026-03-10 --heure 08:00
"""
from __future__ import annotations

import argparse
import io
import json
import zipfile
from datetime import date, datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "outputs"
API = "https://transport.data.gouv.fr/api/datasets"
VITESSE_MARCHE = 4.5 / 3.6       # m/s
MARCHE_MAX_ACCES = 800           # m, accès et sortie
MARCHE_MAX_CORRESP = 300         # m, correspondance entre arrêts
TEMPS_MAX = 60 * 60              # s
ORIGINES = {
    "Vieux-Port": (43.2951, 5.3740),
    "Gare Saint-Charles": (43.3027, 5.3806),
    "Hôpital Nord": (43.3794, 5.3622),
    "Luminy": (43.2316, 5.4365),
}


# ---------- Données ----------
def telecharger_gtfs() -> Path:
    DATA.mkdir(exist_ok=True)
    cible = DATA / "rtm_gtfs.zip"
    if cible.exists():
        return cible
    jeux = requests.get(API, timeout=60).json()
    for jeu in jeux:
        if "aix-marseille" not in (jeu.get("title") or "").lower():
            continue
        for res in jeu.get("resources", []):
            # Le jeu « Réseaux urbains de la Métropole Aix-Marseille-Provence » contient une ressource « GTFS RTM »
            if (res.get("format") or "").upper() == "GTFS" and "RTM" in (res.get("title") or ""):
                print("GTFS trouvé :", res["title"])
                cible.write_bytes(requests.get(res.get("original_url") or res["url"], timeout=120).content)
                return cible
    raise SystemExit("GTFS RTM introuvable : téléchargez-le sur transport.data.gouv.fr et passez --gtfs chemin.zip")


def lire(z: zipfile.ZipFile, nom: str, **kw) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(z.read(nom)), dtype=str, **kw)


def services_actifs(z: zipfile.ZipFile, jour: date) -> set[str]:
    noms = set(z.namelist())
    actifs: set[str] = set()
    j = jour.strftime("%Y%m%d")
    if "calendar.txt" in noms:
        cal = lire(z, "calendar.txt")
        jour_semaine = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"][jour.weekday()]
        ok = (cal[jour_semaine] == "1") & (cal["start_date"] <= j) & (cal["end_date"] >= j)
        actifs |= set(cal.loc[ok, "service_id"])
    if "calendar_dates.txt" in noms:
        cd = lire(z, "calendar_dates.txt")
        cd = cd[cd["date"] == j]
        actifs |= set(cd.loc[cd["exception_type"] == "1", "service_id"])
        actifs -= set(cd.loc[cd["exception_type"] == "2", "service_id"])
    return actifs


def en_secondes(h: pd.Series) -> np.ndarray:
    p = h.str.split(":", expand=True).astype(int)
    return (p[0] * 3600 + p[1] * 60 + p[2]).to_numpy()


def charger(gtfs: Path, jour: date):
    with zipfile.ZipFile(gtfs) as z:
        stops = lire(z, "stops.txt")
        if "location_type" in stops:  # colonne facultative : 0 ou vide = arrêt où l'on monte
            stops = stops[stops["location_type"].fillna("0").isin(["0", ""])]
        stops = stops.copy()
        stops[["stop_lat", "stop_lon"]] = stops[["stop_lat", "stop_lon"]].astype(float)
        trips = lire(z, "trips.txt")
        trips = trips[trips["service_id"].isin(services_actifs(z, jour))]
        if trips.empty:
            raise SystemExit(f"Aucun service le {jour} : choisissez une date couverte par le GTFS (--date).")
        st = lire(z, "stop_times.txt", usecols=["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"])
    st = st[st["trip_id"].isin(trips["trip_id"]) & st["stop_id"].isin(stops["stop_id"])].copy()
    st["stop_sequence"] = st["stop_sequence"].astype(int)
    st = st.sort_values(["trip_id", "stop_sequence"])
    st["dep"], st["arr"] = en_secondes(st["departure_time"]), en_secondes(st["arrival_time"])
    # Connexions élémentaires : arrêt i -> arrêt i+1 d'une même course
    nxt = st.groupby("trip_id").shift(-1)
    conn = pd.DataFrame({"trip": st["trip_id"], "de": st["stop_id"], "a": nxt["stop_id"],
                         "dep": st["dep"], "arr": nxt["arr"]}).dropna()
    conn = conn.sort_values("dep").reset_index(drop=True)
    return stops.reset_index(drop=True), conn


# ---------- Géométrie ----------
def projeter(lat, lon, lat0=43.3):
    """Projection équirectangulaire locale en mètres (suffisante à l'échelle d'une ville)."""
    return np.c_[np.radians(lon) * 6371000 * np.cos(np.radians(lat0)), np.radians(lat) * 6371000]


# ---------- Connection Scan Algorithm ----------
def csa(stops, conn, xy_stops, origine, t0):
    idx = {s: i for i, s in enumerate(stops["stop_id"])}
    n = len(stops)
    arrivee = np.full(n, np.inf)
    arbre = cKDTree(xy_stops)
    xo = projeter(*origine)[0]
    for i in arbre.query_ball_point(xo, MARCHE_MAX_ACCES):
        arrivee[i] = t0 + np.linalg.norm(xy_stops[i] - xo) / VITESSE_MARCHE
    voisins = arbre.query_ball_tree(arbre, MARCHE_MAX_CORRESP)
    a_bord = set()
    de, a, dep, arr, trip = (conn["de"].map(idx).to_numpy(), conn["a"].map(idx).to_numpy(),
                            conn["dep"].to_numpy(), conn["arr"].to_numpy(), conn["trip"].to_numpy())
    debut = np.searchsorted(dep, t0)
    for k in range(debut, len(dep)):
        if dep[k] > t0 + TEMPS_MAX:
            break
        if trip[k] in a_bord or arrivee[de[k]] <= dep[k]:
            a_bord.add(trip[k])
            if arr[k] < arrivee[a[k]]:
                arrivee[a[k]] = arr[k]
                for v in voisins[a[k]]:  # correspondance à pied
                    t = arr[k] + np.linalg.norm(xy_stops[v] - xy_stops[a[k]]) / VITESSE_MARCHE
                    if t < arrivee[v]:
                        arrivee[v] = t
    return arrivee - t0


def temps_grille(temps_arrets, xy_stops, xy_grille, origine):
    """Temps vers chaque point de la grille : arrêt le plus favorable + marche, ou marche directe."""
    arbre = cKDTree(xy_stops)
    t = np.linalg.norm(xy_grille - projeter(*origine)[0], axis=1) / VITESSE_MARCHE
    for j, voisins in enumerate(arbre.query_ball_point(xy_grille, MARCHE_MAX_ACCES)):
        if voisins:
            v = np.array(voisins)
            t[j] = min(t[j], np.min(temps_arrets[v] + np.linalg.norm(xy_stops[v] - xy_grille[j], axis=1) / VITESSE_MARCHE))
    return t / 60


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--gtfs", type=Path)
    p.add_argument("--date", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date())
    p.add_argument("--heure", default="08:00")
    p.add_argument("--pas", type=int, default=200, help="pas de la grille en mètres")
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)

    gtfs = args.gtfs or telecharger_gtfs()
    jour = args.date or date.today()
    if args.date is None:  # prochain mardi, jour de semaine type
        jour = date.fromordinal(jour.toordinal() + (1 - jour.weekday()) % 7)
    h, m = map(int, args.heure.split(":"))
    t0 = h * 3600 + m * 60

    stops, conn = charger(gtfs, jour)
    print(f"{len(stops)} arrêts, {len(conn)} connexions le {jour}")
    xy_stops = projeter(stops["stop_lat"].to_numpy(), stops["stop_lon"].to_numpy())
    lat_min, lat_max = stops["stop_lat"].quantile([0.002, 0.998])
    lon_min, lon_max = stops["stop_lon"].quantile([0.002, 0.998])
    g = projeter(np.array([lat_min, lat_max]), np.array([lon_min, lon_max]))
    gx, gy = np.meshgrid(np.arange(g[0, 0], g[1, 0], args.pas), np.arange(g[0, 1], g[1, 1], args.pas))
    tous = np.c_[gx.ravel(), gy.ravel()]
    # On ne garde que les points à moins de 800 m d'un arrêt (zones urbanisées desservies)
    d, _ = cKDTree(xy_stops).query(tous)
    desservi = d <= MARCHE_MAX_ACCES
    xy_grille = tous[desservi]
    km2_cellule = (args.pas / 1000) ** 2

    indicateurs = {}
    fig, axes = plt.subplots(2, 2, figsize=(13, 12))
    for ax, (nom, origine) in zip(axes.ravel(), ORIGINES.items()):
        t_arrets = csa(stops, conn, xy_stops, origine, t0)
        t = temps_grille(t_arrets, xy_stops, xy_grille, origine)
        indicateurs[nom] = {f"km2_en_{s}_min": round(float((t <= s).sum() * km2_cellule), 1) for s in (15, 30, 45)}
        carte = np.full(len(tous), np.nan)
        carte[desservi] = t
        carte = carte.reshape(gx.shape)
        sc = ax.pcolormesh(gx, gy, np.clip(carte, 0, 60), cmap="magma_r", vmin=0, vmax=60, shading="nearest")
        ax.contour(gx, gy, carte, levels=[15, 30, 45], colors=["#0F766E", "#243B6B", "#6B7280"], linewidths=1.3)
        xo = projeter(*origine)[0]
        ax.plot(*xo, marker="*", color="red", markersize=14)
        ax.set_title(f"Depuis {nom} ({args.heure}) : {indicateurs[nom]['km2_en_30_min']} km² en 30 min")
        ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([]); ax.set_facecolor("#F3F4F6")
    fig.colorbar(sc, ax=axes, shrink=0.6, label="Temps de trajet (min) — contours : 15, 30 et 45 min")
    fig.suptitle(f"Isochrones en transports en commun RTM — {jour:%d/%m/%Y}, départ {args.heure}", fontsize=14)
    fig.savefig(OUT / "isochrones.png", dpi=150, bbox_inches="tight")

    (OUT / "indicateurs.json").write_text(json.dumps({"date": str(jour), "heure": args.heure, "origines": indicateurs},
                                                     ensure_ascii=False, indent=2))
    print(json.dumps(indicateurs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
