"""Arbres, bâti et ombre au sol dans le centre de Marseille, à partir du LiDAR HD, avec RustGIS.

    python src/donnees.py      # carreaux Insee et adresses des dalles LiDAR
    python src/calcul.py       # calcul, puis outputs/ et docs/donnees.json

Chaîne, dans RustGIS et sa suite d'outils GeoLibre (`gp.installGeolibre`), qui lisent les
nuages de points directement dans les fichiers .copc.laz, sans les charger en mémoire :

1. Pour chaque dalle d'un km² : surface la plus haute au mètre (`lidar_block_maximum`, hors
   bruit), terrain nu (`lidar_tin_gridding` sur les seuls points du sol, classe 2), hauteur de
   la végétation (`lidar_block_maximum` sur les classes 3 à 5), et les arbres un par un
   (`individual_tree_detection`, sommets de plus de 3 m).
2. Les dalles sont assemblées (`raster.mosaic`) et comparées (`raster.function`, calculatrice
   raster) : arbres (végétation de plus de 3 m au-dessus du sol), bâti (surface de plus de
   2,5 m sans végétation haute), sol dégagé (moins de 1 m).
3. L'ombre : part du temps à l'ombre entre 12 h et 18 h le 21 juillet (`time_in_daylight`,
   horizon calculé sur 150 m dans 24 directions, au pas de 2 m), gardée sur le sol dégagé :
   c'est l'ombre sur les rues, les places et les cours, portée par les bâtiments et les arbres.
4. `zonalStats` résume chaque carreau de 200 m de l'Insee ; `countPoints` y compte les arbres ;
   `getisOrdGiStar` repère où l'ombre manque. Les carreaux portent aussi les habitants et les
   ménages pauvres (Filosofi 2021).
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

RACINE = Path(__file__).resolve().parent.parent
DATA, SORTIE, DOCS = RACINE / "data", RACINE / "outputs", RACINE / "docs"
LAZ, GRILLES = DATA / "laz", DATA / "grilles"

# Classes LiDAR HD : 1 non classé, 2 sol, 3-5 végétation basse, moyenne, haute, 6 bâtiment, 9 eau,
# 17 pont, 64 sursol pérenne, 65 artefacts, 66 points virtuels, 67 divers bâti ; 7 et 18 bruit.
TOUTES = [1, 2, 3, 4, 5, 6, 7, 9, 17, 18, 64, 65, 66, 67]
BRUIT = [7, 18, 65]
SOL = [2]
VEGETATION = [3, 4, 5]
SEUIL_ARBRE, SEUIL_BATI, SEUIL_SOL = 3.0, 2.5, 1.0
JOUR, DEBUT, FIN = 202, "12:00:00", "18:00:00"      # 21 juillet


def sauf(garder: list[int]) -> str:
    """Liste des classes à exclure pour ne garder que `garder`."""
    return ",".join(str(c) for c in TOUTES if c not in garder)


def spearman(a: pd.Series, b: pd.Series) -> float:
    ok = a.notna() & b.notna()
    return float(a[ok].rank().corr(b[ok].rank())) if ok.sum() > 2 else float("nan")


def sans_nan(v):
    if isinstance(v, (float, np.floating)):
        return None if v != v else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, dict):
        return {k: sans_nan(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [sans_nan(x) for x in v]
    return v


def telecharger(url: str, cible: Path) -> None:
    for essai in range(5):
        try:
            with requests.get(url, stream=True, timeout=(30, 900), headers={"User-Agent": "portfolio-ombre-lidar"}) as r:
                r.raise_for_status()
                with cible.open("wb") as f:
                    shutil.copyfileobj(r.raw, f, length=8 << 20)
            return
        except requests.RequestException as erreur:
            print("téléchargement :", erreur)
            time.sleep(15 * (essai + 1))
    raise RuntimeError(f"échec du téléchargement de {url}")


def une_couche(r):
    return r[0] if isinstance(r, list) else r


def main() -> None:
    import geopandas as gpd
    import rustgis

    debut = time.perf_counter()
    for d in (SORTIE, LAZ, GRILLES):
        d.mkdir(parents=True, exist_ok=True)
    s = rustgis.Session()
    temps: dict[str, float] = {}

    def chrono(nom, f):
        t0 = time.perf_counter()
        r = f()
        temps[nom] = temps.get(nom, 0.0) + time.perf_counter() - t0
        return r

    info = chrono("installation_geolibre", lambda: s.run("gp.installGeolibre"))
    geolibre = info.get("status", {}).get("version") if isinstance(info, dict) else None

    def geo(nom: str, **params):
        return une_couche(chrono(nom, lambda: s.run_tool(f"geolibre:{nom}", **params)))

    def exporter(couche, nom: str) -> Path:
        chemin = GRILLES / f"{nom}.tif"
        s.run("share.exportRaster", layer=couche.name if hasattr(couche, "name") else couche, path=str(chemin))
        s.remove_layer(couche)
        return chemin

    dalles = json.loads((DATA / "dalles.json").read_text(encoding="utf-8"))
    produits: dict[str, list[str]] = {"dsm1": [], "dtm1": [], "veg1": [], "dsm2": []}
    arbres = []
    points_lus = 0
    for cle, url in dalles.items():
        laz = LAZ / f"{cle}.copc.laz"
        chrono("telechargement", lambda: telecharger(url, laz))
        print(cle, f"{laz.stat().st_size / 1e6:.0f} Mo", flush=True)
        produits["dsm1"].append(str(exporter(geo("lidar_block_maximum", input=str(laz), resolution=1, excluded_classes=",".join(map(str, BRUIT))), f"dsm1_{cle}")))
        produits["dsm2"].append(str(exporter(geo("lidar_block_maximum", input=str(laz), resolution=2, excluded_classes=",".join(map(str, BRUIT))), f"dsm2_{cle}")))
        produits["dtm1"].append(str(exporter(geo("lidar_tin_gridding", input=str(laz), resolution=1, excluded_classes=sauf(SOL), max_triangle_edge_length="100"), f"dtm1_{cle}")))
        produits["veg1"].append(str(exporter(geo("lidar_block_maximum", input=str(laz), resolution=1, excluded_classes=sauf(VEGETATION)), f"veg1_{cle}")))
        sommets = geo("individual_tree_detection", input=str(laz), min_height=SEUIL_ARBRE, only_use_veg=True)
        g = sommets.to_geopandas()
        g = g.set_crs(2154) if g.crs is None else g.to_crs(2154)
        arbres.append(g[["geometry"]])
        s.remove_layer(sommets)
        laz.unlink()
        print(cle, "fait", {k: round(v, 1) for k, v in temps.items()}, flush=True)

    # Assemblage et calculatrice raster.
    for nom, chemins in produits.items():
        chrono("mosaique", lambda: s.run("raster.mosaic", inputs=chemins, name=nom, path=str(GRILLES / f"{nom}.tif")))
    calc = lambda expr, nom: chrono("calculatrice", lambda: s.run("raster.function", layer="dsm1", function="bandMath", expression=expr, name=nom))  # noqa: E731
    calc(f"con(isnull('veg1'), 0, con('veg1' - 'dtm1' >= {SEUIL_ARBRE}, 1, 0))", "arbre")
    calc(f"con(('dsm1' - 'dtm1' >= {SEUIL_BATI}) & (con(isnull('veg1'), 0, 'veg1' - 'dtm1') < {SEUIL_ARBRE}), 1, 0)", "bati")
    calc(f"con('dsm1' - 'dtm1' < {SEUIL_SOL}, 1, 0)", "sol")

    # Ombre au sol dégagé, au pas de 2 m.
    jour = geo("time_in_daylight", dem=s["dsm2"], az_fraction=15, max_dist=150, latitude=43.29, longitude=5.38, start_day=JOUR, end_day=JOUR, start_time=DEBUT, end_time=FIN, utc_offset="UTC+02:00")
    s.run("raster.function", layer=jour.name, function="bandMath", expression=f"setnull('dsm1' - 'dtm1' >= {SEUIL_SOL}, 1 - '{jour.name}')", name="ombre_sol")
    for nom in ("arbre", "bati", "sol", "ombre_sol"):
        s.run("share.exportRaster", layer=nom, path=str(SORTIE / f"{nom}.tif"))

    # Par carreau de 200 m.
    carreaux = gpd.read_file(DATA / "carreaux.geojson").to_crs(2154)
    zones = s.add_geopandas(carreaux[["id", "geometry"]], name="carreaux")
    for nom in ("arbre", "bati", "sol", "ombre_sol"):
        z = chrono("zonalStats", lambda: s.run_tool("zonalStats", raster=nom, polygons=zones, stats="mean", prefix=nom).to_geopandas())
        col = next(c for c in z.columns if c.startswith(nom) and c.endswith("mean"))
        carreaux[nom] = carreaux["id"].map(z.set_index("id")[col]).astype(float)
    tous_arbres = gpd.GeoDataFrame(pd.concat(arbres, ignore_index=True), crs=2154)
    c_arbres = s.add_geopandas(tous_arbres, name="arbres")
    compte = chrono("countPoints", lambda: s.run_tool("countPoints", polygons=zones, points=c_arbres).to_geopandas())
    carreaux["arbres"] = carreaux["id"].map(compte.set_index("id")["point_count"]).fillna(0).astype(int)
    centres = s.run_tool("featureToPoint", input=s.add_geopandas(carreaux[["id", "ombre_sol", "geometry"]].dropna(), name="c_ombre"), location="centroid")
    gi = chrono("getisOrdGiStar", lambda: s.run_tool("getisOrdGiStar", input=centres, field="ombre_sol", neighborhood="Nearest points", neighbors=8, fdr=True).to_geopandas())
    col_bin = next(c for c in gi.columns if "bin" in c.lower())
    carreaux["gi_bin"] = carreaux["id"].map(gi.set_index("id")[col_bin]).astype(float)

    carreaux["taux_pauvrete"] = (carreaux["menages_pauvres"] / carreaux["menages"]).where(carreaux["menages"] > 0)
    hab = carreaux["habitants"]
    carreaux["quintile_pauvrete"] = pd.qcut(carreaux["taux_pauvrete"].rank(method="first"), 5, labels=False) + 1
    par_quintile = carreaux.groupby("quintile_pauvrete").apply(lambda g: pd.Series({
        "habitants": g["habitants"].sum(),
        "taux_pauvrete_moyen": np.average(g["taux_pauvrete"], weights=g["habitants"]),
        "arbre": np.average(g["arbre"], weights=g["habitants"]),
        "ombre_sol": np.average(g["ombre_sol"].fillna(g["ombre_sol"].mean()), weights=g["habitants"]),
        "arbres_pour_1000_hab": 1000 * g["arbres"].sum() / g["habitants"].sum(),
    }), include_groups=False).reset_index().to_dict("records")

    rapport = {
        "genere_le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rustgis": rustgis.__version__,
        "geolibre": geolibre,
        "source": json.loads((DATA / "source.json").read_text(encoding="utf-8")),
        "dalles": len(dalles),
        "carreaux": int(len(carreaux)),
        "habitants": float(hab.sum()),
        "arbres_detectes": int(len(tous_arbres)),
        "parts_zone": {n: float(np.average(carreaux[n].fillna(0), weights=np.ones(len(carreaux)))) for n in ("arbre", "bati", "sol")},
        "ombre_sol_moyenne": float(carreaux["ombre_sol"].mean()),
        "correlations_spearman": {"arbre_pauvrete": spearman(carreaux["arbre"], carreaux["taux_pauvrete"]), "ombre_pauvrete": spearman(carreaux["ombre_sol"], carreaux["taux_pauvrete"]), "ombre_bati": spearman(carreaux["ombre_sol"], carreaux["bati"]), "ombre_arbre": spearman(carreaux["ombre_sol"], carreaux["arbre"])},
        "par_quintile_pauvrete": par_quintile,
        "points_gi": {"chauds": int((carreaux["gi_bin"] >= 2).sum()), "froids": int((carreaux["gi_bin"] <= -2).sum())},
        "habitants_peu_arbores": float(hab[carreaux["arbre"] < 0.05].sum()),
        "parametres": {"seuil_arbre_m": SEUIL_ARBRE, "seuil_bati_m": SEUIL_BATI, "seuil_sol_m": SEUIL_SOL, "jour": "21 juillet", "plage": f"{DEBUT[:5]}-{FIN[:5]}"},
        "temps_s": {**temps, "total": time.perf_counter() - debut},
        "avis_rustgis": [m for m, _ in s.notices()][-40:],
    }
    carreaux.to_crs(4326).to_file(SORTIE / "carreaux.geojson", driver="GeoJSON")
    (SORTIE / "indicateurs.json").write_text(json.dumps(sans_nan(rapport), ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    carte = json.loads(carreaux.to_crs(4326)[["id", "habitants", "taux_pauvrete", "arbre", "bati", "sol", "ombre_sol", "arbres", "gi_bin", "geometry"]].to_json())
    (DOCS / "donnees.json").write_text(json.dumps(sans_nan({**rapport, "carte": carte}), ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps(sans_nan({k: rapport[k] for k in ("carreaux", "habitants", "arbres_detectes", "parts_zone", "ombre_sol_moyenne", "correlations_spearman", "points_gi", "temps_s")}), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
