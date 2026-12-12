"""Données : carreaux de 200 m de l'Insee (Filosofi 2021) à Marseille, modèle numérique de hauteur du LiDAR HD de l'IGN
et emprises des bâtiments de la BD TOPO, par tuiles d'un kilomètre.

Chaque tuile LiDAR (1 000 × 1 000 pixels d'un mètre) est réduite tout de suite à des sommes par carreau : pixels valides,
bâtis, arborés (au moins 3 m de haut hors bâtiments), végétation basse ou objets bas, sol libre, hauteur cumulée du bâti.
Les tuiles brutes ne sont pas gardées : seules ces sommes, quelques kilo-octets par tuile, sont mises en cache.
"""
from __future__ import annotations

import io
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from PIL import Image, ImageDraw
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TUILES = DATA / "tuiles"
WMS = "https://data.geopf.fr/wms-r"
WFS = "https://data.geopf.fr/wfs/ows"
COUCHE_MNH = "IGNF_LIDAR-HD_MNH_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93"
COUCHE_MNT = "ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES"
URL_CARREAUX = "https://www.insee.fr/fr/statistiques/fichier/8735162/Filosofi2021_carreaux_200m_csv.zip"
COTE = 1000                 # m, côté d'une tuile LiDAR
RES = 1.0                   # m par pixel
RES_MNT = 25.0              # m, relief grossier pour l'altitude et la distance à la mer
SEUIL_ARBRE = 3.0           # m : végétation haute hors bâtiments
SEUIL_BAS = 0.5             # m : en dessous, sol libre (voirie, places, pelouses, terre)
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}
VERS_3035 = Transformer.from_crs("EPSG:2154", "EPSG:3035", always_xy=True)
VERS_2154 = Transformer.from_crs("EPSG:3035", "EPSG:2154", always_xy=True)
MOTIF = r"N(\d+)E(\d+)"
COLONNES = ["idcar_200m", "idcar_1km", "i_est_200", "lcog_geo", "ind", "men", "men_pauv", "men_1ind", "men_prop", "ind_snv", "men_surf",
            "men_coll", "men_mais", "log_av45", "log_45_70", "log_70_90", "log_ap90", "log_inc", "log_soc", "ind_0_3", "ind_4_5",
            "ind_6_10", "ind_11_17", "ind_18_24", "ind_25_39", "ind_40_54", "ind_55_64", "ind_65_79", "ind_80p"]


def obtenir(url: str, params: dict | None = None, essais: int = 6, timeout: float = 180) -> requests.Response:
    for k in range(essais):
        try:
            r = requests.get(url, params=params, timeout=timeout, headers=ENTETES)
            if r.status_code in (200, 206):
                return r
            print("HTTP", r.status_code, url[:90])
        except requests.RequestException as e:
            print("erreur réseau :", type(e).__name__)
        time.sleep(4 * (k + 1))
    raise RuntimeError(f"échec : {url[:120]}")


# ---------- Carreaux de l'Insee ----------
def coin_sud_ouest(ids: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    ne = ids.str.extract(MOTIF).astype(float)
    return ne[1].to_numpy(), ne[0].to_numpy()                  # x (est), y (nord), EPSG:3035


def lire_filosofi(fichier: Path, prefixe: str = "132") -> pd.DataFrame:
    """Carreaux habités dont le code commune commence par 132 : les seize arrondissements de Marseille."""
    morceaux = []
    with zipfile.ZipFile(fichier) as z:
        for nom in [n for n in z.namelist() if n.lower().endswith(".csv")]:
            sep = ";" if b";" in z.open(nom).readline() else ","
            for ch in pd.read_csv(io.TextIOWrapper(z.open(nom), encoding="utf-8"), sep=sep, chunksize=500_000, dtype=str):
                ch.columns = [c.lower() for c in ch.columns]
                ch = ch[ch["idcar_200m"].str.startswith("CRS3035") & ch["lcog_geo"].fillna("").str.startswith(prefixe)]
                morceaux.append(ch[[c for c in COLONNES if c in ch.columns]])
    d = pd.concat(morceaux, ignore_index=True)
    for c in d.columns:
        if c not in ("idcar_200m", "idcar_1km", "lcog_geo"):
            d[c] = pd.to_numeric(d[c], errors="coerce")
    d["x3035"], d["y3035"] = coin_sud_ouest(d["idcar_200m"])
    d["arrondissement"] = d["lcog_geo"].str[:5]
    return d


def carreaux() -> pd.DataFrame:
    cible = DATA / "carreaux.parquet"
    if cible.exists():
        return pd.read_parquet(cible)
    f = DATA / "filosofi2021_200m.zip"
    if not f.exists():
        f.write_bytes(obtenir(URL_CARREAUX, timeout=900).content)
    d = lire_filosofi(f)
    d.to_parquet(cible, index=False)
    f.unlink()                                   # le fichier national n'est plus utile : le cache reste léger
    print(f"{len(d)} carreaux habités à Marseille, {d['ind'].sum():,.0f} habitants")
    return d


def tuiles_necessaires(c: pd.DataFrame) -> list[tuple[int, int]]:
    """Tuiles d'un kilomètre (Lambert-93) qui touchent l'emprise d'au moins un carreau, calculée sur ses quatre coins projetés."""
    xs, ys = [], []
    for dx in (0, 200):
        for dy in (0, 200):
            x, y = VERS_2154.transform(c["x3035"].to_numpy() + dx, c["y3035"].to_numpy() + dy)
            xs.append(np.asarray(x))
            ys.append(np.asarray(y))
    i0, i1 = np.floor(np.min(xs, axis=0) / COTE).astype(int), np.floor(np.max(xs, axis=0) / COTE).astype(int)
    j0, j1 = np.floor(np.min(ys, axis=0) / COTE).astype(int), np.floor(np.max(ys, axis=0) / COTE).astype(int)
    t = set()
    for a, b, c_, d in zip(i0, i1, j0, j1):
        t |= {(i, j) for i in range(a, b + 1) for j in range(c_, d + 1)}
    return sorted(t)


# ---------- LiDAR HD et BD TOPO ----------
def image_wms(couche: str, bbox: tuple[float, float, float, float], largeur: int, hauteur: int) -> np.ndarray:
    r = obtenir(WMS, {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": couche, "STYLES": "", "CRS": "EPSG:2154",
                      "BBOX": ",".join(f"{v:.1f}" for v in bbox), "WIDTH": largeur, "HEIGHT": hauteur, "FORMAT": "image/x-bil;bits=32"})
    if "bil" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"réponse inattendue : {r.text[:200]}")
    z = np.frombuffer(r.content, dtype="<f4").reshape(hauteur, largeur).copy()
    z[(z < -100) | (z > 5000)] = np.nan
    return z


def batiments_tuile(x0: float, y0: float, page: int = 5000) -> list[dict]:
    out, debut = [], 0
    while True:
        j = obtenir(WFS, {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": "BDTOPO_V3:batiment",
                          "outputFormat": "application/json", "srsName": "EPSG:2154", "count": page, "startIndex": debut,
                          "BBOX": f"{x0},{y0},{x0 + COTE},{y0 + COTE},EPSG:2154"}).json()
        f = j.get("features", [])
        out += f
        if len(f) < page:
            return out
        debut += page


def anneaux(geom: dict) -> list[list[list[list[float]]]]:
    if geom is None:
        return []
    return [geom["coordinates"]] if geom["type"] == "Polygon" else list(geom["coordinates"]) if geom["type"] == "MultiPolygon" else []


def rasteriser(batiments: list[dict], x0: float, y0: float, n: int = int(COTE / RES)) -> np.ndarray:
    """Numéro (à partir de 1) du bâtiment qui couvre chaque pixel, 0 hors bâti. Les cours intérieures (trous) sont remises à 0."""
    img = Image.new("I", (n, n), 0)
    d = ImageDraw.Draw(img)
    vers_px = lambda anneau: [((p[0] - x0) / RES, (y0 + COTE - p[1]) / RES) for p in anneau]
    trous = []
    for k, b in enumerate(batiments, start=1):
        for poly in anneaux(b.get("geometry")):
            if len(poly[0]) >= 3:
                d.polygon(vers_px(poly[0]), fill=k)
            trous += [vers_px(a) for a in poly[1:] if len(a) >= 3]
    for a in trous:
        d.polygon(a, fill=0)
    return np.asarray(img, dtype=np.int32)


def cle_carreau(x0: float, y0: float, n: int = int(COTE / RES)) -> np.ndarray:
    """Coin sud-ouest (EPSG:3035) du carreau de chaque pixel, codé x * 10^7 + y."""
    cols = x0 + RES * (np.arange(n) + 0.5)
    lignes = y0 + COTE - RES * (np.arange(n) + 0.5)
    X, Y = np.meshgrid(cols, lignes)
    ex, ny = VERS_3035.transform(X.ravel(), Y.ravel())
    return (np.floor(np.asarray(ex) / 200) * 200).astype(np.int64) * 10_000_000 + (np.floor(np.asarray(ny) / 200) * 200).astype(np.int64)


def resumer(h: np.ndarray, ident: np.ndarray, cle: np.ndarray) -> pd.DataFrame:
    """Sommes par carreau à partir de la hauteur (MNH) et du numéro de bâtiment de chaque pixel."""
    h, ident = h.ravel(), ident.ravel()
    valide = ~np.isnan(h)
    hz = np.where(valide, h, 0.0)
    bati = valide & (ident > 0)
    libre_de_bati = valide & ~bati
    classes = {"px": np.ones_like(valide), "valides": valide, "bati": bati,
               "arbre": libre_de_bati & (hz >= SEUIL_ARBRE), "bas": libre_de_bati & (hz >= SEUIL_BAS) & (hz < SEUIL_ARBRE),
               "libre": libre_de_bati & (hz < SEUIL_BAS), "bati_haut": bati & (hz >= 2.0)}
    u, inv = np.unique(cle, return_inverse=True)
    out = pd.DataFrame({"cle": u})
    for nom, m in classes.items():
        out[nom] = np.bincount(inv, weights=m.astype(float), minlength=len(u))
    out["h_bati"] = np.bincount(inv, weights=np.where(bati & (hz >= 2.0), hz, 0.0), minlength=len(u))
    out["h_arbre"] = np.bincount(inv, weights=np.where(classes["arbre"], hz, 0.0), minlength=len(u))
    return out


def hauteurs_batiments(h: np.ndarray, ident: np.ndarray, batiments: list[dict]) -> pd.DataFrame:
    """Hauteur LiDAR moyenne de chaque bâtiment (pixels d'au moins 2 m), à comparer à la hauteur de la BD TOPO."""
    h, ident = h.ravel(), ident.ravel()
    m = (ident > 0) & ~np.isnan(h) & (h >= 2.0)
    n = np.bincount(ident[m], minlength=len(batiments) + 1)
    s = np.bincount(ident[m], weights=h[m], minlength=len(batiments) + 1)
    p = [b["properties"] for b in batiments]
    return pd.DataFrame({"cleabs": [x.get("cleabs") for x in p], "hauteur_bdtopo": [x.get("hauteur") for x in p],
                         "usage": [x.get("usage_1") for x in p], "logements": [x.get("nombre_de_logements") for x in p],
                         "px": n[1:], "h_lidar": np.where(n[1:] > 0, s[1:] / np.maximum(n[1:], 1), np.nan)})


def traiter_tuile(i: int, j: int) -> str:
    f = TUILES / f"{i}_{j}.parquet"
    if f.exists():
        return "cache"
    x0, y0 = i * COTE, j * COTE
    n = int(COTE / RES)
    h = image_wms(COUCHE_MNH, (x0, y0, x0 + COTE, y0 + COTE), n, n)
    bats = batiments_tuile(x0, y0)
    ident = rasteriser(bats, x0, y0)
    r = resumer(h, ident, cle_carreau(x0, y0))
    r["tuile"] = f"{i}_{j}"
    r.to_parquet(f, index=False)
    hb = hauteurs_batiments(h, ident, bats)
    hb[hb.px > 0].to_parquet(TUILES / f"{i}_{j}_bat.parquet", index=False)
    return f"{np.isnan(h).mean():.0%} sans valeur, {len(bats)} bâtiments"


def relief(c: pd.DataFrame) -> None:
    """Relief à 25 m sur toute la commune, en une image : altitude moyenne du carreau et distance à la mer."""
    f = DATA / "relief.npz"
    if f.exists():
        return
    x, y = VERS_2154.transform(c["x3035"].to_numpy() + 100, c["y3035"].to_numpy() + 100)
    bbox = (np.floor(min(x) / 1000) * 1000 - 3000, np.floor(min(y) / 1000) * 1000 - 3000, np.ceil(max(x) / 1000) * 1000 + 3000, np.ceil(max(y) / 1000) * 1000 + 3000)
    w, hh = int((bbox[2] - bbox[0]) / RES_MNT), int((bbox[3] - bbox[1]) / RES_MNT)
    z = image_wms(COUCHE_MNT, bbox, w, hh)
    np.savez_compressed(f, z=z.astype(np.float32), bbox=np.array(bbox))
    print(f"relief {w} × {hh} pixels, {np.nanmin(z):.0f} à {np.nanmax(z):.0f} m")


def main() -> None:
    DATA.mkdir(exist_ok=True)
    TUILES.mkdir(exist_ok=True)
    c = carreaux()
    relief(c)
    liste = tuiles_necessaires(c)
    print(f"{len(liste)} tuiles LiDAR d'un kilomètre à traiter")
    echecs = []
    with ThreadPoolExecutor(4) as ex:
        futurs = {ex.submit(traiter_tuile, i, j): (i, j) for i, j in liste}
        for k, fu in enumerate(as_completed(futurs), 1):
            try:
                msg = fu.result()
            except Exception as e:                       # une tuile en échec est notée, les carreaux concernés seront signalés
                echecs.append(futurs[fu])
                msg = f"échec : {e}"[:160]
            if k % 20 == 0 or msg.startswith("échec"):
                print(f"{k}/{len(liste)} {futurs[fu]} {msg}")
    (DATA / "sources.json").write_text(json.dumps({"tuiles": len(liste), "echecs": echecs, "couche_mnh": COUCHE_MNH, "resolution_m": RES,
                                                   "date": time.strftime("%Y-%m-%d")}))
    print(f"{len(liste) - len(echecs)} tuiles traitées, {len(echecs)} en échec")


if __name__ == "__main__":
    main()
