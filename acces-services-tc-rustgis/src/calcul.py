"""Accès aux services en transports en commun à Marseille, calculé avec RustGIS.

    python src/donnees.py      # données publiques dans data/
    python src/calcul.py       # calcul, puis outputs/ et docs/donnees.json

Chaîne, entièrement dans RustGIS (paquet Python `rustgis`) :

1. Les 94 000 adresses de la Base Adresse Nationale sont comptées par hexagone H3 de
   résolution 9 (`a5Aggregate`, environ 0,1 km²) ; le centre de chaque hexagone devient un point
   de départ (`featureToPoint`) et reçoit son IRIS (`spatialJoin`).
2. La population de chaque IRIS (recensement 2021) est répartie entre ses hexagones au prorata
   des adresses : un hexagone qui porte 10 % des adresses de l'IRIS reçoit 10 % de ses habitants.
3. Depuis chaque hexagone, `transitAccess` compte les hôpitaux, lycées et sites universitaires
   atteints à pied et en transports en commun (horaires réels de la RTM, rues d'OpenStreetMap),
   en partant entre 8 h et 8 h 30 un mardi (médiane des départs minute par minute).
4. `getisOrdGiStar` repère les points chauds et froids de l'accès aux hôpitaux ;
   `transitIsochrone` dessine ce qu'on atteint en 15, 30 et 45 minutes depuis deux hexagones
   représentatifs, l'un dans un point froid, l'autre dans un point chaud.

Les revenus (Filosofi 2021, revenu disponible médian par IRIS) servent à lire les écarts d'accès
selon le niveau de vie du quartier.
"""

from __future__ import annotations

import io
import json
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
DATA, SORTIE, DOCS = RACINE / "data", RACINE / "outputs", RACINE / "docs"

SERVICES = {"hopitaux": "Hôpitaux", "lycees": "Lycées", "universites": "Sites universitaires"}
SEUILS = [30, 45]
HEURE, FENETRE = "08:00", 30
RESOLUTION_H3 = 9


# ---------------------------------------------------------------------------------------------
# Fonctions pures (testées)
# ---------------------------------------------------------------------------------------------

def services_actifs(calendrier: pd.DataFrame | None, exceptions: pd.DataFrame | None, jour: date) -> set[str]:
    """Services GTFS qui roulent ce jour (calendar.txt et calendar_dates.txt)."""
    j = jour.strftime("%Y%m%d")
    actifs: set[str] = set()
    if calendrier is not None and len(calendrier):
        col = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"][jour.weekday()]
        ok = (calendrier[col].astype(str) == "1") & (calendrier["start_date"].astype(str) <= j) & (calendrier["end_date"].astype(str) >= j)
        actifs |= set(calendrier.loc[ok, "service_id"].astype(str))
    if exceptions is not None and len(exceptions):
        e = exceptions[exceptions["date"].astype(str) == j]
        actifs |= set(e.loc[e["exception_type"].astype(str) == "1", "service_id"].astype(str))
        actifs -= set(e.loc[e["exception_type"].astype(str) == "2", "service_id"].astype(str))
    return actifs


def mardi_type(calendrier: pd.DataFrame | None, exceptions: pd.DataFrame | None) -> date:
    """Le mardi de la période couverte par les horaires où roulent le plus de services :
    un jour de semaine ordinaire, hors vacances scolaires et jours fériés quand il y en a."""
    dates = []
    if calendrier is not None and len(calendrier):
        dates += list(calendrier["start_date"].astype(str)) + list(calendrier["end_date"].astype(str))
    if exceptions is not None and len(exceptions):
        dates += list(exceptions["date"].astype(str))
    debut, fin = (pd.to_datetime(min(dates)).date(), pd.to_datetime(max(dates)).date())
    jour = debut + timedelta(days=(1 - debut.weekday()) % 7)
    meilleur, n_max = jour, -1
    while jour <= fin:
        n = len(services_actifs(calendrier, exceptions, jour))
        if n > n_max:
            meilleur, n_max = jour, n
        jour += timedelta(days=7)
    return meilleur


def repartir_population(hexagones: pd.DataFrame, iris: pd.DataFrame) -> pd.Series:
    """Population de chaque hexagone : celle de son IRIS, au prorata de ses adresses.

    `hexagones` : colonnes code_iris et adresses ; `iris` : code_iris et population."""
    total = hexagones.groupby("code_iris")["adresses"].transform("sum")
    pop = hexagones["code_iris"].map(iris.set_index("code_iris")["population"]).astype(float)
    return (pop * hexagones["adresses"] / total).fillna(0.0)


def part_desservie(population: pd.Series, atteints: pd.Series) -> float:
    """Part de la population qui atteint au moins un équipement."""
    p = population.to_numpy(float)
    return float(p[atteints.to_numpy(float) >= 1].sum() / p.sum()) if p.sum() else float("nan")


def mediane_ponderee(valeurs: pd.Series, poids: pd.Series) -> float:
    """Médiane pondérée (par la population) : la valeur au-dessous de laquelle vit la moitié des habitants."""
    ordre = np.argsort(valeurs.to_numpy(float))
    v, w = valeurs.to_numpy(float)[ordre], poids.to_numpy(float)[ordre]
    cumul = np.cumsum(w)
    return float(v[np.searchsorted(cumul, cumul[-1] / 2)]) if cumul[-1] > 0 else float("nan")


def quintiles_de_revenu(revenu: pd.Series, population: pd.Series) -> pd.Series:
    """Quintile de revenu (1 = les 20 % d'habitants des IRIS les plus modestes), pondéré par la population."""
    ok = revenu.notna()
    ordre = revenu[ok].sort_values(kind="stable").index
    cumul = population[ordre].cumsum() / population[ordre].sum()
    q = pd.Series(np.nan, index=revenu.index)
    q[ordre] = np.minimum(np.ceil(cumul * 5), 5)
    return q


# ---------------------------------------------------------------------------------------------
# Chaîne RustGIS
# ---------------------------------------------------------------------------------------------

def sans_nan(v):
    """JSON strict : NaN devient null, et les nombres NumPy des nombres ordinaires."""
    if isinstance(v, (float, np.floating)):
        return None if v != v else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, dict):
        return {k: sans_nan(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [sans_nan(x) for x in v]
    return v


def lire_gtfs(chemin: Path, nom: str) -> pd.DataFrame | None:
    with zipfile.ZipFile(chemin) as z:
        return pd.read_csv(io.BytesIO(z.read(nom)), dtype=str) if nom in z.namelist() else None


def nouveau_champ(avant: list[str], apres: list[str]) -> str:
    nouveaux = [c for c in apres if c not in avant]
    if len(nouveaux) != 1:
        raise RuntimeError(f"champ de résultat ambigu : {nouveaux}")
    return nouveaux[0]


def main() -> None:
    import geopandas as gpd
    import rustgis

    debut = time.perf_counter()
    SORTIE.mkdir(exist_ok=True)
    gtfs, rues = DATA / "rtm_gtfs.zip", DATA / "marseille.osm.pbf"
    jour = mardi_type(lire_gtfs(gtfs, "calendar.txt"), lire_gtfs(gtfs, "calendar_dates.txt"))
    print("jour retenu :", jour)

    s = rustgis.Session()
    adresses = s.add_data(str(DATA / "adresses.geojson"), name="adresses")
    iris = s.add_data(str(DATA / "iris.geojson"), name="iris")
    temps = {}

    t = time.perf_counter()
    hexa = s.run_tool("a5Aggregate", input=adresses, system="H3", resolution=RESOLUTION_H3, output="hexagones")
    centres = s.run_tool("featureToPoint", input=hexa, location="inside", output="centres")
    avec_iris = s.run_tool("spatialJoin", target=centres, join=iris, match="Within", keepAll="Keep only matching", output="centres_iris")
    temps["hexagones"] = time.perf_counter() - t

    origines = avec_iris.to_geopandas()
    table_iris = pd.read_csv(DATA / "iris.csv", dtype={"code_iris": str})
    table_iris["population"] = pd.to_numeric(table_iris["population"], errors="coerce")
    table_iris["revenu_median"] = pd.to_numeric(table_iris["revenu_median"], errors="coerce")
    # Les champs venus de l'IRIS arrivent préfixés par spatialJoin (join_…).
    origines = origines.rename(columns={"count": "adresses", "join_code_iris": "code_iris", "join_nom_iris": "nom_iris"})
    origines["population"] = repartir_population(origines, table_iris)
    origines["revenu_median"] = origines["code_iris"].map(table_iris.set_index("code_iris")["revenu_median"])
    origines = origines[["h3", "code_iris", "nom_iris", "adresses", "population", "revenu_median", "geometry"]].reset_index(drop=True)
    depart = s.add_geopandas(origines, name="origines")

    destinations = {k: s.add_data(str(DATA / f"{k}.geojson"), name=k) for k in SERVICES}
    for k, couche in destinations.items():
        for m in SEUILS:
            t = time.perf_counter()
            avant = list(depart.fields)
            res = s.run_tool("transitAccess", streets=str(rues), timetable=str(gtfs), origins=depart, destinations=couche, date=str(jour), time=HEURE, window=FENETRE, minutes=m, output=f"acces_{k}_{m}")
            temps[f"{k}_{m}"] = time.perf_counter() - t
            g = res.to_geopandas()
            champ = nouveau_champ(avant, list(g.columns.drop("geometry")))
            origines[f"{k}_{m}"] = pd.to_numeric(g[champ], errors="coerce").fillna(0).astype(int).values
            res.remove()
            print(f"{k} en {m} min : {temps[f'{k}_{m}']:.1f} s (champ {champ})")

    # Points chauds et froids de l'accès aux hôpitaux en 30 minutes.
    t = time.perf_counter()
    depart.remove()
    depart = s.add_geopandas(origines, name="origines")
    gi = s.run_tool("getisOrdGiStar", input=depart, field="hopitaux_30", neighborhood="Nearest points", neighbors=8, fdr=True, output="gi").to_geopandas()
    temps["getis_ord"] = time.perf_counter() - t
    col_bin = next(c for c in gi.columns if "bin" in c.lower())
    col_z = next(c for c in gi.columns if c.lower() in ("gi_z", "z", "zscore", "z_score") or c.lower().endswith("zscore") or c.lower().startswith("gi_z"))
    origines["gi_bin"] = pd.to_numeric(gi[col_bin], errors="coerce").values
    origines["gi_z"] = pd.to_numeric(gi[col_z], errors="coerce").values

    # Deux isochrones : l'hexagone le plus peuplé d'un point froid, et celui d'un point chaud.
    isochrones = {}
    for nom, masque in (("point_froid", origines["gi_bin"] <= -2), ("point_chaud", origines["gi_bin"] >= 2)):
        if not masque.any():
            continue
        o = origines[masque].sort_values("population", ascending=False).iloc[0]
        t = time.perf_counter()
        iso = s.run_tool("transitIsochrone", streets=str(rues), timetable=str(gtfs), point=f"{o.geometry.x:.6f}, {o.geometry.y:.6f}", date=str(jour), time=HEURE, minutes="15, 30, 45", output=f"iso_{nom}")
        temps[f"isochrone_{nom}"] = time.perf_counter() - t
        g = iso.to_geopandas().set_crs(4326, allow_override=True)
        g["surface_km2"] = g.to_crs(2154).area / 1e6
        isochrones[nom] = {"iris": o["nom_iris"], "lon": o.geometry.x, "lat": o.geometry.y, "geojson": json.loads(g.to_json())}

    # Indicateurs.
    pop = origines["population"]
    origines["quintile"] = quintiles_de_revenu(origines["revenu_median"], pop)
    indicateurs = {}
    for k in SERVICES:
        for m in SEUILS:
            col = f"{k}_{m}"
            par_q = {}
            for q in range(1, 6):
                sel = origines["quintile"] == q
                par_q[str(q)] = {"part_desservie": part_desservie(pop[sel], origines.loc[sel, col]), "mediane": mediane_ponderee(origines.loc[sel, col], pop[sel])}
            indicateurs[col] = {"part_desservie": part_desservie(pop, origines[col]), "mediane": mediane_ponderee(origines[col], pop), "par_quintile": par_q}
    quintiles = {str(q): {"population": float(pop[origines["quintile"] == q].sum()), "revenu_max": float(origines.loc[origines["quintile"] == q, "revenu_median"].max())} for q in range(1, 6)}

    hexagones = hexa.to_geopandas()[["h3", "geometry"]].merge(origines.drop(columns="geometry"), on="h3")
    hexagones.to_file(SORTIE / "acces.geojson", driver="GeoJSON")
    rapport = {
        "genere_le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "jour": str(jour),
        "heure": HEURE,
        "fenetre_min": FENETRE,
        "rustgis": rustgis.__version__,
        "source": json.loads((DATA / "source.json").read_text(encoding="utf-8")),
        "hexagones": int(len(hexagones)),
        "population": float(pop.sum()),
        "population_iris": float(table_iris["population"].sum()),
        "services": SERVICES,
        "seuils": SEUILS,
        "indicateurs": indicateurs,
        "quintiles": quintiles,
        "points_gi": {"chauds": int((origines["gi_bin"] >= 2).sum()), "froids": int((origines["gi_bin"] <= -2).sum())},
        "isochrones": isochrones,
        "temps_s": {**temps, "total": time.perf_counter() - debut},
        "avis_rustgis": [m for m, _ in s.notices()][-40:],
    }
    (SORTIE / "indicateurs.json").write_text(json.dumps(sans_nan({k: v for k, v in rapport.items() if k != "isochrones"}), ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    carte = json.loads(hexagones.to_json())
    for f in carte["features"]:
        f["geometry"]["coordinates"] = [[[round(x, 5), round(y, 5)] for x, y in anneau] for anneau in f["geometry"]["coordinates"]]
    (DOCS / "donnees.json").write_text(json.dumps(sans_nan({**rapport, "carte": carte}), ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in rapport.items() if k in ("jour", "hexagones", "population", "indicateurs", "points_gi", "temps_s")}, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
