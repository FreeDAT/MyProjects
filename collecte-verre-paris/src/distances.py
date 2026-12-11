"""Matrice des temps et distances de trajet entre tous les points de collecte et le dépôt (serveur OSRM).

Les coordonnées sont envoyées encodées en « polyline » pour que l'URL reste courte avec plus de mille points.
Prérequis : un serveur OSRM sur localhost:5000 (voir le workflow GitHub Actions).
Usage : python src/distances.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OSRM = "http://localhost:5000"
DEPOT = {"nom": "Dépôt hypothétique (porte d'Aubervilliers)", "lon": 2.3700, "lat": 48.8990}
BLOC = 150


def polyline(coords: list[tuple[float, float]]) -> str:
    """Encodage « polyline » de Google (précision 1e-5), coordonnées (lat, lon)."""
    sortie, prec = [], (0, 0)
    for lat, lon in coords:
        courant = (int(round(lat * 1e5)), int(round(lon * 1e5)))
        for v in (courant[0] - prec[0], courant[1] - prec[1]):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                sortie.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            sortie.append(chr(v + 63))
        prec = courant
    return "".join(sortie)


def matrice(lon: np.ndarray, lat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = len(lon)
    chemin = requests.utils.quote(polyline(list(zip(lat, lon))), safe="")
    duree, dist = np.zeros((n, n)), np.zeros((n, n))
    for debut in range(0, n, BLOC):
        sources = ";".join(map(str, range(debut, min(debut + BLOC, n))))
        r = requests.get(f"{OSRM}/table/v1/driving/polyline({chemin})", params={"sources": sources, "annotations": "duration,distance"}, timeout=300)
        r.raise_for_status()
        j = r.json()
        duree[debut:debut + BLOC] = np.array(j["durations"], dtype=float)
        dist[debut:debut + BLOC] = np.array(j["distances"], dtype=float)
    return duree, dist


def main() -> None:
    p = pd.read_csv(DATA / "points.csv")
    lon = np.r_[DEPOT["lon"], p["lon"].to_numpy()]
    lat = np.r_[DEPOT["lat"], p["lat"].to_numpy()]
    duree, dist = matrice(lon, lat)
    np.savez_compressed(DATA / "matrice.npz", duree=duree, distance=dist)
    print(f"Matrice {duree.shape}, trajet médian {np.median(dist[dist > 0]) / 1000:.1f} km")


if __name__ == "__main__":
    main()
