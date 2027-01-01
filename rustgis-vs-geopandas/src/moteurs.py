"""La même chaîne de géotraitements, écrite deux fois : avec RustGIS et avec GeoPandas.

Chaque moteur expose les mêmes huit opérations. Une opération prend les couches d'entrée déjà
chargées et rend un GeoDataFrame en WGS 84 (EPSG:4326) : c'est ce résultat que `comparer.py`
confronte d'un moteur à l'autre. Le chronomètre ne mesure que l'opération elle-même ; la
conversion du résultat en GeoDataFrame pour la comparaison n'est pas comptée.

Les deux moteurs ne mesurent pas de la même façon :

- RustGIS travaille en longitude/latitude et mesure sur l'ellipsoïde WGS 84 (distances et
  surfaces géodésiques) ;
- GeoPandas (GEOS) calcule dans le plan : la chaîne projette donc en Lambert azimutale
  équivalente centrée sur Marseille, qui conserve exactement les surfaces et déforme les
  distances de moins de 0,01 % à l'échelle de la ville. La reprojection fait partie du travail
  de GeoPandas et entre dans son temps.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import pandas as pd

# Lambert azimutale équivalente centrée sur Marseille : surfaces exactes.
LAEA_MARSEILLE = "+proj=laea +lat_0=43.28 +lon_0=5.38 +x_0=0 +y_0=0 +ellps=GRS80 +units=m +no_defs"

OPERATIONS = ["lecture", "surface", "tampon", "jointure", "comptage", "fusion", "decoupe", "intersection"]

LIBELLES = {
    "lecture": "Lecture des quatre couches GeoJSON",
    "surface": "Surface de chaque bâtiment",
    "tampon": "Tampon de 10 m autour de chaque bâtiment",
    "jointure": "Parcelle de chaque adresse (point dans polygone)",
    "comptage": "Nombre d'adresses par arrondissement",
    "fusion": "Fusion des parcelles par arrondissement",
    "decoupe": "Découpe des bâtiments par le 1er arrondissement",
    "intersection": "Intersection bâtiments × arrondissements",
}

TAMPON_M = 10.0
# RustGIS trace un quart de cercle en 32 segments (mesuré : 133 sommets autour d'un rectangle).
# GEOS en trace 8 par défaut, ce qui rend des tampons 0,11 % plus petits : on aligne GEOS sur 32
# pour comparer le même objet. Le coût de ces sommets en plus entre dans le temps de GeoPandas.
TAMPON_SEGMENTS = 32
ARRONDISSEMENT_DECOUPE = "13201"


@dataclass
class Entrees:
    """Les quatre fichiers GeoJSON de la chaîne."""

    batiments: Path
    parcelles: Path
    adresses: Path
    arrondissements: Path


@dataclass
class Mesure:
    """Le résultat d'une opération et ses temps (secondes, une valeur par répétition)."""

    resultat: gpd.GeoDataFrame | pd.DataFrame | None
    temps: list[float] = field(default_factory=list)


def _chrono(fonction, repetitions: int):
    """Exécute `fonction` `repetitions` fois ; rend le dernier résultat et les temps."""
    temps, resultat = [], None
    for _ in range(repetitions):
        debut = time.perf_counter()
        resultat = fonction()
        temps.append(time.perf_counter() - debut)
    return resultat, temps


class MoteurGeoPandas:
    """La chaîne avec GeoPandas, Shapely 2 (GEOS) et pyogrio."""

    nom = "GeoPandas"

    def __init__(self, entrees: Entrees):
        self.entrees = entrees
        self.couches: dict[str, gpd.GeoDataFrame] = {}

    def charger(self) -> None:
        for nom in ("batiments", "parcelles", "adresses", "arrondissements"):
            self.couches[nom] = gpd.read_file(getattr(self.entrees, nom), engine="pyogrio")

    def _plan(self, nom: str, valider: bool = False) -> gpd.GeoDataFrame:
        """La couche dans le plan LAEA. `valider` répare les géométries invalides (make_valid) :
        GEOS refuse une fusion ou une superposition sur une géométrie invalide (« TopologyException »),
        ce qu'on rencontre dans le cadastre réel. La réparation est comptée dans le temps."""
        g = self.couches[nom].to_crs(LAEA_MARSEILLE)
        if valider:
            invalides = ~g.is_valid
            if invalides.any():
                g = g.copy()
                g.loc[invalides, "geometry"] = g.loc[invalides, "geometry"].make_valid()
        return g

    def invalides(self) -> dict:
        """Nombre de géométries invalides (au sens de GEOS) par couche lue."""
        return {n: int((~g.is_valid).sum()) for n, g in self.couches.items()}

    def operation(self, nom: str) -> gpd.GeoDataFrame | pd.DataFrame:
        c = self.couches
        if nom == "lecture":
            self.charger()
            return pd.DataFrame({"couche": list(c), "entites": [len(g) for g in c.values()]})
        if nom == "surface":
            b = self._plan("batiments")
            return pd.DataFrame({"id": b["id"].values, "surface_m2": b.area.values})
        if nom == "tampon":
            b = self._plan("batiments")
            t = b[["id"]].copy()
            t["geometry"] = b.buffer(TAMPON_M, quad_segs=TAMPON_SEGMENTS)
            t = gpd.GeoDataFrame(t, geometry="geometry", crs=LAEA_MARSEILLE)
            t["surface_m2"] = t.area
            return t.to_crs(4326)
        if nom == "jointure":
            j = gpd.sjoin(c["adresses"][["id", "geometry"]], c["parcelles"][["id", "geometry"]].rename(columns={"id": "parcelle"}), predicate="within", how="left")
            j = j.drop_duplicates("id")
            return pd.DataFrame({"id": j["id"].values, "parcelle": j["parcelle"].values})
        if nom == "comptage":
            j = gpd.sjoin(c["adresses"][["geometry"]], c["arrondissements"][["code", "geometry"]], predicate="within")
            n = j.groupby("code").size()
            return pd.DataFrame({"code": c["arrondissements"]["code"].values, "adresses": n.reindex(c["arrondissements"]["code"]).fillna(0).astype(int).values})
        if nom == "fusion":
            p = self._plan("parcelles", valider=True)
            f = p[["commune", "geometry"]].dissolve(by="commune", as_index=False)
            f["surface_m2"] = f.area
            return f.to_crs(4326)
        if nom == "decoupe":
            a = self._plan("arrondissements", valider=True)
            zone = a[a["code"] == ARRONDISSEMENT_DECOUPE]
            d = gpd.clip(self._plan("batiments", valider=True)[["id", "geometry"]], zone)
            d["surface_m2"] = d.area
            return d.to_crs(4326)
        if nom == "intersection":
            i = gpd.overlay(self._plan("batiments", valider=True)[["id", "geometry"]], self._plan("arrondissements", valider=True)[["code", "geometry"]], how="intersection", keep_geom_type=True)
            i["surface_m2"] = i.area
            return i.to_crs(4326)
        raise ValueError(f"opération inconnue : {nom}")

    def mesurer(self, nom: str, repetitions: int = 3) -> Mesure:
        resultat, temps = _chrono(lambda: self.operation(nom), repetitions)
        return Mesure(resultat, temps)


class MoteurRustGIS:
    """La chaîne avec le moteur de RustGIS, appelé depuis Python (paquet `rustgis`)."""

    nom = "RustGIS"

    def __init__(self, entrees: Entrees, threads: int | None = None):
        import rustgis

        self.entrees = entrees
        self.session = rustgis.Session()
        if threads is not None:
            self.session.run("gp.threads", threads=threads)
        self.threads = threads
        self.couches = {}

    def charger(self) -> None:
        s = self.session
        for couche in list(self.couches.values()):
            couche.remove()
        self.couches = {}
        for nom in ("batiments", "parcelles", "adresses", "arrondissements"):
            couche = s.add_data(str(getattr(self.entrees, nom)), name=nom)
            if not hasattr(couche, "count"):
                raise RuntimeError(f"RustGIS n'a pas lu {nom} comme une couche : {couche}")
            self.couches[nom] = couche

    def _outil(self, outil: str, **params):
        return self.session.run_tool(outil, **params)

    def operation(self, nom: str):
        """Rend la couche (ou le résultat) de RustGIS, sans conversion."""
        if nom == "lecture":
            self.charger()
            return {n: l.count for n, l in self.couches.items()}
        c = self.couches
        if nom == "surface":
            self._outil("calculateGeometry", input=c["batiments"])
            return c["batiments"]
        if nom == "tampon":
            return self._outil("buffer", input=c["batiments"], distance=TAMPON_M, units="Meters", output="tampon")
        if nom == "jointure":
            return self._outil("spatialJoin", target=c["adresses"], join=c["parcelles"], match="Within", operation="Join one to one", keepAll="Keep all", output="jointure")
        if nom == "comptage":
            return self._outil("countPoints", polygons=c["arrondissements"], points=c["adresses"], output="comptage")
        if nom == "fusion":
            return self._outil("dissolve", input=c["parcelles"], field="commune", output="fusion")
        if nom == "decoupe":
            a = c["arrondissements"].to_geopandas()
            zone = self.session.add_geopandas(a[a["code"] == ARRONDISSEMENT_DECOUPE][["code", "geometry"]], name="zone")
            try:
                return self._outil("clip", input=c["batiments"], clip=zone, output="decoupe")
            finally:
                zone.remove()
        if nom == "intersection":
            return self._outil("intersect", input=c["batiments"], overlay=c["arrondissements"], output="intersection")
        raise ValueError(f"opération inconnue : {nom}")

    def en_tableau(self, nom: str, brut) -> gpd.GeoDataFrame | pd.DataFrame:
        """Met le résultat de RustGIS sous la forme que rend GeoPandas (hors chronomètre)."""
        if nom == "lecture":
            return pd.DataFrame({"couche": list(brut), "entites": list(brut.values())})
        g = brut.to_geopandas()
        if nom == "surface":
            return pd.DataFrame({"id": g["id"].values, "surface_m2": g["area_km2"].values * 1e6})
        if nom == "jointure":
            col = "join_id" if "join_id" in g else "parcelle"
            return pd.DataFrame({"id": g["id"].values, "parcelle": g[col].values})
        if nom == "comptage":
            return pd.DataFrame({"code": g["code"].values, "adresses": g["point_count"].astype(int).values})
        # Couches géométriques : la surface est recalculée de la même façon pour les deux moteurs.
        g = g.set_crs(4326, allow_override=True)
        g["surface_m2"] = g.to_crs(LAEA_MARSEILLE).area
        return g

    def mesurer(self, nom: str, repetitions: int = 3) -> Mesure:
        temps, brut = [], None
        for i in range(repetitions):
            if brut is not None and nom not in ("lecture", "surface"):
                brut.remove()
            debut = time.perf_counter()
            brut = self.operation(nom)
            temps.append(time.perf_counter() - debut)
        tableau = self.en_tableau(nom, brut)
        # Le résultat est copié : la couche est retirée, pour que la mémoire que RustGIS tient
        # ne grossisse pas d'une opération à l'autre. RustGIS règle la mémoire permise à un
        # tampon sur ce qu'il tient déjà (un quart de la mémoire de la machine, moins quand il en
        # occupe plus de la moitié).
        if nom not in ("lecture", "surface"):
            brut.remove()
        return Mesure(tableau, temps)

    def fermer(self) -> None:
        """Retire toutes les couches de la session."""
        for couche in list(self.couches.values()):
            couche.remove()
        self.couches = {}
