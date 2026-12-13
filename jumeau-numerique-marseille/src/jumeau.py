"""Jumeau numérique de Marseille : superposition des sources, données nouvelles et indicateurs.

Chaque source décrit la ville sur son propre support : le LiDAR au mètre, la BD TOPO au bâtiment, l'Insee au carreau de
200 m, Landsat à 30 m, la RTM à l'arrêt, Sirene à l'adresse. Les superposer crée des données qu'aucune ne contient seule :

1. habitants de chaque bâtiment (répartition du carreau de l'Insee selon les logements et les volumes) ;
2. soleil reçu et production photovoltaïque possible de chaque toit ;
3. arbres visibles, canopée du voisinage et distance au premier espace vert de chaque logement (règle 3-30-300) ;
4. température de surface au pied de chaque bâtiment ;
5. habitants et emplois accessibles en 30 et 45 minutes de transports en commun depuis chaque carreau ;
6. bâtiments et habitants exposés à la crue de référence de l'Huveaune (jumeau des crues).

Les indicateurs sont ensuite calculés à trois échelles (ville, arrondissement, carreau), puis triés : on cherche le plus
petit jeu d'indicateurs qui résume tous les autres.

Usage : python src/jumeau.py
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import subprocess
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from numba import njit, prange
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import shape

from batiments import PRODUITS, SEUIL_TOIT
from donnees import BATI, DATA, FICHIER_EV, RASTERS, ROOT, SOURCES, VERS_L93, VERS_WGS, commune, vers_l93

OUT, DOCS = ROOT / "outputs", ROOT / "docs"
RACINE = ROOT.parent
OCCUPATION, PUISSANCE_M2 = 0.6, 0.20          # part du toit favorable couverte de panneaux, kWc par m² de panneau
TOIT_MIN_M2 = 20                              # surface favorable minimale pour retenir un toit
ARBRES_MIN, CANOPEE_MIN, DISTANCE_MAX = 3, 0.30, 300.0     # règle 3-30-300
VITESSE_MARCHE = 4.5 / 3.6                    # m/s
MARCHE_ACCES, MARCHE_CORRESP = 800.0, 300.0   # m
SEUILS_TEMPS = (30, 45)                       # minutes
DEPARTS = [7 * 3600 + 30 * 60 + 600 * k for k in range(6)]   # de 7 h 30 à 8 h 20
VERS_3035 = Transformer.from_crs("EPSG:2154", "EPSG:3035", always_xy=True)
DE_3035 = Transformer.from_crs("EPSG:3035", "EPSG:2154", always_xy=True)
DE_3035_WGS = Transformer.from_crs("EPSG:3035", "EPSG:4326", always_xy=True)
USAGES = {"Résidentiel": 1, "Commercial et services": 2, "Industriel": 3, "Annexe": 4, "Agricole": 5, "Sportif": 5, "Religieux": 5}
NOMS_USAGES = {0: "Indifférencié", 1: "Résidentiel", 2: "Commerces et services", 3: "Industrie", 4: "Annexes", 5: "Autres"}
INDICATEURS = {
    "canopee": "Canopée du carreau", "canopee_voisinage": "Canopée du voisinage (600 m)", "arbres_m2_hab": "Arbres par habitant",
    "part_3_arbres": "Habitants avec 3 arbres à 25 m", "distance_espace_vert": "Distance à un espace vert", "emprise": "Part du sol bâtie",
    "hauteur_bati": "Hauteur du bâti", "mineral": "Sol minéral", "vegetation": "Sol végétalisé", "densite": "Densité de population", "temperature": "Température de surface",
    "irradiation": "Soleil reçu par les toits", "pv_kwh_hab": "Potentiel solaire par habitant", "niveau_vie": "Niveau de vie",
    "pauvrete": "Ménages pauvres", "part_65p": "65 ans et plus", "part_enfants": "Enfants de moins de 11 ans", "part_seuls": "Personnes seules",
    "part_proprietaires": "Propriétaires", "part_collectif": "Logements collectifs", "part_avant_1945": "Logements d'avant 1945",
    "habitants_45": "Habitants accessibles en 45 min", "emplois_45": "Emplois accessibles en 45 min"}
LOGS = {"arbres_m2_hab", "densite", "pv_kwh_hab", "distance_espace_vert", "habitants_45", "emplois_45"}


# ---------- Chargement ----------
def charger_batiments() -> pd.DataFrame:
    b = pd.concat([pd.read_parquet(f) for f in sorted(PRODUITS.glob("*_bat.parquet"))], ignore_index=True)
    total = len(b)
    b = b.sort_values("px", ascending=False).drop_duplicates("cleabs")
    b = b[shapely.contains_xy(commune(), b["x"].to_numpy(), b["y"].to_numpy())]
    b = b[~b["etat"].fillna("").astype(str).str.lower().str.contains("projet")].reset_index(drop=True)
    u1, u2 = b["usage_1"].fillna("").astype(str), b["usage_2"].fillna("").astype(str)
    b["residentiel"] = u1.str.contains("sidentiel") | u2.str.contains("sidentiel")
    b["usage"] = u1.map(USAGES).fillna(0).astype(int)
    b["leger"] = b["leger"].astype(str).str.lower().isin(["true", "1", "oui"])
    b["h"] = b["h_lidar"].fillna(b["hauteur_bdtopo"])
    print(f"{total:,} bâtiments lus, {len(b):,} dans la commune")
    return b


def charger_carreaux() -> pd.DataFrame:
    c = pd.read_parquet(SOURCES / "carreaux.parquet")
    c["cle"] = c["x3035"].astype(np.int64) * 10_000_000 + c["y3035"].astype(np.int64)
    lx, ly = DE_3035.transform(c["x3035"].to_numpy() + 100, c["y3035"].to_numpy() + 100)
    c["x"], c["y"] = lx, ly
    return c


def pixels_par_carreau() -> pd.DataFrame:
    p = pd.concat([pd.read_parquet(f) for f in sorted(PRODUITS.glob("*_car.parquet"))], ignore_index=True)
    return p.drop(columns="tuile").groupby("cle", as_index=False).sum()


# ---------- 1. Habitants par bâtiment ----------
def repartir_habitants(b: pd.DataFrame, c: pd.DataFrame) -> tuple[np.ndarray, dict]:
    """Les habitants de chaque carreau de l'Insee sont répartis entre ses bâtiments d'habitation, au prorata des logements
    de la BD TOPO ; quand ce nombre manque, le volume mesuré par le LiDAR est converti en logements avec le volume médian
    d'un logement à Marseille. Un carreau sans bâtiment d'habitation se rabat sur ses autres bâtiments, puis sur les
    habitations situées à moins de 150 m de son centre."""
    h = b["h"].fillna(0).to_numpy()
    volume = b["aire"].to_numpy() * h
    solide = ~b["leger"].to_numpy() & (h >= 2.5) & (b["aire"].to_numpy() >= 20)
    res = b["residentiel"].to_numpy() & solide
    log = b["logements"].fillna(0).to_numpy()
    connu = res & (log > 0)
    v_log = float(np.median(volume[connu] / log[connu])) if connu.any() else 300.0
    poids = np.where(connu, log, np.where(res, volume / v_log, 0.0))
    autres = np.where(solide & ~res & (b["usage"].to_numpy() == 0), volume / v_log, 0.0)      # usage indifférencié
    pop_c = c.set_index("cle")["ind"]
    cle = b["cle"].to_numpy()
    ind = pd.Series(cle).map(pop_c).fillna(0).to_numpy()
    tot = pd.Series(poids).groupby(cle).transform("sum").to_numpy()
    tot2 = pd.Series(autres).groupby(cle).transform("sum").to_numpy()
    pop = np.where(tot > 0, ind * poids / np.where(tot > 0, tot, 1), np.where(tot2 > 0, ind * autres / np.where(tot2 > 0, tot2, 1), 0.0))
    etape2 = float(pop[(tot == 0) & (tot2 > 0)].sum())
    servis = set(np.unique(cle[(tot > 0) | (tot2 > 0)]))
    orphelins = c[~c["cle"].isin(servis) & (c["ind"] > 0)]
    etape3 = 0.0
    if len(orphelins) and res.any():
        idx = np.nonzero(res)[0]
        arbre = cKDTree(np.c_[b["x"].to_numpy()[idx], b["y"].to_numpy()[idx]])
        for (x, y, n) in zip(orphelins["x"], orphelins["y"], orphelins["ind"]):
            v = arbre.query_ball_point([x, y], 150.0)
            if v:
                k = idx[v]
                pop[k] += n * poids[k] / poids[k].sum()
                etape3 += n
    total = float(c["ind"].sum())
    bilan = {"habitants_insee": total, "habitants_repartis": float(pop.sum()), "part_repartie": float(pop.sum() / total) if total else None,
             "part_par_logements_ou_volume": float((pop.sum() - etape2 - etape3) / total) if total else None, "part_par_autres_batiments": etape2 / total if total else None,
             "part_par_voisinage": etape3 / total if total else None, "volume_median_par_logement_m3": v_log,
             "batiments_habites": int((pop > 0).sum()), "part_logements_connus": float(connu.sum() / max(res.sum(), 1))}
    return pop, bilan


# ---------- 3. Espaces verts ----------
def distance_espaces_verts(b: pd.DataFrame) -> tuple[np.ndarray, dict]:
    f = SOURCES / FICHIER_EV
    if not f.exists():
        return np.full(len(b), np.nan), {"source": None}
    j = json.loads(f.read_text())
    geoms = [shape(g) for g in j["parcs"]] + [shape(g) for g in j["nature"]]
    if not geoms:
        return np.full(len(b), np.nan), {"source": j.get("source"), "parcs": 0, "espaces_naturels": 0}
    arbre = shapely.STRtree(geoms)
    pts = shapely.points(b["x"].to_numpy(), b["y"].to_numpy())
    (_, _), d = arbre.query_nearest(pts, return_distance=True, all_matches=False)
    return d, {"source": j.get("source"), "date": j.get("date"), "parcs": len(j["parcs"]), "espaces_naturels": len(j["nature"]),
               "surface_parcs_ha": float(sum(shape(g).area for g in j["parcs"]) / 1e4), "surface_nature_km2": float(sum(shape(g).area for g in j["nature"]) / 1e6)}


def canopee_voisinage(px: pd.DataFrame, cles: np.ndarray) -> np.ndarray:
    """Part de canopée du carreau et de ses huit voisins (600 m de côté), tous carreaux confondus, habités ou non."""
    a, v = px.set_index("cle")["arbre"], px.set_index("cle")["valides"]
    num, den = np.zeros(len(cles)), np.zeros(len(cles))
    for dx in (-200, 0, 200):
        for dy in (-200, 0, 200):
            k = pd.Series(cles + dx * 10_000_000 + dy)
            num += k.map(a).fillna(0).to_numpy()
            den += k.map(v).fillna(0).to_numpy()
    return np.where(den > 0, num / np.where(den > 0, den, 1), np.nan)


# ---------- 4. Température ----------
def lire_lst():
    f = SOURCES / "lst.npz"
    if not f.exists():
        return None
    with np.load(f, allow_pickle=False) as z:
        return {"ecart": z["ecart"], "bbox": z["bbox"], "scenes": int(z["scenes"]), "dates": [str(d) for d in z["dates"]]}


def echantillonner(lst: dict, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    e, (x0, y0, x1, y1) = lst["ecart"], lst["bbox"]
    c = np.floor((np.asarray(x) - x0) / 30).astype(int)
    r = np.floor((y1 - np.asarray(y)) / 30).astype(int)
    ok = (r >= 0) & (r < e.shape[0]) & (c >= 0) & (c < e.shape[1])
    out = np.full(len(c), np.nan)
    out[ok] = e[r[ok], c[ok]]
    return out


def temperature_carreaux(lst: dict, c: pd.DataFrame) -> np.ndarray:
    """Moyenne de 25 points répartis dans chaque carreau."""
    somme, n = np.zeros(len(c)), np.zeros(len(c))
    for dx in (20, 60, 100, 140, 180):
        for dy in (20, 60, 100, 140, 180):
            lx, ly = DE_3035.transform(c["x3035"].to_numpy() + dx, c["y3035"].to_numpy() + dy)
            v = echantillonner(lst, lx, ly)
            somme += np.nan_to_num(v)
            n += np.isfinite(v)
    return np.where(n > 0, somme / np.maximum(n, 1), np.nan)


# ---------- 5. Transports en commun ----------
def lire_gtfs(z: zipfile.ZipFile, nom: str, **kw) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(z.read(nom)), dtype=str, **kw)


def services_actifs(z: zipfile.ZipFile, jour: date) -> set[str]:
    noms, actifs, j = set(z.namelist()), set(), jour.strftime("%Y%m%d")
    if "calendar.txt" in noms:
        cal = lire_gtfs(z, "calendar.txt")
        col = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"][jour.weekday()]
        actifs |= set(cal.loc[(cal[col] == "1") & (cal["start_date"] <= j) & (cal["end_date"] >= j), "service_id"])
    if "calendar_dates.txt" in noms:
        cd = lire_gtfs(z, "calendar_dates.txt")
        cd = cd[cd["date"] == j]
        actifs |= set(cd.loc[cd["exception_type"] == "1", "service_id"])
        actifs -= set(cd.loc[cd["exception_type"] == "2", "service_id"])
    return actifs


def en_secondes(h: pd.Series) -> np.ndarray:
    p = h.str.strip().str.split(":", expand=True).astype(int)
    return (p[0] * 3600 + p[1] * 60 + p[2]).to_numpy()


def charger_reseau(fichier: Path, aujourd_hui: date | None = None) -> dict:
    """Connexions élémentaires (arrêt → arrêt suivant d'une même course) d'un mardi ordinaire : parmi les huit prochains
    mardis, celui qui compte le plus de courses."""
    aujourd_hui = aujourd_hui or date.today()
    with zipfile.ZipFile(fichier) as z:
        trips = lire_gtfs(z, "trips.txt")
        mardis = [aujourd_hui + timedelta(days=(1 - aujourd_hui.weekday()) % 7 + 7 * k) for k in range(8)]
        nb = {j: int(trips["service_id"].isin(services_actifs(z, j)).sum()) for j in mardis}
        jour = max(nb, key=nb.get)
        if nb[jour] == 0:
            raise RuntimeError("aucune course un mardi dans les huit semaines à venir")
        trips = trips[trips["service_id"].isin(services_actifs(z, jour))]
        stops = lire_gtfs(z, "stops.txt")
        if "location_type" in stops:
            stops = stops[stops["location_type"].fillna("0").isin(["0", ""])]
        stops = stops.assign(stop_lon=pd.to_numeric(stops["stop_lon"], errors="coerce"), stop_lat=pd.to_numeric(stops["stop_lat"], errors="coerce")).dropna(subset=["stop_lon", "stop_lat"])
        st = lire_gtfs(z, "stop_times.txt", usecols=["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"])
        routes = lire_gtfs(z, "routes.txt")
    st = st[st["trip_id"].isin(trips["trip_id"]) & st["stop_id"].isin(stops["stop_id"])].copy()
    st = st[st["arrival_time"].fillna("").str.contains(":") & st["departure_time"].fillna("").str.contains(":")]
    st["stop_sequence"] = st["stop_sequence"].astype(int)
    st = st.sort_values(["trip_id", "stop_sequence"])
    st["dep"], st["arr"] = en_secondes(st["departure_time"]), en_secondes(st["arrival_time"])
    nxt = st.groupby("trip_id")[["stop_id", "arr"]].shift(-1)
    conn = pd.DataFrame({"trip": st["trip_id"], "de": st["stop_id"], "a": nxt["stop_id"], "dep": st["dep"], "arr": nxt["arr"]}).dropna()
    conn = conn[(conn["dep"] >= min(DEPARTS)) & (conn["dep"] <= max(DEPARTS) + 3600)].sort_values("dep", kind="stable")
    stops = stops[stops["stop_id"].isin(set(conn["de"]) | set(conn["a"]))].reset_index(drop=True)
    x, y = VERS_L93.transform(stops["stop_lon"].to_numpy(), stops["stop_lat"].to_numpy())
    rang = {s: k for k, s in enumerate(stops["stop_id"])}
    courses = {t: k for k, t in enumerate(conn["trip"].unique())}
    modes = trips.merge(routes[["route_id", "route_type"]], on="route_id", how="left").drop_duplicates("trip_id").set_index("trip_id")["route_type"]
    return {"jour": jour.isoformat(), "xy": np.c_[x, y], "de": conn["de"].map(rang).to_numpy(np.int64), "a": conn["a"].map(rang).to_numpy(np.int64),
            "dep": conn["dep"].to_numpy(np.float64), "arr": conn["arr"].to_numpy(np.float64), "trip": conn["trip"].map(courses).to_numpy(np.int64),
            "courses": len(courses), "arrets": len(stops), "courses_du_jour": nb[jour],
            "modes": pd.Series(list(courses)).map(modes).value_counts().to_dict()}


def csr(listes: list, temps: list) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ptr = np.zeros(len(listes) + 1, np.int64)
    ptr[1:] = np.cumsum([len(v) for v in listes])
    return ptr, (np.concatenate(listes).astype(np.int64) if ptr[-1] else np.zeros(0, np.int64)), \
        (np.concatenate(temps).astype(np.float64) if ptr[-1] else np.zeros(0, np.float64))


def voisins(arbre: cKDTree, xy_arrets: np.ndarray, pts: np.ndarray, rayon: float):
    listes, temps = [], []
    for p, v in zip(pts, arbre.query_ball_point(pts, rayon)):
        v = np.array(v, dtype=np.int64)
        listes.append(v)
        temps.append(np.hypot(xy_arrets[v, 0] - p[0], xy_arrets[v, 1] - p[1]) / VITESSE_MARCHE if len(v) else np.zeros(0))
    return csr(listes, temps)


@njit(parallel=True, cache=True)
def accessibilite(o_ptr, o_arr, o_t, d_ptr, d_arr, d_t, ox, oy, dx, dy, c_de, c_a, c_dep, c_arr, c_trip, n_courses, n_arrets,
                  t_ptr, t_arr, t_t, departs, seuils, poids, v_marche, t_max):
    """Connection Scan Algorithm depuis chaque origine et pour chaque heure de départ ; somme des poids des destinations
    atteintes sous chaque seuil de temps (porte à porte, marche comprise), en moyenne sur les heures de départ."""
    no, nd, ns, nw, nq = ox.shape[0], dx.shape[0], seuils.shape[0], poids.shape[1], departs.shape[0]
    out = np.zeros((no, ns, nw))
    for o in prange(no):
        arrivee = np.empty(n_arrets)
        a_bord = np.zeros(n_courses, np.bool_)
        for q in range(nq):
            t0 = departs[q]
            arrivee[:] = np.inf
            a_bord[:] = False
            for e in range(o_ptr[o], o_ptr[o + 1]):
                arrivee[o_arr[e]] = t0 + o_t[e]
            k = np.searchsorted(c_dep, t0)
            while k < c_dep.shape[0] and c_dep[k] <= t0 + t_max:
                if a_bord[c_trip[k]] or arrivee[c_de[k]] <= c_dep[k]:
                    a_bord[c_trip[k]] = True
                    a, ta = c_a[k], c_arr[k]
                    if ta < arrivee[a]:
                        arrivee[a] = ta
                        for e in range(t_ptr[a], t_ptr[a + 1]):
                            if ta + t_t[e] < arrivee[t_arr[e]]:
                                arrivee[t_arr[e]] = ta + t_t[e]
                k += 1
            for d in range(nd):
                best = np.sqrt((dx[d] - ox[o]) ** 2 + (dy[d] - oy[o]) ** 2) / v_marche
                for e in range(d_ptr[d], d_ptr[d + 1]):
                    t = arrivee[d_arr[e]] + d_t[e] - t0
                    if t < best:
                        best = t
                for s in range(ns):
                    if best <= seuils[s]:
                        for w in range(nw):
                            out[o, s, w] += poids[d, w] / nq
    return out


def transports(c: pd.DataFrame, emplois_cle: pd.DataFrame | None) -> tuple[pd.DataFrame, dict]:
    """Habitants et emplois atteints en 30 et 45 minutes depuis le centre de chaque carreau habité."""
    f = SOURCES / "rtm_gtfs.zip"
    if not f.exists():
        return pd.DataFrame({"cle": c["cle"]}), {"disponible": False}
    r = charger_reseau(f)
    dest = pd.DataFrame({"cle": c["cle"], "x": c["x"], "y": c["y"], "ind": c["ind"]})
    if emplois_cle is not None and len(emplois_cle):
        dest = dest.merge(emplois_cle, on="cle", how="outer")
        manque = dest["x"].isna()
        lx, ly = DE_3035.transform((dest.loc[manque, "cle"] // 10_000_000).to_numpy(float) + 100, (dest.loc[manque, "cle"] % 10_000_000).to_numpy(float) + 100)
        dest.loc[manque, "x"], dest.loc[manque, "y"] = lx, ly
    else:
        dest["emplois"] = 0.0
    dest[["ind", "emplois"]] = dest[["ind", "emplois"]].fillna(0.0)
    arbre = cKDTree(r["xy"])
    o = voisins(arbre, r["xy"], c[["x", "y"]].to_numpy(), MARCHE_ACCES)
    d = voisins(arbre, r["xy"], dest[["x", "y"]].to_numpy(), MARCHE_ACCES)
    t = voisins(arbre, r["xy"], r["xy"], MARCHE_CORRESP)
    res = accessibilite(*o, *d, c["x"].to_numpy(float), c["y"].to_numpy(float), dest["x"].to_numpy(float), dest["y"].to_numpy(float),
                        r["de"], r["a"], r["dep"], r["arr"], r["trip"], r["courses"], r["arrets"], *t, np.array(DEPARTS, float),
                        np.array(SEUILS_TEMPS, float) * 60, dest[["ind", "emplois"]].to_numpy(float), VITESSE_MARCHE, 3600.0)
    out = pd.DataFrame({"cle": c["cle"].to_numpy()})
    for s, m in enumerate(SEUILS_TEMPS):
        out[f"habitants_{m}"], out[f"emplois_{m}"] = res[:, s, 0], res[:, s, 1]
    out["arrets_800m"] = np.diff(o[0])
    info = {"disponible": True, "jour": r["jour"], "arrets": r["arrets"], "courses_entre_7h30_et_9h20": r["courses"], "connexions": int(len(r["dep"])),
            "courses_du_jour": r["courses_du_jour"], "modes": {str(k): int(v) for k, v in r["modes"].items()},
            "departs": [f"{t // 3600:02d}:{t % 3600 // 60:02d}" for t in DEPARTS], "marche_acces_m": MARCHE_ACCES, "marche_correspondance_m": MARCHE_CORRESP,
            "vitesse_marche_kmh": 4.5}
    return out, info


def emplois_par_carreau() -> tuple[pd.DataFrame | None, dict]:
    f = SOURCES / "emplois.parquet"
    if not f.exists():
        return None, {"disponible": False}
    e = pd.read_parquet(f)
    total = len(e)
    e = e[e["x"].notna() & e["y"].notna()]
    e = e[shapely.contains_xy(commune().buffer(200), e["x"].to_numpy(), e["y"].to_numpy())]
    ex, ny = VERS_3035.transform(e["x"].to_numpy(), e["y"].to_numpy())
    e["cle"] = (np.floor(np.asarray(ex) / 200) * 200).astype(np.int64) * 10_000_000 + (np.floor(np.asarray(ny) / 200) * 200).astype(np.int64)
    g = e.groupby("cle", as_index=False).agg(emplois=("milieu", "sum"), emplois_bas=("bas", "sum"), emplois_haut=("haut", "sum"), etablissements=("siret", "count"))
    info = {"disponible": True, "etablissements_employeurs": int(total), "localises_dans_la_commune": int(len(e)), "emplois_milieu": float(e["milieu"].sum()),
            "emplois_bas": float(e["bas"].sum()), "emplois_haut": float(e["haut"].sum()),
            "part_dans_les_10_plus_grands": float(e["milieu"].nlargest(10).sum() / max(e["milieu"].sum(), 1))}
    return g, info


# ---------- 6. Crue de l'Huveaune ----------
def crue_huveaune(b: pd.DataFrame) -> tuple[np.ndarray, dict]:
    """Débit à Aubagne à partir duquel le bâtiment a 20 cm d'eau, d'après le jumeau des crues (rapprochement des centres)."""
    f, fr = RACINE / "jumeau-crues-huveaune" / "docs" / "batiments.geojson", RACINE / "jumeau-crues-huveaune" / "outputs" / "resultats.json"
    q = np.full(len(b), np.nan)
    if not (f.exists() and fr.exists()) or len(b) == 0:
        return q, {"disponible": False}
    feats = json.loads(f.read_text())["features"]
    centres = np.array([list(vers_l93(shape(x["geometry"])).centroid.coords[0]) for x in feats])
    d, k = cKDTree(np.c_[b["x"].to_numpy(), b["y"].to_numpy()]).query(centres, distance_upper_bound=3.0)
    ok = np.isfinite(d)
    q[k[ok]] = np.array([x["properties"]["q"] for x in feats])[ok]
    sc = json.loads(fr.read_text())["scenarios"]
    return q, {"disponible": True, "batiments_du_jumeau_crues": len(feats), "rapproches": int(ok.sum()),
               "debits": {k_: float(v["q_aubagne"]) for k_, v in sc.items() if k_ in ("frequent", "moyen", "extreme")}}


# ---------- Contrôles ----------
def controle_jumeau_detaille(b: pd.DataFrame, rendement: float) -> dict:
    """Le calcul de la ville entière est confronté, bâtiment par bâtiment, au jumeau détaillé du 3e arrondissement."""
    f = RACINE / "jumeau-soleil-chaleur-marseille" / "docs" / "batiments.geojson"
    if not f.exists():
        return {"disponible": False}
    feats = json.loads(f.read_text())["features"]
    centres = np.array([list(vers_l93(shape(x["geometry"])).centroid.coords[0]) for x in feats])
    d, k = cKDTree(np.c_[b["x"].to_numpy(), b["y"].to_numpy()]).query(centres, distance_upper_bound=2.0)
    ok = np.isfinite(d)
    if ok.sum() < 30:
        return {"disponible": False, "rapproches": int(ok.sum())}
    p = pd.DataFrame([x["properties"] for x in feats])[ok].reset_index(drop=True)
    m = b.iloc[k[ok]].reset_index(drop=True)
    # le jumeau détaillé suppose des toits plats : on le compare au calcul de la ville sur plan horizontal
    if "irr_h" in m:
        m = m.assign(irr=m["irr_h"], e_fav=m["e_fav_h"], fav_px=m["fav_px_h"])
    garde = m["irr"].notna() & (p["s"] >= 20) & (m["toit_px"] >= 20)
    p, m = p[garde], m[garde]
    prod = OCCUPATION * PUISSANCE_M2 * m["e_fav"] * rendement / 1000
    return {"disponible": True, "batiments_compares": int(len(p)), "correlation_rayonnement": float(np.corrcoef(p["r"], m["irr"])[0, 1]),
            "ecart_median_rayonnement": float(np.median(m["irr"] / p["r"] - 1)), "ecart_absolu_median_kwh_m2": float(np.median(np.abs(m["irr"] - p["r"]))),
            "part_a_moins_de_10_pct": float((np.abs(m["irr"] / p["r"] - 1) < 0.10).mean()),
            "surface_favorable_ville_sur_detail": float(m["fav_px"].sum() / max(p["f"].sum(), 1)), "production_ville_sur_detail": float(prod.sum() / max(p["p"].sum(), 1e-9)),
            "correlation_hauteur": float(np.corrcoef(p["h"], m["h_lidar"].fillna(0))[0, 1])}


def quantile_pondere(v: np.ndarray, w: np.ndarray, q) -> np.ndarray:
    ok = np.isfinite(v) & (w > 0)
    v, w = np.asarray(v)[ok], np.asarray(w)[ok]
    if len(v) == 0:
        return np.full(np.shape(q), np.nan)
    o = np.argsort(v)
    cw = np.cumsum(w[o]) / w.sum()
    return v[o][np.minimum(np.searchsorted(cw, q, side="left"), len(v) - 1)]        # plus petite valeur atteinte par la part q du poids


def moyenne(v, w) -> float:
    ok = np.isfinite(v) & np.isfinite(w) & (w > 0)
    return float(np.average(np.asarray(v)[ok], weights=np.asarray(w)[ok])) if ok.any() else float("nan")


# ---------- Indicateurs efficients ----------
def kpi_efficients(t: pd.DataFrame, colonnes: list[str], k_max: int = 10) -> dict:
    """Quel est le plus petit jeu d'indicateurs qui résume tous les autres ? Sélection gloutonne : à chaque étape, on ajoute
    l'indicateur qui fait le plus monter la part de variance de l'ensemble du tableau reconstruite par régression sur les
    indicateurs déjà choisis. Les indicateurs sont d'abord mis en rangs puis en scores normaux, pour que ni les unités ni
    les valeurs extrêmes ne pèsent."""
    from scipy.stats import norm, rankdata
    X = t[colonnes].apply(lambda s: s.fillna(s.median()))
    Z = np.column_stack([norm.ppf((rankdata(X[c]) - 0.5) / len(X)) for c in colonnes])
    Z = (Z - Z.mean(0)) / Z.std(0)

    def r2(sel):
        A = Z[:, sel]
        coef, *_ = np.linalg.lstsq(A, Z, rcond=None)
        return 1 - ((Z - A @ coef) ** 2).sum(0) / (Z ** 2).sum(0)

    choisis, courbe = [], []
    for _ in range(min(k_max, len(colonnes))):
        essais = {j: float(r2(choisis + [j]).mean()) for j in range(len(colonnes)) if j not in choisis}
        j = max(essais, key=essais.get)
        choisis.append(j)
        courbe.append({"k": len(choisis), "indicateur": colonnes[j], "variance_reconstruite": essais[j]})
    corr = np.corrcoef(Z.T)
    paires = sorted(({"a": colonnes[i], "b": colonnes[j], "r": float(corr[i, j])} for i in range(len(colonnes)) for j in range(i) if abs(corr[i, j]) >= 0.7),
                    key=lambda p: -abs(p["r"]))
    k80 = next((p["k"] for p in courbe if p["variance_reconstruite"] >= 0.8), len(courbe))
    detail = r2(choisis[:k80])
    return {"indicateurs": len(colonnes), "courbe": courbe, "k_80": k80, "retenus": [colonnes[j] for j in choisis[:k80]],
            "reconstruction": {colonnes[j]: float(detail[j]) for j in range(len(colonnes))}, "redondances": paires[:12],
            "correlations": {"noms": colonnes, "matrice": np.round(corr, 2).tolist()}}


# ---------- Tuiles vectorielles ----------
# ---------------------------------------------------------------------------------------------------------------------
# Modèle autologistique (Ising avec variables explicatives) : les carreaux les plus chauds
# ---------------------------------------------------------------------------------------------------------------------
# Les parts de surface du carreau somment à un : le sol minéral sert de référence et n'entre pas dans le modèle (sinon les
# coefficients ne sont pas identifiables). Chaque effet se lit « à la place de la même surface de sol minéral ».
VARIABLES_CHALEUR = {"canopee": "Canopée", "vegetation_basse": "Herbe et végétation basse", "emprise": "Emprise bâtie",
                     "hauteur_bati": "Hauteur du bâti", "altitude": "Altitude"}


def logit_irls(X: np.ndarray, y: np.ndarray, iterations: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """Régression logistique par moindres carrés repondérés ; renvoie les coefficients et l'inverse de l'information de
    Fisher (variances d'école, valables seulement si les observations sont indépendantes)."""
    beta = np.zeros(X.shape[1])
    for _ in range(iterations):
        p = 1 / (1 + np.exp(-np.clip(X @ beta, -30, 30)))
        w = np.maximum(p * (1 - p), 1e-9)
        info = X.T @ (X * w[:, None]) + 1e-8 * np.eye(X.shape[1])
        pas = np.linalg.solve(info, X.T @ (y - p))
        beta += pas
        if np.abs(pas).max() < 1e-8:
            break
    return beta, np.linalg.inv(info)


def voisinage_reine(ix: np.ndarray, iy: np.ndarray):
    """Matrice creuse des 8 voisins (reine) entre carreaux présents d'une grille régulière."""
    from scipy import sparse
    pos = {(a, b): k for k, (a, b) in enumerate(zip(ix.tolist(), iy.tolist()))}
    lignes, cols = [], []
    for k, (a, b) in enumerate(zip(ix.tolist(), iy.tolist())):
        for da in (-1, 0, 1):
            for db in (-1, 0, 1):
                j = pos.get((a + da, b + db))
                if (da or db) and j is not None:
                    lignes.append(k)
                    cols.append(j)
    return sparse.csr_matrix((np.ones(len(lignes)), (lignes, cols)), shape=(len(ix), len(ix)))


def ajuster_autologistique(X: np.ndarray, y: np.ndarray, W) -> tuple[np.ndarray, float]:
    """Modèle autologistique centré (Caragea et Kaiser, 2009) : P(yᵢ = 1 | voisins) = logistique(Xᵢβ + η Σⱼ (yⱼ − μⱼ)),
    μⱼ = logistique(Xⱼβ). Centré, β garde le sens d'un effet à grande échelle et η mesure seulement le regroupement que les
    variables n'expliquent pas. Estimé par pseudo-vraisemblance (Besag, 1975), en point fixe."""
    beta, _ = logit_irls(X, y)
    eta = 0.0
    for _ in range(100):
        mu = 1 / (1 + np.exp(-(X @ beta)))
        theta, _ = logit_irls(np.column_stack([X, W @ (y - mu)]), y)
        fini = np.abs(theta[:-1] - beta).max() < 1e-7 and abs(theta[-1] - eta) < 1e-7
        beta, eta = theta[:-1], float(theta[-1])
        if fini:
            break
    return beta, eta


def simuler_autologistique(X, beta, eta, W, couleurs, rng, balayages: int = 150) -> np.ndarray:
    """Tirage de Gibbs par couleurs : deux carreaux de même parité en x et en y ne sont jamais voisins (reine), on les met à
    jour ensemble."""
    mu = 1 / (1 + np.exp(-(X @ beta)))
    y = (rng.random(len(mu)) < mu).astype(float)
    for _ in range(balayages):
        for idx in couleurs:
            lin = X[idx] @ beta + eta * (W[idx] @ (y - mu))
            y[idx] = rng.random(len(idx)) < 1 / (1 + np.exp(-lin))
    return y


def moran(r: np.ndarray, W, rng, permutations: int = 999) -> tuple[float, float]:
    z = r - r.mean()
    s0 = W.sum()
    i_obs = len(z) / s0 * (z @ (W @ z)) / (z @ z)
    perm = np.array([len(z) / s0 * (zz @ (W @ zz)) / (zz @ zz) for zz in (rng.permutation(z) for _ in range(permutations))])
    return float(i_obs), float((1 + (perm >= i_obs).sum()) / (permutations + 1))


def chaleur_autologistique(c: pd.DataFrame, part_chaude: float = 0.2, tirages: int = 200, graine: int = 1) -> dict:
    """Les 20 % de carreaux habités les plus chauds (température de surface d'été) : modèle logistique ordinaire contre
    modèle autologistique. Intervalles à 95 % : d'école pour le premier, bootstrap paramétrique (tirages de Gibbs du
    modèle ajusté, réestimés) pour le second."""
    d = c.dropna(subset=["temperature"] + list(VARIABLES_CHALEUR)).reset_index(drop=True)
    if len(d) < 200:
        return {"disponible": False}
    rng = np.random.default_rng(graine)
    seuil = float(d["temperature"].quantile(1 - part_chaude))
    y = (d["temperature"] >= seuil).to_numpy(float)
    brut = d[list(VARIABLES_CHALEUR)].to_numpy(float)
    moy, et = brut.mean(0), brut.std(0)
    X = np.column_stack([np.ones(len(d)), (brut - moy) / et])                  # effets pour un écart-type de chaque variable
    ix, iy = (d["x3035"] // 200).astype(int).to_numpy(), (d["y3035"] // 200).astype(int).to_numpy()
    W = voisinage_reine(ix, iy)
    couleurs = [np.flatnonzero(((ix % 2) == a) & ((iy % 2) == b)) for a in (0, 1) for b in (0, 1)]
    b_ind, cov = logit_irls(X, y)
    p_ind = 1 / (1 + np.exp(-(X @ b_ind)))
    i_res, p_res = moran((y - p_ind) / np.sqrt(p_ind * (1 - p_ind)), W, rng)
    b_auto, eta = ajuster_autologistique(X, y, W)
    t0 = time.time()
    boot = []
    for _ in range(tirages):
        ys = simuler_autologistique(X, b_auto, eta, W, couleurs, rng)
        if 0 < ys.mean() < 1:
            bb, ee = ajuster_autologistique(X, ys, W)
            boot.append(np.r_[bb, ee])
    boot = np.array(boot)
    lo, hi = np.percentile(boot, [2.5, 97.5], axis=0)
    se = np.sqrt(np.diag(cov))
    coefs = [{"variable": nom, "moyenne": float(moy[k]), "ecart_type": float(et[k]),
              "independant": [float(b_ind[k + 1]), float(b_ind[k + 1] - 1.96 * se[k + 1]), float(b_ind[k + 1] + 1.96 * se[k + 1])],
              "autologistique": [float(b_auto[k + 1]), float(lo[k + 1]), float(hi[k + 1])]} for k, nom in enumerate(VARIABLES_CHALEUR.values())]
    # pseudo-vraisemblance des deux modèles, par carreau : ce que le voisinage ajoute à la prévision de chaque carreau
    mu = 1 / (1 + np.exp(-(X @ b_auto)))
    p_auto = 1 / (1 + np.exp(-(X @ b_auto + eta * (W @ (y - mu)))))
    ll = lambda p: float(np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
    out = {"disponible": True, "carreaux": int(len(d)), "part_chaude": part_chaude, "seuil_ecart_c": seuil, "voisins_moyens": float(W.sum() / len(d)),
           "moran_residus": i_res, "moran_p": p_res, "eta": [eta, float(lo[-1]), float(hi[-1])], "coefficients": coefs,
           "log_vraisemblance_par_carreau": {"independant": ll(p_ind), "autologistique_conditionnelle": ll(p_auto)},
           "tirages": int(len(boot)), "duree_s": round(time.time() - t0, 1)}
    print("modèle autologistique :", json.dumps(propre(out), ensure_ascii=False), flush=True)
    return out


def exporter_tuiles(b: pd.DataFrame) -> dict:
    """Tous les bâtiments, avec ce que la superposition leur a apporté, en tuiles vectorielles PMTiles (tippecanoe)."""
    rang = {(t, r): k for k, (t, r) in enumerate(zip(b["tuile"], b["rang"]))}
    cols = {"h": b["h"].fillna(3).round(1), "u": b["usage"], "s": b["irr"].round(0), "f": b["fav_px"].round(0), "p": b["mwh"].round(1),
            "r": b["habitants"].round(1), "l": b["logements"].fillna(0).round(0), "a": b["arbres25"], "g": b["dist_ev"].round(0),
            "t": b["lst"].round(1), "c": b["crue"].astype(int), "z": b["arr"], "y": b["annee"].round(0)}
    entiers = {"u", "f", "l", "a", "c", "z", "y", "s", "g"}
    valeurs = {k: v.to_numpy() for k, v in cols.items()}
    chemin = DATA / "batiments.geojsonl"
    sha = hashlib.sha256()
    n = 0
    with open(chemin, "w") as f:
        for tuile in sorted(b["tuile"].unique()):
            i, j = tuile.split("_")
            with gzip.open(BATI / f"{i}_{j}.json.gz", "rt") as g:
                feats = json.load(g)
            for r, ft in enumerate(feats):
                k = rang.get((tuile, r))
                if k is None:
                    continue
                polys = []
                for poly in ft["g"]:
                    anneaux = []
                    for a in poly:
                        xy = np.asarray(a, float)
                        lo, la = VERS_WGS.transform(xy[:, 0], xy[:, 1])
                        anneaux.append([[round(float(u), 6), round(float(v), 6)] for u, v in zip(lo, la)])
                    polys.append(anneaux)
                props = {}
                for nom, v in valeurs.items():
                    x = v[k]
                    if x is None or (isinstance(x, float) and not np.isfinite(x)):
                        continue
                    props[nom] = int(x) if nom in entiers else float(x)
                ligne = json.dumps({"type": "Feature", "properties": props, "geometry": {"type": "MultiPolygon", "coordinates": polys}}, separators=(",", ":"))
                f.write(ligne + "\n")
                sha.update(ligne.encode())
                n += 1
    DOCS.mkdir(exist_ok=True)
    cible, meta = DOCS / "batiments.pmtiles", DOCS / "batiments.json"
    empreinte = sha.hexdigest() + "-Z10-z15"           # les options de tippecanoe font partie de l'empreinte
    if cible.exists() and meta.exists() and json.loads(meta.read_text()).get("sha256") == empreinte:
        print("tuiles vectorielles inchangées")
        return json.loads(meta.read_text())
    subprocess.run(["tippecanoe", "-o", str(cible), "-l", "batiments", "-Z10", "-z15", "--drop-smallest-as-needed", "--simplify-only-low-zooms",
                    "--no-tiny-polygon-reduction", "-f", "-P", "--no-progress-indicator", "-n", "Bâtiments de Marseille",
                    "-A", "IGN BD TOPO et LiDAR HD, Insee, Landsat", str(chemin)], check=True)
    info = {"sha256": empreinte, "batiments": n, "octets": cible.stat().st_size, "zoom_min": 11, "zoom_max": 15, "couche": "batiments"}
    try:
        from pmtiles.reader import MmapSource, Reader
        with open(cible, "rb") as fh:
            h = Reader(MmapSource(fh)).header()
            info.update({"tuiles": int(h["addressed_tiles_count"]), "zoom_min": int(h["min_zoom"]), "zoom_max": int(h["max_zoom"])})
    except Exception as e:
        print("lecture de l'en-tête PMTiles impossible :", type(e).__name__)
    meta.write_text(json.dumps(info, indent=1))
    print(f"tuiles vectorielles : {n:,} bâtiments, {info['octets'] / 1e6:.1f} Mo")
    return info


def propre(x):
    if isinstance(x, dict):
        return {str(k): propre(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [propre(v) for v in x]
    if isinstance(x, (float, np.floating)):
        return None if not np.isfinite(x) else float(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


# ---------- Programme ----------
def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    etat = json.loads((SOURCES / "etat.json").read_text()) if (SOURCES / "etat.json").exists() else {}
    b, c, px = charger_batiments(), charger_carreaux(), pixels_par_carreau()
    ref = json.loads((SOURCES / "pvgis_reference.json").read_text())["horizontal"]
    rendement = ref["E_y"] / ref["H(i)_y"]

    # arrondissement de chaque bâtiment
    b["arr"] = 0
    fa = SOURCES / "arrondissements.geojson"
    contours = []
    if fa.exists():
        for ft in json.loads(fa.read_text())["features"]:
            g = vers_l93(shape(ft["geometry"]))
            b.loc[shapely.contains_xy(g, b["x"].to_numpy(), b["y"].to_numpy()), "arr"] = int(ft["properties"]["code"][-2:])
            gs = shapely.simplify(shapely.transform(g, lambda xy: np.c_[VERS_WGS.transform(xy[:, 0], xy[:, 1])]), 0.0001)
            contours.append({"type": "Feature", "properties": {"n": int(ft["properties"]["code"][-2:])}, "geometry": json.loads(shapely.to_geojson(gs))})
    sans = b["arr"] == 0
    if sans.any():
        code_c = c.set_index("cle")["arrondissement"].str[-2:].astype(int)
        b.loc[sans, "arr"] = b.loc[sans, "cle"].map(code_c).fillna(0).astype(int)
        reste = b["arr"] == 0
        if reste.any() and (~reste).any():
            _, k = cKDTree(b.loc[~reste, ["x", "y"]].to_numpy()).query(b.loc[reste, ["x", "y"]].to_numpy())
            b.loc[reste, "arr"] = b.loc[~reste, "arr"].to_numpy()[k]

    # 1. habitants
    b["habitants"], bilan_hab = repartir_habitants(b, c)
    # 2. soleil
    b["kwc"] = OCCUPATION * PUISSANCE_M2 * (b["fav_m2"] if "fav_m2" in b else b["fav_px"])     # surface de pan, pas d'emprise au sol
    b["mwh"] = OCCUPATION * PUISSANCE_M2 * b["e_fav"] * rendement / 1000
    b["retenu"] = ~b["leger"] & (b["fav_px"] >= TOIT_MIN_M2) & (b["toit_px"] > 0)
    # 3. arbres et espaces verts
    b["dist_ev"], info_ev = distance_espaces_verts(b)
    c["canopee_voisinage"] = canopee_voisinage(px, c["cle"].to_numpy())
    b["canopee_voisinage"] = b["cle"].map(c.set_index("cle")["canopee_voisinage"])
    manque = b["canopee_voisinage"].isna()
    if manque.any():
        b.loc[manque, "canopee_voisinage"] = canopee_voisinage(px, b.loc[manque, "cle"].to_numpy())
    b["ok3"], b["ok30"], b["ok300"] = b["arbres25"] >= ARBRES_MIN, b["canopee_voisinage"] >= CANOPEE_MIN, b["dist_ev"] <= DISTANCE_MAX
    # 4. température
    lst = lire_lst()
    if lst is not None:
        b["lst"] = echantillonner(lst, b["x"].to_numpy(), b["y"].to_numpy())
        c["temperature"] = temperature_carreaux(lst, c)
        ref_t = float(np.nanmedian(c["temperature"]))
        b["lst"], c["temperature"] = b["lst"] - ref_t, c["temperature"] - ref_t
        info_lst = {"source": "Landsat 8 et 9, étés 2022 à 2025", "scenes": lst["scenes"], "reference": "médiane des carreaux habités"}
    else:
        f = RACINE / "ilots-de-chaleur-marseille" / "outputs" / "carreaux.csv.gz"
        if f.exists():
            h = pd.read_csv(f)
            h["cle"] = (h["x"] - 100).astype(np.int64) * 10_000_000 + (h["y"] - 100).astype(np.int64)
            c["temperature"] = c["cle"].map(h.set_index("cle")["ecart_temperature"])
            c["temperature"] -= c["temperature"].median()
            b["lst"] = b["cle"].map(c.set_index("cle")["temperature"])
            info_lst = {"source": "projet îlots de chaleur (valeur du carreau)", "scenes": None, "reference": "médiane des carreaux habités"}
        else:
            c["temperature"], b["lst"], info_lst = np.nan, np.nan, {"source": None}
    # 5. transports et emplois
    emp, info_emp = emplois_par_carreau()
    try:
        acces, info_tc = transports(c, emp)
    except Exception as e:
        print("transports :", type(e).__name__, str(e)[:200])
        acces, info_tc = pd.DataFrame({"cle": c["cle"]}), {"disponible": False, "erreur": f"{type(e).__name__}: {str(e)[:150]}"}
    c = c.merge(acces, on="cle", how="left")
    # 6. crue
    b["q_crue"], info_crue = crue_huveaune(b)
    q_ref = info_crue.get("debits", {}).get("moyen", np.nan)
    b["crue"] = b["q_crue"] <= q_ref

    # ----- indicateurs par carreau -----
    c = c.merge(px, on="cle", how="left")
    v = c["valides"].where(c["valides"] > 0)
    c["canopee"], c["emprise"], c["mineral"] = c["arbre"] / v, c["bati"] / v, c["mineral"] / v
    c["vegetation"] = (c["arbre"] + c["bas"] + c["herbe"]) / v
    c["vegetation_basse"] = (c["bas"] + c["herbe"]) / v
    if (SOURCES / "relief.npz").exists():                       # altitude du centre du carreau, sur le relief à 50 m
        from batiments import charger_relief
        rel = charger_relief()
        lig = ((rel["y1"] - c["y"].to_numpy()) / rel["res"]).astype(int).clip(0, rel["z"].shape[0] - 1)
        col = ((c["x"].to_numpy() - rel["x0"]) / rel["res"]).astype(int).clip(0, rel["z"].shape[1] - 1)
        c["altitude"] = rel["z"][lig, col]
    c["hauteur_bati"] = (c["h_bati"] / c["bati_haut"].where(c["bati_haut"] > 0)).fillna(0)
    c["arbres_m2_hab"] = c["arbre"] / c["ind"].where(c["ind"] > 0)
    c["densite"] = c["ind"] / (v / 10_000)
    c["niveau_vie"], c["pauvrete"] = c["ind_snv"] / c["ind"], (c["men_pauv"] / c["men"]).clip(0, 1)
    c["part_65p"], c["part_enfants"] = (c["ind_65_79"] + c["ind_80p"]) / c["ind"], (c["ind_0_3"] + c["ind_4_5"] + c["ind_6_10"]) / c["ind"]
    c["fragiles"] = c[["ind_0_3", "ind_4_5", "ind_65_79", "ind_80p"]].sum(axis=1)
    c["part_seuls"], c["part_proprietaires"], c["part_collectif"] = (c["men_1ind"] / c["men"]).clip(0, 1), (c["men_prop"] / c["men"]).clip(0, 1), (c["men_coll"] / c["men"]).clip(0, 1)
    logements = c[["log_av45", "log_45_70", "log_70_90", "log_ap90"]].sum(axis=1).where(lambda s: s > 0)
    c["part_avant_1945"] = c["log_av45"] / logements
    hab = b["habitants"].to_numpy()
    g = b.assign(w3=hab * b["ok3"], w30=hab * b["ok30"], w300=hab * b["ok300"], wtout=hab * (b["ok3"] & b["ok30"] & b["ok300"]),
                 wd=hab * b["dist_ev"].fillna(0), wcrue=hab * b["crue"], irr_px=b["irr"].fillna(0) * b["toit_px"],
                 mwh_r=b["mwh"] * b["retenu"], kwc_r=b["kwc"] * b["retenu"]).groupby("cle").agg(
        hab_bat=("habitants", "sum"), w3=("w3", "sum"), w30=("w30", "sum"), w300=("w300", "sum"), wtout=("wtout", "sum"), wd=("wd", "sum"),
        wcrue=("wcrue", "sum"), irr_px=("irr_px", "sum"), toit_px=("toit_px", "sum"), pv_mwh=("mwh_r", "sum"), pv_kwc=("kwc_r", "sum"),
        batiments=("cleabs", "count")).reset_index()
    c = c.merge(g, on="cle", how="left")
    hb = c["hab_bat"].where(c["hab_bat"] > 0)
    c["part_3_arbres"], c["part_30"], c["part_300m"], c["part_3_30_300"] = c["w3"] / hb, c["w30"] / hb, c["w300"] / hb, c["wtout"] / hb
    c["distance_espace_vert"], c["part_crue"] = c["wd"] / hb, c["wcrue"] / hb
    c["irradiation"] = c["irr_px"] / c["toit_px"].where(c["toit_px"] > 0)
    c["pv_kwh_hab"] = 1000 * c["pv_mwh"] / c["ind"].where(c["ind"] > 0)
    lon, lat = DE_3035_WGS.transform(c["x3035"].to_numpy() + 100, c["y3035"].to_numpy() + 100)
    c["lon"], c["lat"] = lon, lat

    # ----- contrôles -----
    cmp = b.dropna(subset=["h_lidar", "hauteur_bdtopo"])
    cmp = cmp[(cmp["hauteur_bdtopo"] > 0) & (cmp["toit_px"] >= 20)]
    ecart = (cmp["h_lidar"] - cmp["hauteur_bdtopo"]).abs()
    log_c = b[b["residentiel"]].groupby("cle")["logements"].sum()
    cc = c.assign(log_bdtopo=c["cle"].map(log_c)).dropna(subset=["log_bdtopo", "men"])
    cc = cc[(cc["log_bdtopo"] > 0) & (cc["i_est_200"] == 0)]
    degage = b[(b["ciel"] >= 0.97) & (b["toit_px"] >= 50)]
    tuiles = json.loads((RASTERS / "tuiles.json").read_text()) if (RASTERS / "tuiles.json").exists() else {}
    soleil_tmy = pd.read_csv(SOURCES / "tmy.csv")["G(h)"].sum() / 1000
    controles = {
        "tuiles": tuiles.get("tuiles"), "tuiles_en_echec": len(tuiles.get("echecs", [])), "pixels_km2": float(px["px"].sum() / 1e6),
        "part_pixels_valides": float(px["valides"].sum() / px["px"].sum()), "batiments": int(len(b)),
        "batiments_sans_toit_lidar": int((b["toit_px"] == 0).sum()), "carreaux_habites": int(len(c)),
        "hauteur": {"batiments": int(len(cmp)), "correlation": float(np.corrcoef(cmp["h_lidar"], cmp["hauteur_bdtopo"])[0, 1]) if len(cmp) > 2 else None,
                    "ecart_median_m": float(ecart.median()) if len(cmp) else None, "part_moins_3m": float((ecart < 3).mean()) if len(cmp) else None},
        "habitants": bilan_hab,
        "logements_contre_menages": {"carreaux": int(len(cc)), "correlation": float(np.corrcoef(cc["log_bdtopo"], cc["men"])[0, 1]) if len(cc) > 2 else None,
                                     "logements_bdtopo": float(cc["log_bdtopo"].sum()), "menages_insee": float(cc["men"].sum())},
        "soleil_pvgis": {"toits_degages": int(len(degage)), "rayonnement_toits_degages": float(np.average(degage["irr"], weights=degage["toit_px"])) if len(degage) else None,
                         "pvgis_horizontal": ref["H(i)_y"], "annee_type": float(soleil_tmy)},
        "soleil_jumeau_detaille": controle_jumeau_detaille(b, rendement), "sources": etat,
        "vegetation": json.loads((PRODUITS / "produits.json").read_text()).get("vegetation", {}) if (PRODUITS / "produits.json").exists() else {},
        "hauts_non_vegetaux": float(px["objets"].sum() / max((px["objets"] + px["arbre"] + px["bas"]).sum(), 1))}
    print(json.dumps(propre(controles), ensure_ascii=False, indent=1))

    # ----- indicateurs de la ville -----
    w = b["habitants"].to_numpy()
    r = b[b["retenu"]]
    tri = np.sort(r["mwh"].to_numpy())[::-1]
    cumul = np.cumsum(tri) / max(tri.sum(), 1e-9)
    pareto = [{"part_toits": float(q), "part_production": float(cumul[max(int(q * len(tri)) - 1, 0)])} for q in (0.001, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0)] if len(tri) else []
    q_t = quantile_pondere(b["lst"].to_numpy(), w, [0.1, 0.5, 0.9])
    fr = c["fragiles"].to_numpy()
    q_e = quantile_pondere(c["emplois_45"].to_numpy(), c["ind"].to_numpy(), [0.1, 0.5, 0.9]) if "emplois_45" in c else np.full(3, np.nan)
    q_h = quantile_pondere(c["habitants_45"].to_numpy(), c["ind"].to_numpy(), [0.1, 0.5, 0.9]) if "habitants_45" in c else np.full(3, np.nan)
    emplois_total = info_emp.get("emplois_milieu", np.nan)
    ville = {
        "habitants": float(c["ind"].sum()), "batiments": int(len(b)), "batiments_habites": int((w > 0).sum()), "surface_batie_km2": float(b["aire"].sum() / 1e6),
        "surface_toits_km2": float(b["toit_px"].sum() / 1e6), "hauteur_mediane_m": float(b["h_lidar"].median()), "hauteur_max_m": float(b["h_lidar"].max()),
        "volume_bati_mm3": float((b["aire"] * b["h"].fillna(0)).sum() / 1e6),
        "canopee_commune": float(px["arbre"].sum() / px["valides"].sum()), "canopee_carreaux_habites": float(c["arbre"].sum() / c["valides"].sum()),
        "occupation_du_sol": {k: float(px[k].sum() / px["valides"].sum()) for k in ("bati", "arbre", "bas", "herbe", "mineral", "objets")},
        "occupation_du_sol_habite": {k: float(c[k].sum() / c["valides"].sum()) for k in ("bati", "arbre", "bas", "herbe", "objets")} | {"mineral": float((c["mineral"] * c["valides"]).sum() / c["valides"].sum())},
        "canopee_sans_infrarouge": float(c["arbre_brut"].sum() / c["valides"].sum()), "part_infrarouge": float(px["infrarouge"].sum() / px["valides"].sum()),
        "arbres_detectes": float(px["arbres"].sum()), "arbres_etablis": float(px["arbres_etablis"].sum()),
        "m2_canopee_par_arbre": float(px["arbre"].sum() / max(px["arbres"].sum(), 1)),
        "regle_3": float((w * b["ok3"]).sum() / w.sum()), "regle_30": float((w * b["ok30"]).sum() / w.sum()),
        "regle_300": float((w * b["ok300"]).sum() / w.sum()) if b["dist_ev"].notna().any() else None,
        "regle_3_30_300": float((w * (b["ok3"] & b["ok30"] & b["ok300"])).sum() / w.sum()) if b["dist_ev"].notna().any() else None,
        "regle_aucune": float((w * (~b["ok3"] & ~b["ok30"] & ~b["ok300"])).sum() / w.sum()) if b["dist_ev"].notna().any() else None,
        "distance_espace_vert_mediane_m": float(quantile_pondere(b["dist_ev"].to_numpy(), w, 0.5)),
        "temperature_p10": float(q_t[0]), "temperature_mediane": float(q_t[1]), "temperature_p90": float(q_t[2]),
        "fragiles": float(fr.sum()), "fragiles_carreaux_chauds": float(fr[(c["temperature"] >= np.nanquantile(c["temperature"], 0.8)).to_numpy()].sum()) if c["temperature"].notna().any() else None,
        "pv_toits_retenus": int(len(r)), "pv_surface_favorable_km2": float(r["fav_px"].sum() / 1e6), "pv_part_toits_favorable": float(b["fav_px"].sum() / max(b["toit_px"].sum(), 1)),
        "pv_mwc": float(r["kwc"].sum() / 1000), "pv_gwh": float(r["mwh"].sum() / 1000), "pv_kwh_par_habitant": float(1000 * r["mwh"].sum() / c["ind"].sum()),
        "pv_rendement_kwh_par_kwc": float(1000 * r["mwh"].sum() / max(r["kwc"].sum(), 1e-9)), "pv_irradiation_moyenne": float(np.average(r["irr"], weights=r["toit_px"])) if len(r) else None,
        "pv_part_des_1pct_plus_grands": float(cumul[max(int(0.01 * len(tri)) - 1, 0)]) if len(tri) else None,
        "pv_toits_pour_la_moitie": int(np.searchsorted(cumul, 0.5) + 1) if len(tri) else None,
        "emplois": emplois_total, "emplois_45_p10": float(q_e[0]), "emplois_45_mediane": float(q_e[1]), "emplois_45_p90": float(q_e[2]),
        "habitants_45_p10": float(q_h[0]), "habitants_45_mediane": float(q_h[1]), "habitants_45_p90": float(q_h[2]),
        "crue_batiments": int(b["crue"].sum()), "crue_habitants": float((w * b["crue"]).sum()), "crue_debit_reference": None if not np.isfinite(q_ref) else float(q_ref)}
    par_usage = [{"usage": NOMS_USAGES[u], "toits": int(len(x)), "mwc": float(x["kwc"].sum() / 1000), "gwh": float(x["mwh"].sum() / 1000),
                  "surface_favorable_ha": float(x["fav_px"].sum() / 1e4)} for u, x in r.groupby("usage")]
    classes = [(20, 100), (100, 250), (250, 500), (500, 1000), (1000, 2500), (2500, 1e9)]
    par_taille = [{"de": a, "a": None if z > 1e8 else z, "toits": int(m.sum()), "gwh": float(r.loc[m, "mwh"].sum() / 1000), "mwc": float(r.loc[m, "kwc"].sum() / 1000)}
                  for a, z in classes for m in [(r["fav_px"] >= a) & (r["fav_px"] < z)]]
    # tableau pour le simulateur : production par usage, classe de taille et arrondissement
    r2 = r.assign(classe=np.searchsorted([100, 250, 500, 1000, 2500], r["fav_px"].to_numpy(), side="right"))
    simulateur = [[int(u), int(k), int(a), int(len(x)), round(float(x["mwh"].sum()), 1), round(float(x["kwc"].sum()), 1)]
                  for (u, k, a), x in r2.groupby(["usage", "classe", "arr"])]

    # ----- arrondissements -----
    arrs = []
    for a, x in b.groupby("arr"):
        if a == 0:
            continue
        ca = c[c["arrondissement"].str[-2:].astype(int) == a]
        wx, rx = x["habitants"].to_numpy(), x[x["retenu"]]
        arrs.append({"n": int(a), "nom": f"{a}e" if a > 1 else "1er", "habitants": float(ca["ind"].sum()), "batiments": int(len(x)),
                     "canopee": float(ca["arbre"].sum() / max(ca["valides"].sum(), 1)), "arbres_m2_hab": float(ca["arbre"].sum() / max(ca["ind"].sum(), 1)),
                     "regle_3": float((wx * x["ok3"]).sum() / max(wx.sum(), 1e-9)), "regle_30": float((wx * x["ok30"]).sum() / max(wx.sum(), 1e-9)),
                     "regle_300": float((wx * x["ok300"]).sum() / max(wx.sum(), 1e-9)), "regle_3_30_300": float((wx * (x["ok3"] & x["ok30"] & x["ok300"])).sum() / max(wx.sum(), 1e-9)),
                     "temperature": moyenne(x["lst"].to_numpy(), wx), "pv_gwh": float(rx["mwh"].sum() / 1000),
                     "pv_kwh_hab": float(1000 * rx["mwh"].sum() / max(ca["ind"].sum(), 1)),
                     "emplois_45": float(quantile_pondere(ca["emplois_45"].to_numpy(), ca["ind"].to_numpy(), 0.5)) if "emplois_45" in ca else None,
                     "habitants_45": float(quantile_pondere(ca["habitants_45"].to_numpy(), ca["ind"].to_numpy(), 0.5)) if "habitants_45" in ca else None,
                     "crue_habitants": float((wx * x["crue"]).sum()), "hauteur": float(np.average(x["h"].fillna(0), weights=x["aire"]))})

    # ----- indicateurs efficients -----
    cols = [k for k in INDICATEURS if k in c and c[k].notna().mean() > 0.8 and c[k].nunique() > 5]
    table = c[cols].copy()
    for k in LOGS & set(cols):
        table[k] = np.log1p(table[k].clip(lower=0))
    efficients = kpi_efficients(table, cols)
    print(json.dumps({"k_80": efficients["k_80"], "retenus": efficients["retenus"], "courbe": [(p["indicateur"], round(p["variance_reconstruite"], 3)) for p in efficients["courbe"]]}, ensure_ascii=False))

    # ----- déciles de niveau de vie : ressources du cadre de vie -----
    m = c.dropna(subset=["niveau_vie"]).sort_values("niveau_vie")
    m = m.assign(decile=np.minimum(np.ceil(10 * m["ind"].cumsum() / m["ind"].sum()).astype(int), 10))
    deciles = [{"decile": int(k), "niveau_vie": moyenne(x["niveau_vie"], x["ind"]), "arbres_m2_hab": float(x["arbre"].sum() / x["ind"].sum()),
                "canopee_voisinage": moyenne(x["canopee_voisinage"], x["ind"]), "part_3_arbres": moyenne(x["part_3_arbres"], x["hab_bat"]),
                "part_300m": moyenne(x["part_300m"], x["hab_bat"]), "temperature": moyenne(x["temperature"], x["ind"]),
                "pv_kwh_hab": float(1000 * x["pv_mwh"].sum() / x["ind"].sum()),
                "emplois_45": moyenne(x["emplois_45"], x["ind"]) if "emplois_45" in x else None,
                "habitants_45": moyenne(x["habitants_45"], x["ind"]) if "habitants_45" in x else None} for k, x in m.groupby("decile")]

    tuiles_info = exporter_tuiles(b)
    # table des bâtiments pour le volet « territoires » (reste dans data/, n'est pas publiée)
    b[[k for k in ("cleabs", "tuile", "x", "y", "cle", "arr", "habitants", "usage", "aire", "h", "lst", "irr", "irr_h", "e_fav", "e_fav_h",
                   "fav_px", "fav_px_h", "fav_m2", "pente", "part_incline", "part_sud", "kwc", "mwh", "retenu", "leger", "residentiel") if k in b]
      ].to_parquet(DATA / "batiments_jumeau.parquet", index=False)
    ising_chaleur = chaleur_autologistique(c)

    superposition = [
        {"donnee": "Occupation du sol au mètre, en six classes", "sources": "LiDAR (hauteur) × BD TOPO (emprises) × orthophoto infrarouge (végétation)", "objets": int(px["valides"].sum()), "unite": "m² classés"},
        {"donnee": "Habitants par bâtiment", "sources": "Insee (carreau de 200 m) × BD TOPO (logements) × LiDAR (volume)", "objets": int((w > 0).sum()), "unite": "bâtiments habités"},
        {"donnee": "Soleil reçu et production possible par toit", "sources": "LiDAR (surface à 1 m) × relief à 50 m × PVGIS (année type) × BD TOPO", "objets": int((b["toit_px"] > 0).sum()), "unite": "toits"},
        {"donnee": "Arbres à moins de 25 m des murs", "sources": "LiDAR (houppiers détectés) × BD TOPO", "objets": int(len(b)), "unite": "bâtiments"},
        {"donnee": "Canopée du voisinage et distance à un espace vert", "sources": "LiDAR × grille Insee × OpenStreetMap", "objets": int(b["dist_ev"].notna().sum()), "unite": "bâtiments"},
        {"donnee": "Température de surface au pied du bâtiment", "sources": "Landsat (30 m) × BD TOPO", "objets": int(b["lst"].notna().sum()), "unite": "bâtiments"},
        {"donnee": "Habitants et emplois accessibles en 30 et 45 min", "sources": "RTM (horaires) × Insee × Sirene", "objets": int(c["emplois_45"].notna().sum()) if "emplois_45" in c else 0, "unite": "carreaux"},
        {"donnee": "Exposition à la crue de référence de l'Huveaune", "sources": "jumeau des crues × BD TOPO × habitants estimés", "objets": int(b["q_crue"].notna().sum()), "unite": "bâtiments"}]
    resultats = {"ville": ville, "controles": controles, "regle": {"arbres": ARBRES_MIN, "rayon_m": 25, "canopee": CANOPEE_MIN, "distance_m": DISTANCE_MAX},
                 "espaces_verts": info_ev, "temperature": info_lst, "transports": info_tc, "emplois": info_emp, "crue": info_crue,
                 "solaire": {"seuil_kwh_m2": SEUIL_TOIT, "occupation": OCCUPATION, "kwc_par_m2": PUISSANCE_M2, "toit_min_m2": TOIT_MIN_M2, "rendement": rendement,
                             "par_usage": par_usage, "par_taille": par_taille, "pareto": pareto},
                 "arrondissements": arrs, "deciles": deciles, "efficients": efficients, "superposition": superposition, "tuiles": tuiles_info,
                 "ising_chaleur": ising_chaleur,
                 "libelles": INDICATEURS}
    (OUT / "resultats.json").write_text(json.dumps(propre(resultats), ensure_ascii=False, indent=1))
    garde = ["idcar_200m", "arrondissement", "lon", "lat", "ind", "fragiles", "niveau_vie", "pauvrete", "canopee", "canopee_voisinage", "arbres_m2_hab", "emprise",
             "hauteur_bati", "mineral", "vegetation", "densite", "temperature", "irradiation", "pv_mwh", "pv_kwh_hab", "part_3_arbres", "part_30", "part_300m",
             "part_3_30_300", "distance_espace_vert", "part_crue", "batiments"] + [k for k in ("habitants_30", "habitants_45", "emplois_30", "emplois_45", "arrets_800m") if k in c]
    c[garde].round(4).to_csv(OUT / "carreaux.csv.gz", index=False)
    pd.DataFrame(arrs).round(4).to_csv(OUT / "arrondissements.csv", index=False)

    xm, ym = float(c["x3035"].median()), float(c["y3035"].median())
    lo_c, la_c = DE_3035_WGS.transform(xm + 100, ym + 100)
    coins = [[round(float(u - lo_c), 6), round(float(v_ - la_c), 6)] for u, v_ in zip(*DE_3035_WGS.transform([xm, xm + 200, xm + 200, xm], [ym, ym, ym + 200, ym + 200]))]
    champs = {"ind": 0, "fragiles": 0, "niveau_vie": -2, "pauvrete": 3, "canopee": 3, "canopee_voisinage": 3, "arbres_m2_hab": 1, "emprise": 3, "hauteur_bati": 1,
              "mineral": 3, "vegetation": 3,
              "densite": 0, "temperature": 2, "irradiation": 0, "pv_kwh_hab": 0, "pv_mwh": 1, "part_3_arbres": 3, "part_300m": 3, "part_3_30_300": 3,
              "distance_espace_vert": 0, "part_crue": 3, "habitants_45": 0, "emplois_45": 0, "habitants_30": 0, "emplois_30": 0, "part_65p": 3}
    web = {**resultats, "coins": coins, "contours": {"type": "FeatureCollection", "features": contours}, "simulateur": simulateur,
           "carreaux": {"lon": c["lon"].round(5).tolist(), "lat": c["lat"].round(5).tolist(), "arr": c["arrondissement"].str[-2:].astype(int).tolist(),
                        **{k: c[k].round(d).tolist() for k, d in champs.items() if k in c}}}
    (DOCS / "donnees.json").write_text(json.dumps(propre(web), ensure_ascii=False, separators=(",", ":")))
    print(json.dumps(propre(ville), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
