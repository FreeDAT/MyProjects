"""Évolution de la végétation à Marseille par images satellites Sentinel-2 (programme Copernicus).

1. Recherche des images d'été peu nuageuses via le catalogue STAC de Microsoft Planetary Computer
2. Lecture des seules bandes utiles (rouge B04, proche infrarouge B08, classification de scène SCL)
   sur l'emprise de Marseille, directement dans les fichiers distants (Cloud Optimized GeoTIFF)
3. Masquage des nuages, ombres et eau, puis composite médian de l'indice de végétation NDVI par année
4. Comparaison entre années : surfaces végétalisées, pertes et gains, zones les plus touchées

Usage : python src/ndvi.py --annees 2017 2025
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import planetary_computer
import pystac_client
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parents[1]
OUT, DOCS = ROOT / "outputs", ROOT / "docs"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
ZONE = (5.28, 43.19, 5.56, 43.40)          # Marseille et ses massifs (lon/lat)
CRS = "EPSG:32631"                          # UTM 31N, projection native des tuiles Sentinel-2 de la zone
RESOLUTION = 10                             # mètres
SCL_VALIDES = [4, 5, 7]                     # végétation, sol nu, non classé (on exclut nuages, ombres, eau, neige)
SEUIL_VEGETATION = 0.4
SEUIL_CHANGEMENT = 0.15
DECALAGE_BASELINE_4 = 1000
IMAGES_PAR_ANNEE = 16                       # la zone chevauche deux tuiles Sentinel-2 : on empile plusieurs dates et tuiles


def grille():
    xmin, ymin, xmax, ymax = transform_bounds("EPSG:4326", CRS, *ZONE)
    largeur, hauteur = int((xmax - xmin) / RESOLUTION), int((ymax - ymin) / RESOLUTION)
    return (xmin, ymin, xmax, ymax), (hauteur, largeur)


def chercher(annee: int, n: int = IMAGES_PAR_ANNEE):
    cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    items = list(cat.search(collections=["sentinel-2-l2a"], bbox=ZONE, datetime=f"{annee}-06-01/{annee}-08-31",
                            query={"eo:cloud_cover": {"lt": 10}}).items())
    items.sort(key=lambda it: it.properties["eo:cloud_cover"])
    return items, len(items)


def lire(href: str, bornes, forme, resampling=Resampling.nearest) -> np.ndarray:
    with rasterio.open(href) as src:
        fen = from_bounds(*bornes, transform=src.transform)
        return src.read(1, window=fen, out_shape=forme, boundless=True, fill_value=0, resampling=resampling).astype("float32")


def composite(annee: int) -> tuple[np.ndarray, list[dict]]:
    bornes, forme = grille()
    items, total = chercher(annee)
    piles, utilisees = [], []
    for it in items:
        rouge = lire(it.assets["B04"].href, bornes, forme)
        pir = lire(it.assets["B08"].href, bornes, forme)
        scl = lire(it.assets["SCL"].href, bornes, forme)
        presents = (rouge > 0) & (pir > 0)
        # Depuis la version 04.00 de la chaîne de traitement ESA (janvier 2022), les réflectances sont
        # décalées de +1 000 : sans correction, le NDVI des images récentes serait artificiellement bas.
        if float(it.properties.get("s2:processing_baseline", "0")) >= 4.0:
            rouge, pir = rouge - DECALAGE_BASELINE_4, pir - DECALAGE_BASELINE_4
        valide = np.isin(scl, SCL_VALIDES) & presents & (rouge > 0) & (pir > 0)
        print(f"  {it.id} epsg={it.properties.get('proj:epsg') or it.properties.get('proj:code')} couverture={(rouge > 0).mean():.2f} "
              f"valides={valide.mean():.2f} classes={np.unique(scl.astype(int), return_counts=True)}")
        if presents.mean() < 0.05:   # tuile qui ne recouvre presque pas la zone
            continue
        ndvi = np.where(valide, (pir - rouge) / (pir + rouge + 1e-6), np.nan)
        piles.append(ndvi)
        utilisees.append({"baseline": it.properties.get("s2:processing_baseline"), "id": it.id, "date": it.properties["datetime"][:10], "nuages_%": round(it.properties["eo:cloud_cover"], 2),
                          "pixels_valides": round(float(valide.mean()), 3)})
        if len(piles) == IMAGES_PAR_ANNEE:
            break
    comp = np.nanmedian(np.stack(piles), axis=0)
    print(f"{annee} : {total} images d'été à moins de 10 % de nuages, {len(piles)} retenues, "
          f"{np.isfinite(comp).mean():.0%} de la zone couverte (hors mer)")
    return comp, utilisees


def zones_touchees(diff: np.ndarray, taille: int = 50, n: int = 10) -> list[dict]:
    """Mailles de 500 m (50 pixels) où la perte de NDVI est la plus forte."""
    bornes, forme = grille()
    h, w = forme[0] // taille, forme[1] // taille
    d = diff[: h * taille, : w * taille].reshape(h, taille, w, taille)
    moy = np.nanmean(d, axis=(1, 3))
    ordre = np.argsort(np.nan_to_num(moy, nan=0).ravel())[:n]
    from rasterio.warp import transform
    res = []
    for k in ordre:
        i, j = divmod(k, w)
        x = bornes[0] + (j + 0.5) * taille * RESOLUTION
        y = bornes[3] - (i + 0.5) * taille * RESOLUTION
        lon, lat = transform(CRS, "EPSG:4326", [x], [y])
        res.append({"lon": round(lon[0], 4), "lat": round(lat[0], 4), "variation_ndvi": round(float(moy.ravel()[k]), 3)})
    return res


def carte(arr, titre, fichier, cmap="RdYlGn", vmin=-0.1, vmax=0.8, legende="NDVI"):
    fig, ax = plt.subplots(figsize=(9, 8.5))
    im = ax.imshow(arr, cmap=cmap, vmin=vmin, vmax=vmax, interpolation="nearest")
    fig.colorbar(im, ax=ax, shrink=0.75, label=legende)
    ax.set_title(titre); ax.set_xticks([]); ax.set_yticks([])
    fig.tight_layout(); fig.savefig(fichier, dpi=110); plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--annees", nargs=2, type=int, default=[2017, 2025])
    a1, a2 = p.parse_args().annees
    OUT.mkdir(exist_ok=True); DOCS.mkdir(exist_ok=True)
    n1, img1 = composite(a1)
    n2, img2 = composite(a2)
    diff = n2 - n1
    km2 = (RESOLUTION / 1000) ** 2
    valide = ~np.isnan(n1) & ~np.isnan(n2)
    veg1, veg2 = (n1 > SEUIL_VEGETATION) & valide, (n2 > SEUIL_VEGETATION) & valide
    perte = valide & (diff < -SEUIL_CHANGEMENT) & veg1
    gain = valide & (diff > SEUIL_CHANGEMENT) & veg2
    stats = {
        "annees": [a1, a2], "images": {a1: img1, a2: img2},
        "surface_analysee_km2": round(float(valide.sum() * km2), 1),
        f"vegetation_km2_{a1}": round(float(veg1.sum() * km2), 1), f"vegetation_km2_{a2}": round(float(veg2.sum() * km2), 1),
        "evolution_vegetation": round(float(veg2.sum() / veg1.sum() - 1), 4),
        f"ndvi_moyen_{a1}": round(float(np.nanmean(np.where(valide, n1, np.nan))), 3),
        f"ndvi_moyen_{a2}": round(float(np.nanmean(np.where(valide, n2, np.nan))), 3),
        "perte_nette_vegetation_km2": round(float(perte.sum() * km2), 2),
        "gain_vegetation_km2": round(float(gain.sum() * km2), 2),
        "zones_les_plus_touchees": zones_touchees(np.where(valide, diff, np.nan)),
    }
    carte(n1, f"Indice de végétation (NDVI), été {a1}", OUT / f"ndvi_{a1}.png")
    carte(n2, f"Indice de végétation (NDVI), été {a2}", OUT / f"ndvi_{a2}.png")
    carte(diff, f"Variation du NDVI entre {a1} et {a2}", OUT / "variation_ndvi.png", cmap="BrBG", vmin=-0.4, vmax=0.4, legende="variation du NDVI")
    # Images brutes pour le comparateur interactif (mêmes dimensions, sans axes)
    from PIL import Image
    for nom, arr, cmap, lo, hi in (("avant", n1, "RdYlGn", -0.1, 0.8), ("apres", n2, "RdYlGn", -0.1, 0.8),
                                   ("variation", diff, "BrBG", -0.4, 0.4)):
        rgba = plt.get_cmap(cmap)(np.clip((arr - lo) / (hi - lo), 0, 1))
        rgba[np.isnan(arr)] = (0.93, 0.95, 0.97, 1)                # mer et pixels masqués en gris clair
        img = Image.fromarray((rgba[:, :, :3] * 255).astype("uint8"))
        img.resize((img.width // 2, img.height // 2), Image.LANCZOS).save(DOCS / f"{nom}.jpg", quality=85)
    (DOCS / "statistiques.json").write_text(json.dumps(stats, ensure_ascii=False, default=str))
    (OUT / "statistiques.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2, default=str))
    print(json.dumps({k: v for k, v in stats.items() if k != "images"}, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
