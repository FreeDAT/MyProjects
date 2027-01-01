"""Ruissellement de surface à Marseille à partir du relief LiDAR HD, calculé avec RustGIS.

    python src/donnees.py      # données publiques dans data/
    python src/calcul.py       # calcul, puis outputs/ et docs/donnees.json

Chaîne, dans RustGIS et sa suite d'outils GeoLibre (installée par `gp.installGeolibre`) :

1. Le relief est conditionné pour l'écoulement (`breach_depressions_least_cost`) : les creux
   parasites sont percés au moindre coût, les cuvettes restantes remplies.
2. Direction d'écoulement D8 (`d8_pointer`), puis surface drainée en amont de chaque cellule
   (`d8_flow_accum`, en m²).
3. Les talwegs sont les cellules qui drainent plus de 20 ha (axes secondaires) et plus de 1 km²
   (axes majeurs) : `extract_streams`, puis `raster_streams_to_vector` pour les tracer en lignes.
4. Les cuvettes du relief brut, où l'eau stagne faute d'exutoire de surface : profondeur
   (`depth_in_sink`) et contours (`delineate_depressions`, au moins 0,5 m de profondeur).
5. Exposition : bâtiments du cadastre touchant une cuvette ou à moins de 10 m d'un axe majeur
   (`spatialJoin`), habitants estimés par IRIS au prorata de l'emprise bâtie.
6. Contrôle : part des cours d'eau de la BD TOPO qui passent à moins de 50 m d'un talweg calculé.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
DATA, SORTIE, DOCS = RACINE / "data", RACINE / "outputs", RACINE / "docs"

SEUILS_HA = {"secondaire": 20, "majeur": 100}
PROFONDEUR_MIN = 0.5      # m
SURFACE_MIN_M2 = 500      # m² : une cuvette plus petite n'est pas retenue
DISTANCE_AXE = 10         # m
TOLERANCE_CONTROLE = 50   # m


# ---------------------------------------------------------------------------------------------
# Fonctions pures (testées)
# ---------------------------------------------------------------------------------------------

def habitants_exposes(emprise_exposee: pd.Series, emprise_totale: pd.Series, population: pd.Series) -> pd.Series:
    """Habitants estimés d'un IRIS exposés : sa population au prorata de l'emprise bâtie exposée.
    L'estimation suppose la même densité d'habitants par m² bâti dans tout l'IRIS."""
    part = (emprise_exposee / emprise_totale).where(emprise_totale > 0, 0.0).clip(0, 1)
    return (part * population).fillna(0.0)


def cellules_pour(surface_ha: float, pas_m: float) -> int:
    """Nombre de cellules d'un seuil de surface drainée."""
    return int(round(surface_ha * 10_000 / pas_m**2))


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


# ---------------------------------------------------------------------------------------------
# Chaîne RustGIS
# ---------------------------------------------------------------------------------------------

def une_couche(resultat):
    if isinstance(resultat, list):
        return resultat[0]
    return resultat


def vecteur(couche, crs_defaut: int = 2154):
    import geopandas as gpd

    g = couche.to_geopandas()
    if g.crs is None:
        g = g.set_crs(crs_defaut)
    return gpd.GeoDataFrame(g, geometry="geometry")


def main() -> None:
    import geopandas as gpd
    import rustgis

    debut = time.perf_counter()
    SORTIE.mkdir(exist_ok=True)
    source = json.loads((DATA / "source.json").read_text(encoding="utf-8"))
    pas = source["mnt"]["pas_m"]
    s = rustgis.Session()
    temps = {}

    t = time.perf_counter()
    info = s.run("gp.installGeolibre")
    temps["installation_geolibre"] = time.perf_counter() - t
    version_geolibre = info.get("status", {}).get("version") if isinstance(info, dict) else None

    def outil(nom: str, **params):
        t0 = time.perf_counter()
        r = une_couche(s.run_tool(f"geolibre:{nom}", **params))
        temps[nom] = temps.get(nom, 0) + time.perf_counter() - t0
        print(f"{nom} : {time.perf_counter() - t0:.1f} s -> {r}")
        return r

    mnt = s.add_data(str(DATA / "mnt_5m.tif"), name="mnt")
    conditionne = outil("breach_depressions_least_cost", dem=mnt, fill_deps=True, max_dist=100)
    pointeur = outil("d8_pointer", dem=conditionne)
    drainage = outil("d8_flow_accum", input=pointeur, input_is_pointer=True, out_type="ca")

    talwegs = {}
    for nom, ha in SEUILS_HA.items():
        raster = outil("extract_streams", flow_accumulation=drainage, threshold=ha * 10_000, zero_background=False)
        lignes = outil("raster_streams_to_vector", d8_pntr=pointeur, streams_raster=raster)
        g = vecteur(lignes).to_crs(2154)
        g = g[g.geometry.length > 0].reset_index(drop=True)
        talwegs[nom] = g
        print(nom, len(g), "tronçons,", round(g.length.sum() / 1000, 1), "km")

    profondeur = outil("depth_in_sink", dem=mnt, zero_background=True)
    cuvettes_brutes = outil("delineate_depressions", input=mnt, min_size=int(SURFACE_MIN_M2 / pas**2), min_depth=PROFONDEUR_MIN)
    cuvettes = vecteur(cuvettes_brutes).to_crs(2154)
    cuvettes = cuvettes[cuvettes.geometry.area >= SURFACE_MIN_M2].reset_index(drop=True)
    print("cuvettes :", len(cuvettes), list(cuvettes.columns))

    # Exposition des bâtiments : jointures dans RustGIS, en Lambert-93.
    t = time.perf_counter()
    bati = gpd.read_file(DATA / "batiments.geojson").to_crs(2154)
    bati["emprise_m2"] = bati.area
    c_bati = s.add_geopandas(bati[["id", "emprise_m2", "geometry"]], name="batiments")
    c_cuv = s.add_geopandas(cuvettes[["geometry"]].assign(cuvette=range(len(cuvettes))), name="cuvettes")
    c_axe = s.add_geopandas(talwegs["majeur"][["geometry"]].assign(axe=range(len(talwegs["majeur"]))), name="axes_majeurs")
    dans_cuvette = vecteur(s.run_tool("spatialJoin", target=c_bati, join=c_cuv, match="Intersects", keepAll="Keep only matching", output="bati_cuvettes"))
    pres_axe = vecteur(s.run_tool("spatialJoin", target=c_bati, join=c_axe, match="Within a distance", distance=DISTANCE_AXE, units="Meters", keepAll="Keep only matching", output="bati_axes"))
    temps["exposition"] = time.perf_counter() - t
    bati["cuvette"] = bati["id"].isin(set(dans_cuvette["id"]))
    bati["axe_majeur"] = bati["id"].isin(set(pres_axe["id"]))
    bati["expose"] = bati["cuvette"] | bati["axe_majeur"]

    # Par IRIS.
    c_iris = s.add_data(str(DATA / "iris.geojson"), name="iris")
    c_bati_pt = s.run_tool("featureToPoint", input=s.add_geopandas(bati.to_crs(4326)[["id", "emprise_m2", "expose", "geometry"]], name="bati_4326"), location="inside", output="bati_points")
    avec_iris = vecteur(s.run_tool("spatialJoin", target=c_bati_pt, join=c_iris, match="Within", keepAll="Keep only matching", output="bati_iris"), 4326)
    avec_iris = avec_iris.rename(columns={"join_code_iris": "code_iris", "join_nom_iris": "nom_iris"})
    pop = pd.read_csv(DATA / "iris.csv", dtype={"code_iris": str}).set_index("code_iris")["population"].astype(float)
    avec_iris["expose"] = avec_iris["expose"].astype(str).str.lower().isin(["true", "1"])
    par_iris = avec_iris.groupby(["code_iris", "nom_iris"]).apply(lambda g: pd.Series({"batiments": len(g), "exposes": int(g["expose"].sum()), "emprise": g["emprise_m2"].sum(), "emprise_exposee": g.loc[g["expose"], "emprise_m2"].sum()}), include_groups=False).reset_index()
    par_iris["population"] = par_iris["code_iris"].map(pop).fillna(0)
    par_iris["habitants_exposes"] = habitants_exposes(par_iris["emprise_exposee"], par_iris["emprise"], par_iris["population"])

    # Contrôle contre la BD TOPO.
    cours = gpd.read_file(DATA / "cours_eau.geojson").to_crs(2154)
    zone = talwegs["secondaire"].buffer(TOLERANCE_CONTROLE).union_all()
    commune = gpd.read_file(DATA / "iris.geojson").to_crs(2154).union_all()
    cours = cours.clip(commune)
    longueur = cours.length.sum()
    controle = {"longueur_bdtopo_km": float(longueur / 1000), "part_a_moins_de_50m": float(cours.intersection(zone).length.sum() / longueur) if longueur else None}

    iris_geo = gpd.read_file(DATA / "iris.geojson").merge(par_iris[["code_iris", "batiments", "exposes", "population", "habitants_exposes"]], on="code_iris", how="left")
    iris_geo.to_file(SORTIE / "iris_exposition.geojson", driver="GeoJSON")
    talwegs["majeur"].to_crs(4326).to_file(SORTIE / "axes_majeurs.geojson", driver="GeoJSON")
    cuvettes.to_crs(4326).to_file(SORTIE / "cuvettes.geojson", driver="GeoJSON")

    rapport = {
        "genere_le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rustgis": rustgis.__version__,
        "geolibre": version_geolibre,
        "source": source,
        "talwegs_km": {k: float(g.length.sum() / 1000) for k, g in talwegs.items()},
        "cuvettes": {"nombre": int(len(cuvettes)), "surface_ha": float(cuvettes.area.sum() / 10_000)},
        "batiments": {"total": int(len(bati)), "cuvette": int(bati["cuvette"].sum()), "axe_majeur": int(bati["axe_majeur"].sum()), "exposes": int(bati["expose"].sum())},
        "habitants_exposes": float(par_iris["habitants_exposes"].sum()),
        "population": float(par_iris["population"].sum()),
        "iris_les_plus_exposes": par_iris.sort_values("habitants_exposes", ascending=False).head(15)[["code_iris", "nom_iris", "exposes", "batiments", "habitants_exposes"]].to_dict("records"),
        "controle_bdtopo": controle,
        "parametres": {"seuils_ha": SEUILS_HA, "profondeur_min_m": PROFONDEUR_MIN, "surface_min_m2": SURFACE_MIN_M2, "distance_axe_m": DISTANCE_AXE},
        "temps_s": {**temps, "total": time.perf_counter() - debut},
        "avis_rustgis": [m for m, _ in s.notices()][-40:],
    }
    (SORTIE / "indicateurs.json").write_text(json.dumps(sans_nan(rapport), ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    simple = lambda g, tol: json.loads(g.to_crs(2154).simplify(tol).to_crs(4326).to_frame("geometry").assign(**{c: g[c].values for c in g.columns if c != "geometry"}).to_json())  # noqa: E731
    carte = {"axes": simple(talwegs["majeur"][["geometry"]], 5), "cuvettes": simple(cuvettes[["geometry"]], 3), "iris": simple(iris_geo[["code_iris", "nom_iris", "exposes", "habitants_exposes", "geometry"]], 10)}
    (DOCS / "donnees.json").write_text(json.dumps(sans_nan({**rapport, "carte": carte}), ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps(sans_nan({k: rapport[k] for k in ("talwegs_km", "cuvettes", "batiments", "habitants_exposes", "controle_bdtopo", "temps_s")}), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
