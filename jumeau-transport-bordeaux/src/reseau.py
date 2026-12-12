"""Réseau TBM (Bordeaux) : horaires théoriques (GTFS), connexions pour le calcul d'itinéraires, tracés des lignes.

Le GTFS et les flux temps réel viennent du même producteur (Mecatran) : les identifiants de courses coïncident.
"""
from __future__ import annotations

import io
import time
import unicodedata
import zipfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
URL_GTFS = "https://www.data.gouv.fr/api/1/datasets/r/10b87ffe-e6bb-494d-93df-bb6019e223d9"
PARIS = ZoneInfo("Europe/Paris")
VITESSE_MARCHE = 4.5 / 3.6     # m/s
MARCHE_MAX_ACCES = 600         # m, entre un lieu et un arrêt
MARCHE_MAX_CORRESP = 250       # m, correspondance à pied entre deux arrêts


def telecharger_gtfs(force: bool = False) -> Path:
    DATA.mkdir(exist_ok=True)
    f = DATA / "tbm_gtfs.zip"
    if f.exists() and not force and time.time() - f.stat().st_mtime < 86400:
        return f
    r = requests.get(URL_GTFS, timeout=300)
    r.raise_for_status()
    f.write_bytes(r.content)
    return f


def lire(z: zipfile.ZipFile, nom: str, **kw) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(z.read(nom)), dtype=str, keep_default_na=False, **kw)


def normaliser(nom: str) -> str:
    s = unicodedata.normalize("NFKD", str(nom)).encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("-", " ").replace("'", " ").split())


def services_actifs(z: zipfile.ZipFile, jour: date) -> set[str]:
    noms = set(z.namelist())
    actifs: set[str] = set()
    j = jour.strftime("%Y%m%d")
    if "calendar.txt" in noms:
        cal = lire(z, "calendar.txt")
        col = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"][jour.weekday()]
        ok = (cal[col] == "1") & (cal["start_date"] <= j) & (cal["end_date"] >= j)
        actifs |= set(cal.loc[ok, "service_id"])
    if "calendar_dates.txt" in noms:
        cd = lire(z, "calendar_dates.txt")
        cd = cd[cd["date"] == j]
        actifs |= set(cd.loc[cd["exception_type"] == "1", "service_id"])
        actifs -= set(cd.loc[cd["exception_type"] == "2", "service_id"])
    return actifs


def en_secondes(h: pd.Series) -> np.ndarray:
    p = h.str.split(":", expand=True).astype(int)
    return (p[0] * 3600 + p[1] * 60 + p[2]).to_numpy()


def minuit(jour: date) -> int:
    """Instant Unix du « midi moins 12 h » du jour de service (référence des horaires GTFS)."""
    midi = datetime(jour.year, jour.month, jour.day, 12, tzinfo=PARIS)
    return int(midi.timestamp()) - 12 * 3600


class Reseau:
    """Horaires théoriques d'un jour de service."""

    def __init__(self, gtfs: Path, jour: date):
        self.jour = jour
        with zipfile.ZipFile(gtfs) as z:
            stops = lire(z, "stops.txt")
            if "location_type" in stops:
                stops = stops[stops["location_type"].isin(["0", ""])]
            self.stops = stops[["stop_id", "stop_name", "stop_lat", "stop_lon"]].copy()
            self.stops[["stop_lat", "stop_lon"]] = self.stops[["stop_lat", "stop_lon"]].astype(float)
            self.stops = self.stops.reset_index(drop=True)
            routes = lire(z, "routes.txt")
            for c in ("route_short_name", "route_long_name", "route_color", "route_type"):
                if c not in routes:
                    routes[c] = ""
            self.routes = routes[["route_id", "route_short_name", "route_long_name", "route_type", "route_color"]].copy()
            trips = lire(z, "trips.txt")
            for c in ("direction_id", "shape_id"):
                if c not in trips:
                    trips[c] = ""
            self.trips_tous = trips[["trip_id", "route_id", "service_id", "direction_id", "shape_id"]].copy()
            self.trips = self.trips_tous[self.trips_tous["service_id"].isin(services_actifs(z, jour))].copy()
            st = lire(z, "stop_times.txt", usecols=["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"])
            self.shapes = lire(z, "shapes.txt") if "shapes.txt" in z.namelist() else pd.DataFrame()
        st = st[st["trip_id"].isin(self.trips["trip_id"])].copy()
        st["stop_sequence"] = st["stop_sequence"].astype(int)
        st["arr"], st["dep"] = en_secondes(st["arrival_time"]), en_secondes(st["departure_time"])
        self.stop_times = st.drop(columns=["arrival_time", "departure_time"]).sort_values(["trip_id", "stop_sequence"]).reset_index(drop=True)
        self.stops["nom"] = self.stops["stop_name"].map(normaliser)
        self.xy = projeter(self.stops["stop_lat"].to_numpy(), self.stops["stop_lon"].to_numpy())
        self.index = {s: i for i, s in enumerate(self.stops["stop_id"])}

    def ligne_de_course(self) -> pd.DataFrame:
        return self.trips.merge(self.routes, on="route_id", how="left")[["trip_id", "route_id", "route_short_name", "route_type", "direction_id"]]

    def connexions(self, horaires: pd.DataFrame | None = None) -> pd.DataFrame:
        """Connexions élémentaires arrêt i -> arrêt i+1 d'une même course (horaires théoriques ou observés)."""
        st = self.stop_times if horaires is None else horaires
        st = st[st["stop_id"].isin(self.index)].sort_values(["trip_id", "stop_sequence"])
        nxt = st.groupby("trip_id")[["stop_id", "arr"]].shift(-1)
        c = pd.DataFrame({"trip": st["trip_id"].to_numpy(), "de": st["stop_id"].to_numpy(), "a": nxt["stop_id"].to_numpy(),
                          "dep": st["dep"].to_numpy(), "arr": nxt["arr"].to_numpy()}).dropna()
        c = c[c["arr"] >= c["dep"]]
        return c.sort_values("dep").reset_index(drop=True)


def projeter(lat, lon, lat0: float = 44.84) -> np.ndarray:
    """Projection équirectangulaire locale en mètres, suffisante à l'échelle d'une agglomération."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    return np.c_[np.radians(lon) * 6371000 * np.cos(np.radians(lat0)), np.radians(lat) * 6371000]


class Itineraires:
    """Connection Scan Algorithm : heure d'arrivée au plus tôt à chaque arrêt depuis une origine."""

    def __init__(self, reseau: Reseau, connexions: pd.DataFrame):
        self.r = reseau
        idx = reseau.index
        self.de = connexions["de"].map(idx).to_numpy()
        self.a = connexions["a"].map(idx).to_numpy()
        self.dep = connexions["dep"].to_numpy(float)
        self.arr = connexions["arr"].to_numpy(float)
        codes, self.course = np.unique(connexions["trip"].to_numpy(), return_inverse=True)
        self.n_courses = len(codes)
        self.arbre = cKDTree(reseau.xy)
        voisins = self.arbre.query_ball_tree(self.arbre, MARCHE_MAX_CORRESP)
        self.voisins = [(np.array(v), np.linalg.norm(reseau.xy[v] - reseau.xy[i], axis=1) / VITESSE_MARCHE) for i, v in enumerate(voisins)]

    def depuis(self, xy_origine: np.ndarray, t0: float, duree_max: float = 5400) -> np.ndarray:
        n = len(self.r.stops)
        arrivee = np.full(n, np.inf)
        for i in self.arbre.query_ball_point(xy_origine, MARCHE_MAX_ACCES):
            arrivee[i] = t0 + np.linalg.norm(self.r.xy[i] - xy_origine) / VITESSE_MARCHE
        a_bord = np.zeros(self.n_courses, bool)
        de, a, dep, arr, course = self.de, self.a, self.dep, self.arr, self.course
        for k in range(np.searchsorted(dep, t0), len(dep)):
            if dep[k] > t0 + duree_max:
                break
            c = course[k]
            if a_bord[c] or arrivee[de[k]] <= dep[k]:
                a_bord[c] = True
                if arr[k] < arrivee[a[k]]:
                    v, tm = self.voisins[a[k]]
                    np.minimum.at(arrivee, v, arr[k] + tm)
        return arrivee - t0


class Acces:
    """Liens à pied entre des lieux et les arrêts à moins de 600 m, calculés une fois."""

    def __init__(self, xy_arrets: np.ndarray, xy_points: np.ndarray):
        self.xy_points = xy_points
        voisins = cKDTree(xy_arrets).query_ball_point(xy_points, MARCHE_MAX_ACCES)
        self.point = np.repeat(np.arange(len(xy_points)), [len(v) for v in voisins])
        self.arret = np.fromiter((a for v in voisins for a in v), int, count=len(self.point))
        self.marche = np.linalg.norm(xy_arrets[self.arret] - xy_points[self.point], axis=1) / VITESSE_MARCHE

    def temps(self, temps_arrets: np.ndarray, xy_origine: np.ndarray) -> np.ndarray:
        """Temps (s) vers chaque lieu : meilleur arrêt puis marche, ou marche directe depuis l'origine."""
        t = np.linalg.norm(self.xy_points - xy_origine, axis=1) / VITESSE_MARCHE
        np.minimum.at(t, self.point, temps_arrets[self.arret] + self.marche)
        return t
