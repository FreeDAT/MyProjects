"""Proximité à pied des points d'apport volontaire (PAV) à Marseille, calculée avec RustGIS.

    python src/donnees.py      # données publiques dans data/
    python src/calcul.py       # calcul, puis outputs/ et docs/donnees.json

Chaîne, entièrement dans RustGIS (paquet Python `rustgis`) :

1. Le réseau piéton est tiré d'OpenStreetMap (`streetsFromOsm`, mode marche).
2. Pour chaque adresse de la Base Adresse Nationale, la distance à pied jusqu'au PAV le plus proche
   de chaque flux, le long des rues (`odCostMatrix`, un seul plus proche), et la distance à vol
   d'oiseau (`near`) : leur rapport dit combien le tracé des rues allonge le trajet.
3. Chaque adresse reçoit sa part des habitants de son IRIS (`spatialJoin`, recensement 2021),
   pour compter des habitants et non des adresses.
4. Les distances sont résumées par hexagone H3 (`a5Aggregate`), puis `getisOrdGiStar` repère les
   points chauds (quartiers loin de tout PAV) et froids.
5. `serviceArea` trace les zones à moins de 300 m à pied d'un PAV à verre.
6. Pour ajouter 20 PAV à verre, un algorithme glouton choisit parmi les centres d'hexagones mal
   desservis ceux qui rapprochent le plus d'habitants à moins de 300 m ; la couverture de chaque
   candidat est mesurée le long des rues (`odCostMatrix`).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
DATA, SORTIE, DOCS = RACINE / "data", RACINE / "outputs", RACINE / "docs"

SEUILS_M = [100, 200, 300, 500]
SEUIL_CIBLE = 300
LIMITE_M = 3000
NOUVEAUX_PAV = 20
FLUX_ETUDIES = ["verre", "emballages et papiers", "ordures ménagères", "textiles"]


# ---------------------------------------------------------------------------------------------
# Fonctions pures (testées)
# ---------------------------------------------------------------------------------------------

def population_par_adresse(code_iris: pd.Series, population_iris: pd.Series) -> pd.Series:
    """Chaque adresse porte une part égale des habitants de son IRIS."""
    n = code_iris.map(code_iris.value_counts())
    return (code_iris.map(population_iris) / n).fillna(0.0)


def part_a_moins_de(distance: pd.Series, population: pd.Series, seuil: float) -> float:
    """Part des habitants à moins de `seuil` mètres (une adresse sans chemin compte comme loin)."""
    d, p = distance.to_numpy(float), population.to_numpy(float)
    return float(p[np.nan_to_num(d, nan=np.inf) <= seuil].sum() / p.sum()) if p.sum() else float("nan")


def mediane_ponderee(valeurs: pd.Series, poids: pd.Series) -> float:
    v, w = valeurs.to_numpy(float), poids.to_numpy(float)
    ok = ~np.isnan(v)
    v, w = v[ok], w[ok]
    if w.sum() == 0:
        return float("nan")
    o = np.argsort(v)
    c = np.cumsum(w[o])
    return float(v[o][np.searchsorted(c, c[-1] / 2)])


def glouton(couverture: dict[int, set[int]], poids: dict[int, float], k: int) -> list[tuple[int, float]]:
    """Couverture maximale gloutonne : à chaque tour, le candidat qui couvre le plus de poids
    encore non couvert. Rend [(candidat, poids gagné)] ; garantit au moins 63 % de l'optimum."""
    couverts: set[int] = set()
    choix = []
    restants = dict(couverture)
    for _ in range(k):
        if not restants:
            break
        meilleur, gain = max(((c, sum(poids.get(a, 0.0) for a in ens - couverts)) for c, ens in restants.items()), key=lambda x: (x[1], -x[0]))
        if gain <= 0:
            break
        choix.append((meilleur, gain))
        couverts |= restants.pop(meilleur)
    return choix


# ---------------------------------------------------------------------------------------------
# Chaîne RustGIS
# ---------------------------------------------------------------------------------------------

def table(s, resultat) -> pd.DataFrame:
    """Lit une table autonome de RustGIS (résultat de odCostMatrix) en DataFrame."""
    couche = s.run_tool("exportFeatures", input=resultat["table"])
    df = couche.to_geopandas().drop(columns="geometry", errors="ignore")
    couche.remove()
    s.run("table.remove", table=resultat["table"])
    return pd.DataFrame(df)


def distances_au_plus_proche(s, reseau, origines, destinations, n_origines: int, limite: float) -> np.ndarray:
    """Distance le long des rues de chaque origine à la destination la plus proche (NaN sans chemin)."""
    od = table(s, s.run_tool("odCostMatrix", network=reseau, origins=origines, destinations=destinations, units="Meters", count=1, cutoff=limite, snapDistance=100))
    d = np.full(n_origines, np.nan)
    d[od["origin_fid"].astype(int).to_numpy() - 1] = od["cost"].to_numpy(float)
    return d


def main() -> None:
    import geopandas as gpd
    import rustgis

    debut = time.perf_counter()
    SORTIE.mkdir(exist_ok=True)
    s = rustgis.Session()
    temps = {}

    iris = s.add_data(str(DATA / "iris.geojson"), name="iris")
    adresses = s.add_data(str(DATA / "adresses.geojson"), name="adresses")
    pav = gpd.read_file(DATA / "pav.geojson")

    t = time.perf_counter()
    reseau = s.run_tool("streetsFromOsm", streets=str(DATA / "marseille.osm.pbf"), mode="Walking", area=iris, output="rues")
    temps["reseau"] = time.perf_counter() - t
    print("réseau :", reseau.count, "tronçons")

    t = time.perf_counter()
    jointe = s.run_tool("spatialJoin", target=adresses, join=iris, match="Within", keepAll="Keep all", output="adresses_iris").to_geopandas()
    temps["adresses_iris"] = time.perf_counter() - t
    jointe = jointe.rename(columns={"join_code_iris": "code_iris", "join_nom_iris": "nom_iris"})
    pop_iris = pd.read_csv(DATA / "iris.csv", dtype={"code_iris": str}).set_index("code_iris")["population"].astype(float)
    adr = jointe[["id", "code_iris", "nom_iris", "geometry"]].copy()
    adr["population"] = population_par_adresse(adr["code_iris"], pop_iris)
    n = len(adr)

    flux_presents = [f for f in FLUX_ETUDIES if (pav["flux"] == f).sum() >= 10]
    resultats = {}
    for f in flux_presents:
        sous = pav[pav["flux"] == f].reset_index(drop=True)
        couche = s.add_geopandas(sous, name=f"pav_{f}")
        t = time.perf_counter()
        adr[f"d_{f}"] = distances_au_plus_proche(s, reseau, adresses, couche, n, LIMITE_M)
        temps[f"od_{f}"] = time.perf_counter() - t
        t = time.perf_counter()
        pres = s.run_tool("near", input=adresses, near=couche, units="Meters", output=f"near_{f}").to_geopandas()
        temps[f"near_{f}"] = time.perf_counter() - t
        col = next(c for c in pres.columns if c.lower() in ("near_dist", "near_distance", "distance"))
        adr[f"vol_{f}"] = pd.to_numeric(pres[col], errors="coerce").values
        s.remove_layer(f"near_{f}")
        p = adr["population"]
        detour = (adr[f"d_{f}"] / adr[f"vol_{f}"]).where(adr[f"vol_{f}"] > 20)
        resultats[f] = {
            "pav": int(len(sous)),
            "habitants_par_pav": float(p.sum() / len(sous)),
            "part_a_moins_de": {str(m): part_a_moins_de(adr[f"d_{f}"], p, m) for m in SEUILS_M},
            "distance_mediane_m": mediane_ponderee(adr[f"d_{f}"], p),
            "detour_median": mediane_ponderee(detour, p),
            "sans_chemin": int(adr[f"d_{f}"].isna().sum()),
        }
        print(f, json.dumps(resultats[f], ensure_ascii=False))
        s.remove_layer(f"pav_{f}")

    principal = "verre" if "verre" in flux_presents else flux_presents[0]
    dcol = f"d_{principal}"

    # Résumé par hexagone et points chauds.
    adr["loin"] = np.where(np.nan_to_num(adr[dcol], nan=np.inf) > SEUIL_CIBLE, adr["population"], 0.0)
    adr["d_borne"] = adr[dcol].fillna(LIMITE_M).clip(upper=LIMITE_M)
    adr["d_pond"] = adr["d_borne"] * adr["population"]
    couche_adr = s.add_geopandas(adr[["id", "population", "loin", "d_pond", "geometry"]], name="adresses_mesurees")
    t = time.perf_counter()
    hexa = {}
    for champ in ("population", "loin", "d_pond"):
        h = s.run_tool("a5Aggregate", input=couche_adr, system="H3", resolution=9, field=champ, output=f"hex_{champ}").to_geopandas()
        somme = next(c for c in h.columns if c.endswith("_sum") or c == f"sum_{champ}" or (c.startswith("sum") and champ in c))
        hexa[champ] = h.set_index("h3")[somme]
        if champ == "population":
            geo = h[["h3", "count", "geometry"]].set_index("h3")
    hexagones = gpd.GeoDataFrame(geo.join(pd.DataFrame(hexa)), geometry="geometry", crs=4326).reset_index()
    hexagones = hexagones[hexagones["population"] > 0].reset_index(drop=True)
    hexagones["distance_moyenne_m"] = hexagones["d_pond"] / hexagones["population"]
    hexagones["part_loin"] = hexagones["loin"] / hexagones["population"]
    centres = s.run_tool("featureToPoint", input=s.add_geopandas(hexagones[["h3", "population", "distance_moyenne_m", "geometry"]], name="hexagones"), location="inside", output="centres")
    gi = s.run_tool("getisOrdGiStar", input=centres, field="distance_moyenne_m", neighborhood="Nearest points", neighbors=8, fdr=True, output="gi").to_geopandas()
    temps["hexagones_et_gi"] = time.perf_counter() - t
    col_bin = next(c for c in gi.columns if "bin" in c.lower())
    hexagones["gi_bin"] = hexagones["h3"].map(gi.set_index("h3")[col_bin]).astype(float)

    # Zones à moins de 300 m d'un PAV du flux principal.
    t = time.perf_counter()
    couche_principal = s.add_geopandas(pav[pav["flux"] == principal].reset_index(drop=True), name="pav_principal")
    zones = s.run_tool("serviceArea", network=reseau, facilities=couche_principal, breaks=str(SEUIL_CIBLE), units="Meters", outputType="Polygons", output="zones_300m").to_geopandas()
    temps["service_area"] = time.perf_counter() - t

    # 20 nouveaux PAV : candidats = centres des hexagones où des habitants sont à plus de 300 m.
    t = time.perf_counter()
    loin = adr[adr["loin"] > 0].reset_index(drop=True)
    candidats = gpd.GeoDataFrame(gi[gi["h3"].isin(hexagones.loc[hexagones["loin"] > 0, "h3"])][["h3", "geometry"]].reset_index(drop=True), crs=4326)
    couche_loin = s.add_geopandas(loin[["id", "geometry"]], name="habitants_loin")
    couche_cand = s.add_geopandas(candidats, name="candidats")
    od = table(s, s.run_tool("odCostMatrix", network=reseau, origins=couche_cand, destinations=couche_loin, units="Meters", cutoff=SEUIL_CIBLE, count=100000, snapDistance=100))
    couverture = {int(c) - 1: set((g["destination_fid"].astype(int) - 1).tolist()) for c, g in od.groupby("origin_fid")}
    choix = glouton(couverture, loin["population"].to_dict(), NOUVEAUX_PAV)
    temps["nouveaux_pav"] = time.perf_counter() - t
    nouveaux = [{"rang": i + 1, "lon": candidats.geometry[c].x, "lat": candidats.geometry[c].y, "habitants_rapproches": g, "iris": loin.loc[list(couverture[c])[0], "nom_iris"] if couverture[c] else None} for i, (c, g) in enumerate(choix)]
    gagne = float(sum(g for _, g in choix))
    p_tot = float(adr["population"].sum())
    avant = resultats[principal]["part_a_moins_de"][str(SEUIL_CIBLE)]

    par_arrondissement = []
    adr["arrondissement"] = adr["code_iris"].str[:5]
    for code, g in adr.dropna(subset=["code_iris"]).groupby("arrondissement"):
        par_arrondissement.append({"code": code, "habitants": float(g["population"].sum()), "part_300m": part_a_moins_de(g[dcol], g["population"], SEUIL_CIBLE), "distance_mediane_m": mediane_ponderee(g[dcol], g["population"])})

    hexagones[["h3", "count", "population", "distance_moyenne_m", "part_loin", "gi_bin", "geometry"]].to_file(SORTIE / "hexagones.geojson", driver="GeoJSON")
    rapport = {
        "genere_le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rustgis": rustgis.__version__,
        "source": json.loads((DATA / "source.json").read_text(encoding="utf-8")),
        "adresses": n,
        "habitants": p_tot,
        "troncons": reseau.count,
        "flux_principal": principal,
        "flux": resultats,
        "par_arrondissement": par_arrondissement,
        "points_gi": {"chauds": int((hexagones["gi_bin"] >= 2).sum()), "froids": int((hexagones["gi_bin"] <= -2).sum())},
        "zones_300m_km2": float(zones.to_crs(2154).union_all().area / 1e6) if len(zones) else 0.0,
        "nouveaux_pav": nouveaux,
        "effet_nouveaux": {"habitants_rapproches": gagne, "part_300m_avant": avant, "part_300m_apres": avant + gagne / p_tot},
        "temps_s": {**temps, "total": time.perf_counter() - debut},
        "avis_rustgis": [m for m, _ in s.notices()][-40:],
    }
    (SORTIE / "indicateurs.json").write_text(json.dumps(sans_nan(rapport), ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    carte = json.loads(hexagones[["h3", "population", "distance_moyenne_m", "part_loin", "gi_bin", "geometry"]].to_json())
    for f in carte["features"]:
        f["geometry"]["coordinates"] = [[[round(x, 5), round(y, 5)] for x, y in a] for a in f["geometry"]["coordinates"]]
    points = [[round(g.x, 5), round(g.y, 5)] for g in pav[pav["flux"] == principal].geometry]
    (DOCS / "donnees.json").write_text(json.dumps(sans_nan({**rapport, "carte": carte, "pav_principal": points}), ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps(sans_nan({k: rapport[k] for k in ("habitants", "flux", "effet_nouveaux", "points_gi", "temps_s")}), ensure_ascii=False, indent=1))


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


if __name__ == "__main__":
    main()
