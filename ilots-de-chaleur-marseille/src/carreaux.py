"""Données INSEE au carreau de 200 m (Filosofi 2021) et rattachement des mesures satellites à chaque carreau.

Chaque carreau est identifié par son coin sud-ouest en projection européenne LAEA (EPSG:3035), par exemple
« CRS3035RES200mN2236800E3962400 ». On échantillonne les rasters en 9 points répartis dans le carreau.

Usage : python src/carreaux.py
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
URL = "https://www.insee.fr/fr/statistiques/fichier/8735162/Filosofi2021_carreaux_200m_csv.zip"
MOTIF = re.compile(r"N(\d+)E(\d+)")


def telecharger() -> Path:
    f = DATA / "filosofi2021_200m.zip"
    if not f.exists():
        r = requests.get(URL, timeout=600, headers={"User-Agent": "Mozilla/5.0 (projet data open source)"})
        r.raise_for_status()
        f.write_bytes(r.content)
    return f


def coin_sud_ouest(ids: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    nord_est = ids.str.extract(MOTIF).astype(float)
    return nord_est[1].to_numpy(), nord_est[0].to_numpy()        # x (est), y (nord) en EPSG:3035


def lire_filosofi(fichier: Path, zone: tuple[float, float, float, float]) -> pd.DataFrame:
    vers_laea = Transformer.from_crs("EPSG:4326", "EPSG:3035", always_xy=True)
    xs, ys = vers_laea.transform([zone[0], zone[2], zone[0], zone[2]], [zone[1], zone[1], zone[3], zone[3]])
    morceaux = []
    with zipfile.ZipFile(fichier) as z:
        for nom in [n for n in z.namelist() if n.lower().endswith(".csv")]:
            print("Fichier :", nom)
            sep = ";" if b";" in z.open(nom).readline() else ","
            for ch in pd.read_csv(io.TextIOWrapper(z.open(nom), encoding="utf-8"), sep=sep, chunksize=500_000, dtype=str):
                ch.columns = [c.lower() for c in ch.columns]
                ch = ch[ch["idcar_200m"].str.startswith("CRS3035")]       # métropole (les DOM sont dans d'autres projections)
                x, y = coin_sud_ouest(ch["idcar_200m"])
                dedans = (x >= min(xs) - 200) & (x <= max(xs)) & (y >= min(ys) - 200) & (y <= max(ys))
                morceaux.append(ch[dedans])
    d = pd.concat(morceaux, ignore_index=True)
    for c in d.columns:
        if c not in ("idcar_200m", "idcar_1km", "idcar_nat", "lcog_geo"):
            d[c] = pd.to_numeric(d[c], errors="coerce")
    d["x3035"], d["y3035"] = coin_sud_ouest(d["idcar_200m"])
    print(f"{len(d)} carreaux habités dans la zone, {d['ind'].sum():,.0f} habitants")
    return d


def echantillonner(d: pd.DataFrame, rasters: dict, transform: np.ndarray, crs: str) -> pd.DataFrame:
    """Moyenne de chaque raster sur 9 points du carreau (pas de 67 m), après passage en UTM."""
    vers_utm = Transformer.from_crs("EPSG:3035", crs, always_xy=True)
    a, b, c, dd, e, f = transform
    pas = np.array([200 / 6, 100, 200 - 200 / 6])
    gx, gy = np.meshgrid(pas, pas)
    px = (d["x3035"].to_numpy()[:, None] + gx.ravel()[None, :]).ravel()
    py = (d["y3035"].to_numpy()[:, None] + gy.ravel()[None, :]).ravel()
    ux, uy = vers_utm.transform(px, py)
    col = np.floor((np.asarray(ux) - c) / a).astype(int)
    lig = np.floor((np.asarray(uy) - f) / e).astype(int)
    out = d.copy()
    for nom, r in rasters.items():
        ok = (lig >= 0) & (lig < r.shape[0]) & (col >= 0) & (col < r.shape[1])
        v = np.full(len(px), np.nan)
        v[ok] = r[lig[ok], col[ok]]
        out[nom] = np.nanmean(v.reshape(len(d), 9), axis=1) if r.dtype != bool else v.reshape(len(d), 9).mean(axis=1)
    return out


def main() -> None:
    meta = json.loads((DATA / "scenes.json").read_text())
    r = np.load(DATA / "rasters.npz")
    rasters = {k: r[k] for k in ("ecart_temperature", "temperature", "ndvi", "ndbi", "altitude")}
    rasters["eau"] = r["eau"].astype(float)
    d = echantillonner(lire_filosofi(telecharger(), tuple(meta["zone"])), rasters, r["transform"], meta["crs"])
    d.to_csv(DATA / "carreaux.csv.gz", index=False)


if __name__ == "__main__":
    main()
