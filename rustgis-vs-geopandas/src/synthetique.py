"""Un petit jeu de données fictif, au format des vraies couches, pour les tests.

Quatre « arrondissements » carrés autour du Vieux-Port, un quadrillage de parcelles, des
bâtiments (dont certains à cheval sur deux arrondissements) et des adresses tirées au hasard.
Tout est construit en mètres (Lambert azimutale) puis écrit en WGS 84, comme les fichiers
d'Etalab et de la BAN.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
from shapely.geometry import Point, box

from moteurs import LAEA_MARSEILLE, Entrees


def fabriquer(dossier: Path, graine: int = 7, cote: float = 1000.0, pas: float = 100.0) -> Entrees:
    """Écrit les quatre couches dans `dossier` et rend leurs chemins."""
    rng = np.random.default_rng(graine)
    dossier.mkdir(parents=True, exist_ok=True)
    codes = ["13201", "13202", "13203", "13204"]

    arr = gpd.GeoDataFrame(
        {"code": codes, "nom": [f"Marseille {i}e" for i in range(1, 5)]},
        geometry=[box(0, 0, cote, cote), box(cote, 0, 2 * cote, cote), box(0, cote, cote, 2 * cote), box(cote, cote, 2 * cote, 2 * cote)],
        crs=LAEA_MARSEILLE,
    )

    parcelles, communes = [], []
    for x in np.arange(0, 2 * cote, pas):
        for y in np.arange(0, 2 * cote, pas):
            parcelles.append(box(x, y, x + pas, y + pas))
            communes.append(codes[int(x >= cote) + 2 * int(y >= cote)])
    par = gpd.GeoDataFrame({"id": [f"P{i:05d}" for i in range(len(parcelles))], "commune": communes}, geometry=parcelles, crs=LAEA_MARSEILLE)

    bat = []
    for _ in range(300):
        x, y = rng.uniform(20, 2 * cote - 60, 2)
        l, h = rng.uniform(8, 40, 2)
        bat.append(box(x, y, x + l, y + h))
    # Deux bâtiments à cheval sur la limite des arrondissements.
    bat += [box(cote - 10, 300, cote + 15, 320), box(500, cote - 8, 530, cote + 12)]
    bati = gpd.GeoDataFrame({"id": [f"B{i:05d}" for i in range(len(bat))]}, geometry=bat, crs=LAEA_MARSEILLE)

    # Adresses loin des limites de parcelles, pour que le point dans polygone soit sans ambiguïté.
    pts = []
    while len(pts) < 600:
        x, y = rng.uniform(1, 2 * cote - 1, 2)
        if min(x % pas, pas - x % pas, y % pas, pas - y % pas) > 0.5:
            pts.append(Point(x, y))
    adr = gpd.GeoDataFrame({"id": [f"A{i:05d}" for i in range(len(pts))]}, geometry=pts, crs=LAEA_MARSEILLE)

    entrees = Entrees(*(dossier / f"{n}.geojson" for n in ("batiments", "parcelles", "adresses", "arrondissements")))
    for g, chemin in ((bati, entrees.batiments), (par, entrees.parcelles), (adr, entrees.adresses), (arr, entrees.arrondissements)):
        g.to_crs(4326).to_file(chemin, driver="GeoJSON")
    return entrees
