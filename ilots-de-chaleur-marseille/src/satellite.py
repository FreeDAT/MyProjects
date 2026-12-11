"""Température de surface, végétation, bâti et relief sur l'agglomération marseillaise, à partir d'images satellites.

- Landsat 8 et 9 (collection 2, niveau 2) : température de surface (bande thermique), rouge, proche et moyen infrarouge
- Étés 2022 à 2025 (15 juin - 31 août), scènes peu nuageuses, nuages et ombres masqués pixel par pixel
- Chaque scène est ramenée à son écart à la médiane de la zone ce jour-là : on compare les quartiers entre eux,
  sans dépendre de la météo de chaque date. Puis moyenne des écarts sur toutes les scènes.
- Relief : modèle numérique de terrain Copernicus à 30 m

Usage : python src/satellite.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import planetary_computer
import pystac_client
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
ZONE = (5.20, 43.17, 5.62, 43.46)            # Marseille, Aubagne, Allauch, Les Pennes, Vitrolles, Marignane
CRS = "EPSG:32631"
RESOLUTION = 30
ANNEES = [2022, 2023, 2024, 2025]
NUAGES_MAX = 10
# bits du masque qualité Landsat (QA_PIXEL) : 1 nuage dilaté, 3 nuage, 4 ombre de nuage, 5 neige
BITS_EXCLUS = (1 << 1) | (1 << 3) | (1 << 4) | (1 << 5)
BIT_EAU = 1 << 7


def grille() -> tuple[rasterio.Affine, tuple[int, int]]:
    xmin, ymin, xmax, ymax = transform_bounds("EPSG:4326", CRS, *ZONE)
    largeur, hauteur = int((xmax - xmin) / RESOLUTION), int((ymax - ymin) / RESOLUTION)
    return from_origin(xmin, ymax, RESOLUTION, RESOLUTION), (hauteur, largeur)


def lire(href: str, transform, forme, resampling=Resampling.bilinear) -> np.ndarray:
    """Lecture d'une bande distante (Cloud Optimized GeoTIFF), reprojetée sur la grille commune."""
    with rasterio.open(href) as src, WarpedVRT(src, crs=CRS, transform=transform, width=forme[1], height=forme[0],
                                                resampling=resampling, nodata=0) as vrt:
        return vrt.read(1).astype("float32")


def temperature_celsius(dn: np.ndarray) -> np.ndarray:
    """Bande ST_B10 : DN × 0,00341802 + 149,0 donne des kelvins (facteurs USGS de la collection 2)."""
    return np.where(dn > 0, dn * 0.00341802 + 149.0 - 273.15, np.nan)


def reflectance(dn: np.ndarray) -> np.ndarray:
    return np.where(dn > 0, dn * 0.0000275 - 0.2, np.nan)


def masque_valide(qa: np.ndarray) -> np.ndarray:
    qa = qa.astype(np.uint16)
    return (qa > 1) & ((qa & BITS_EXCLUS) == 0)


def scenes() -> list:
    cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    items = []
    for a in ANNEES:
        items += list(cat.search(collections=["landsat-c2-l2"], bbox=ZONE, datetime=f"{a}-06-15/{a}-08-31",
                                 query={"eo:cloud_cover": {"lt": NUAGES_MAX}, "platform": {"in": ["landsat-8", "landsat-9"]}}).items())
    return sorted(items, key=lambda it: it.datetime)


def composite() -> dict[str, np.ndarray]:
    transform, forme = grille()
    ecarts, temperatures, ndvi, ndbi, eau, dates = [], [], [], [], [], []
    for it in scenes():
        st = temperature_celsius(lire(it.assets["lwir11"].href, transform, forme))
        qa = lire(it.assets["qa_pixel"].href, transform, forme, Resampling.nearest)
        ok = masque_valide(qa) & np.isfinite(st) & ((qa.astype(np.uint16) & BIT_EAU) == 0)
        if ok.mean() < 0.6:                                    # scène trop nuageuse sur la zone, ou bord de scène
            print(f"  écartée {it.id} : {ok.mean():.0%} de pixels valides")
            continue
        rouge, pir, swir = (reflectance(lire(it.assets[b].href, transform, forme)) for b in ("red", "nir08", "swir16"))
        st = np.where(ok, st, np.nan)
        ecarts.append(st - np.nanmedian(st))
        temperatures.append(st)
        ndvi.append(np.where(ok, (pir - rouge) / (pir + rouge + 1e-6), np.nan))
        ndbi.append(np.where(ok, (swir - pir) / (swir + pir + 1e-6), np.nan))
        eau.append((qa.astype(np.uint16) & BIT_EAU) > 0)
        dates.append(str(it.datetime.date()))
        print(f"  {it.id} : {ok.mean():.0%} valides, médiane {np.nanmedian(st):.1f} °C")
    return {"ecart_temperature": np.nanmean(ecarts, axis=0), "temperature": np.nanmedian(temperatures, axis=0),
            "ndvi": np.nanmedian(ndvi, axis=0), "ndbi": np.nanmedian(ndbi, axis=0),
            "eau": np.mean(eau, axis=0) > 0.5, "dates": dates}


def relief() -> np.ndarray:
    transform, forme = grille()
    cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    items = list(cat.search(collections=["cop-dem-glo-30"], bbox=ZONE).items())
    alt = np.full(forme, np.nan, dtype="float32")
    for it in items:
        a = lire(it.assets["data"].href, transform, forme)
        alt = np.where(np.isnan(alt) & (a != 0), a, alt)
    return alt


def main() -> None:
    DATA.mkdir(exist_ok=True)
    c = composite()
    c["altitude"] = relief()
    transform, forme = grille()
    np.savez_compressed(DATA / "rasters.npz", **{k: v for k, v in c.items() if k != "dates"},
                        transform=np.array(transform)[:6])
    (DATA / "scenes.json").write_text(json.dumps({"dates": c["dates"], "crs": CRS, "resolution_m": RESOLUTION, "zone": ZONE}))
    print(f"{len(c['dates'])} scènes retenues ; écart de température de {np.nanpercentile(c['ecart_temperature'], 5):.1f} "
          f"à {np.nanpercentile(c['ecart_temperature'], 95):.1f} °C (5e-95e centiles)")


if __name__ == "__main__":
    main()
