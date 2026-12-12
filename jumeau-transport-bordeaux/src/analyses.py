"""Jumeau du réseau TBM : ce qui était prévu, ce qui s'est passé, ce qui se passerait si.

1. Passages observés : retards par ligne, par heure, le long des courses (propagation), régularité des trams.
2. Réseau prévu contre réseau réel : temps de trajet depuis six pôles vers les quartiers habités (Connection Scan
   Algorithm), avec les horaires théoriques puis avec les horaires réellement observés pendant la capture.
3. Scénario : coupure du tram A sur le pont de Pierre (Porte de Bourgogne - Stalingrad).
4. Rejeu : positions des véhicules pendant une heure de pointe, pour l'animation du tableau de bord.

Usage : python src/analyses.py
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from pyproj import Transformer

from reseau import DATA, PARIS, ROOT, Acces, Itineraires, Reseau, minuit, projeter, telecharger_gtfs

CAPTURES = DATA / "captures"
OUT, DOCS = ROOT / "outputs", ROOT / "docs"
AVANCE_MAX, RETARD_MAX = -60, 300          # à l'heure : au plus 1 min d'avance, au plus 5 min de retard
ZONE = (-0.80, 44.73, -0.45, 45.00)        # Bordeaux Métropole (lon, lat)
URL_CARREAUX = "https://www.insee.fr/fr/statistiques/fichier/8735162/Filosofi2021_carreaux_200m_csv.zip"
POLES = {"Gare Saint-Jean": (44.8256, -0.5562), "Hôtel de Ville": (44.8378, -0.5790), "Quinconces": (44.8447, -0.5745),
         "Mériadeck": (44.8380, -0.5880), "Stalingrad (Bastide)": (44.8410, -0.5600), "Campus (Peixotto)": (44.8075, -0.5915)}
COUPURE = ("A", "porte de bourgogne", "stalingrad")
FENETRE = (7 * 3600 + 30 * 60, 9 * 3600)   # départs étudiés par défaut, heure locale (recalée sur la dernière capture)
PAS_DEPART = 600
DUREE_MIN_CAPTURE = 1800   # une capture plus courte (essai, relance) n'entre pas dans les analyses


# ---------- Captures ----------
def captures() -> list[Path]:
    return sorted(p for p in CAPTURES.glob("*") if (p / "passages.parquet").exists() and (p / "meta.json").exists())


def passages_observes(dossier: Path) -> pd.DataFrame:
    """Passages réellement effectués. Le flux de TBM garde les arrêts déjà desservis de chaque course en cours,
    avec leur heure de passage : un arrêt dont l'heure annoncée était passée de plus de 30 s lors de sa dernière
    apparition dans le flux est considéré comme desservi à cette heure. Au départ d'une course, on prend l'heure de
    départ plutôt que l'heure d'arrivée."""
    meta = json.loads((dossier / "meta.json").read_text())
    debut = datetime.fromisoformat(meta.get("debut", meta["fin"])).timestamp()
    p = pd.read_parquet(dossier / "passages.parquet")
    if p.empty:
        return p
    premier = p["stop_sequence"] == p.groupby(["trip_id", "date"])["stop_sequence"].transform("min")
    arr = p["arr_heure"].where(~premier | p["dep_heure"].isna(), p["dep_heure"])
    p["t_obs"] = arr.where(arr.notna(), p["dep_heure"])
    rf = p["arr_retard"].where(~premier | p["dep_retard"].isna(), p["dep_retard"])
    p["retard_flux"] = rf.where(rf.notna(), p["dep_retard"])
    p = p[p["t_obs"].notna() & ~p["supprime_arret"].astype(bool)]
    p = p[(p["t_obs"] < p["derniere_vue"] - 30) & (p["t_obs"] >= debut - 3600)].copy()
    p["capture"] = dossier.name
    return p


def enrichir(p: pd.DataFrame, r: Reseau) -> pd.DataFrame:
    """Ajoute l'heure théorique et le retard calculé ; à défaut, le retard annoncé par le flux."""
    st = r.stop_times[["trip_id", "stop_sequence", "arr", "dep"]]
    p = p.merge(st, on=["trip_id", "stop_sequence"], how="left")
    base = minuit(r.jour)
    theorique = base + p["arr"].where(p["arr"].notna(), p["dep"])
    p["retard"] = (p["t_obs"] - theorique).where(p["arr"].notna(), p["retard_flux"])
    p["theorique"] = p["arr"]
    return p.drop(columns=["arr", "dep"])


def jour_de_service(p: pd.DataFrame) -> date:
    d = p["date"].mode().iloc[0]
    return datetime.strptime(d, "%Y%m%d").date()


# ---------- Indicateurs ----------
def ponctualite(p: pd.DataFrame, cles: list[str]) -> pd.DataFrame:
    g = p.groupby(cles)["retard"]
    out = pd.DataFrame({"passages": g.size(), "a_l_heure": g.apply(lambda x: ((x >= AVANCE_MAX) & (x <= RETARD_MAX)).mean()),
                        "retard_median": g.median(), "retard_p90": g.quantile(0.9),
                        "en_avance": g.apply(lambda x: (x < AVANCE_MAX).mean()), "en_retard": g.apply(lambda x: (x > RETARD_MAX).mean())})
    return out.reset_index()


def propagation(p: pd.DataFrame, r: Reseau) -> pd.DataFrame:
    """Retard moyen selon l'avancement de la course (0 = terminus de départ, 1 = terminus d'arrivée)."""
    bornes = r.stop_times.groupby("trip_id")["stop_sequence"].agg(["min", "max"])
    q = p.join(bornes, on="trip_id").dropna(subset=["min", "max"])
    q = q[q["max"] > q["min"]]
    q["avancement"] = ((q["stop_sequence"] - q["min"]) / (q["max"] - q["min"])).clip(0, 1)
    q["tranche"] = np.minimum((q["avancement"] * 10).astype(int), 9)
    return q.groupby(["groupe", "tranche"])["retard"].agg(["mean", "median", "size"]).reset_index()


def attente(intervalles: np.ndarray) -> float:
    """Attente moyenne d'un voyageur arrivant au hasard : somme des h² / (2 somme des h)."""
    h = intervalles[intervalles > 0]
    return float((h ** 2).sum() / (2 * h.sum())) if len(h) else np.nan


def regularite(p: pd.DataFrame, r: Reseau, lignes: pd.DataFrame) -> pd.DataFrame:
    """Attente en excès des trams : attente réelle moins attente prévue, à l'arrêt le plus observé de chaque sens."""
    out = []
    base = minuit(r.jour)
    tram = lignes[lignes["route_type"] == "0"]
    stl = r.stop_times.merge(tram[["trip_id", "route_short_name", "direction_id"]], on="trip_id")
    for (ligne, sens), q in p[p["route_type"] == "0"].groupby(["route_short_name", "direction_id"]):
        if len(q) < 30:
            continue
        arret = q["stop_id"].value_counts().index[0]
        obs = np.sort(q.loc[q["stop_id"] == arret, "t_obs"].to_numpy(float))
        t0, t1 = obs.min(), obs.max()
        prev = stl[(stl["route_short_name"] == ligne) & (stl["direction_id"] == sens) & (stl["stop_id"] == arret)]
        prev = np.sort(base + prev["arr"].to_numpy(float))
        prev = prev[(prev >= t0) & (prev <= t1)]
        if len(obs) < 8 or len(prev) < 8:
            continue
        ap, ao = attente(np.diff(prev)), attente(np.diff(obs))
        out.append({"ligne": ligne, "sens": sens, "arret": r.stops.loc[r.index[arret], "stop_name"] if arret in r.index else arret,
                    "passages": len(obs), "intervalle_prevu_min": float(np.median(np.diff(prev)) / 60),
                    "attente_prevue_min": ap / 60, "attente_reelle_min": ao / 60, "attente_en_exces_min": (ao - ap) / 60})
    return pd.DataFrame(out)


# ---------- Réseau prévu contre réseau réel ----------
def horaires_observes(r: Reseau, p: pd.DataFrame, supprimees: set[str]) -> pd.DataFrame:
    """Horaires théoriques décalés du retard observé, interpolé entre les arrêts observés de chaque course."""
    st = r.stop_times[~r.stop_times["trip_id"].isin(supprimees)].copy()
    obs = p.dropna(subset=["retard"]).groupby(["trip_id", "stop_sequence"])["retard"].median().reset_index()
    st = st.merge(obs, on=["trip_id", "stop_sequence"], how="left")
    st["decalage"] = 0.0
    observees = set(obs["trip_id"])
    for trip, g in st[st["trip_id"].isin(observees)].groupby("trip_id"):
        m = g["retard"].notna().to_numpy()
        seq = g["stop_sequence"].to_numpy(float)
        st.loc[g.index, "decalage"] = np.interp(seq, seq[m], g["retard"].to_numpy(float)[m])
    st["arr"] = st["arr"] + st["decalage"]
    st["dep"] = np.maximum(st["dep"] + st["decalage"], st["arr"])
    return st.drop(columns=["retard", "decalage"])


def connexions_coupees(r: Reseau, conn: pd.DataFrame, lignes: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    ligne, a, b = COUPURE
    courses = set(lignes.loc[lignes["route_short_name"].str.upper() == ligne, "trip_id"])
    noms = r.stops.set_index("stop_id")["nom"]
    de, ar = conn["de"].map(noms), conn["a"].map(noms)
    coupe = conn["trip"].isin(courses) & (((de == a) & (ar == b)) | ((de == b) & (ar == a)))
    return conn[~coupe].reset_index(drop=True), int(coupe.sum())


def carreaux(zone=ZONE) -> pd.DataFrame:
    f = DATA / "filosofi2021_200m.zip"
    if not f.exists():
        rq = requests.get(URL_CARREAUX, timeout=900, headers={"User-Agent": "Mozilla/5.0 (projet data open source)"})
        rq.raise_for_status()
        f.write_bytes(rq.content)
    vers = Transformer.from_crs("EPSG:4326", "EPSG:3035", always_xy=True)
    xs, ys = vers.transform([zone[0], zone[2]], [zone[1], zone[3]])
    morceaux = []
    with zipfile.ZipFile(f) as z:
        for nom in [n for n in z.namelist() if n.lower().endswith(".csv")]:
            sep = ";" if b";" in z.open(nom).readline() else ","
            for ch in pd.read_csv(io.TextIOWrapper(z.open(nom), encoding="utf-8"), sep=sep, chunksize=500_000, dtype=str):
                ch.columns = [c.lower() for c in ch.columns]
                ch = ch[ch["idcar_200m"].str.startswith("CRS3035")]
                ne = ch["idcar_200m"].str.extract(r"N(\d+)E(\d+)").astype(float)
                dedans = (ne[1] >= xs[0] - 200) & (ne[1] <= xs[1]) & (ne[0] >= ys[0] - 200) & (ne[0] <= ys[1])
                morceaux.append(pd.DataFrame({"x": ne.loc[dedans, 1] + 100, "y": ne.loc[dedans, 0] + 100,
                                              "pop": pd.to_numeric(ch.loc[dedans, "ind"], errors="coerce")}))
    d = pd.concat(morceaux, ignore_index=True).dropna()
    lon, lat = Transformer.from_crs("EPSG:3035", "EPSG:4326", always_xy=True).transform(d["x"].to_numpy(), d["y"].to_numpy())
    d["lat"], d["lon"] = lat, lon
    return d[d["pop"] > 0].reset_index(drop=True)


def fenetre_capture(dossier: Path) -> tuple[int, int]:
    """Départs étudiés : 90 minutes à partir d'un quart d'heure après le début de la capture (heure locale), pour que
    les trajets se fassent pendant la période observée."""
    meta = json.loads((dossier / "meta.json").read_text())
    debut = datetime.fromisoformat(meta["debut"]).astimezone(PARIS)
    fin = datetime.fromisoformat(meta["fin"]).astimezone(PARIS)
    t0 = debut.hour * 3600 + debut.minute * 60 + 15 * 60
    t1 = min(t0 + 90 * 60, fin.hour * 3600 + fin.minute * 60 - 60 * 60)
    return (t0, t1) if t1 - t0 >= 30 * 60 else FENETRE


def temps_moyens(r: Reseau, conn: pd.DataFrame, xy_c: np.ndarray, pop: np.ndarray, fenetre=FENETRE) -> tuple[np.ndarray, dict]:
    """Temps moyen (min) depuis les six pôles vers chaque carreau, départs toutes les 10 min dans la fenêtre."""
    it, acces = Itineraires(r, conn), Acces(r.xy, xy_c)
    cumul, par_pole = np.zeros(len(xy_c)), {}
    departs = range(fenetre[0], fenetre[1] + 1, PAS_DEPART)
    for nom, (la, lo) in POLES.items():
        xo = projeter([la], [lo])[0]
        acc = np.zeros(len(xy_c))
        for t0 in departs:
            acc += np.minimum(acces.temps(it.depuis(xo, t0), xo), 5400) / 60
        acc /= len(departs)
        par_pole[nom] = float(np.average(acc, weights=pop))
        cumul += acc
    return cumul / len(POLES), par_pole


# ---------- Rejeu ----------
def rejeu(dossier: Path, p: pd.DataFrame, lignes: pd.DataFrame) -> dict:
    pos = pd.read_parquet(dossier / "positions.parquet")
    if pos.empty:
        return {}
    pos["h"] = pd.to_datetime(pos["t_flux"], unit="s", utc=True).dt.tz_convert(PARIS)
    heures = pos["h"].dt.hour
    debut_h = 8 if (heures == 8).sum() > 0 else int(heures.mode().iloc[0])
    pos = pos[heures == debut_h].copy()
    t0 = int(pos["t_flux"].min())
    pos["i"] = ((pos["t_flux"] - t0) // 30).astype(int)
    rt = lignes.set_index("trip_id")[["route_short_name", "route_type"]]
    pos = pos.join(rt, on="trip_id").dropna(subset=["route_short_name"])
    q = p.dropna(subset=["retard"]).sort_values("t_obs")[["trip_id", "t_obs", "retard"]]
    pos = pd.merge_asof(pos.sort_values("t_flux"), q.rename(columns={"t_obs": "t_flux"}).astype({"t_flux": pos["t_flux"].dtype}),
                        on="t_flux", by="trip_id", direction="backward")
    veh = []
    for v, g in pos.groupby("vehicule"):
        if len(g) < 10:
            continue
        g = g.drop_duplicates("i").sort_values("i")
        veh.append({"l": str(g["route_short_name"].iloc[-1]), "m": "tram" if g["route_type"].iloc[-1] == "0" else "bus",
                    "p": [[int(i), round(float(la), 5), round(float(lo), 5), None if pd.isna(rd) else int(rd)]
                          for i, la, lo, rd in zip(g["i"], g["lat"], g["lon"], g["retard"])]})
    return {"debut": datetime.fromtimestamp(t0, PARIS).strftime("%Y-%m-%d %H:%M"), "pas": 30, "n": int(pos["i"].max()) + 1, "vehicules": veh}


def traces(r: Reseau, lignes_jour: pd.DataFrame) -> list[dict]:
    if r.shapes.empty:
        return []
    sh = r.shapes.copy()
    sh[["shape_pt_lat", "shape_pt_lon"]] = sh[["shape_pt_lat", "shape_pt_lon"]].astype(float)
    sh["shape_pt_sequence"] = sh["shape_pt_sequence"].astype(int)
    out = []
    t = r.trips.merge(r.routes, on="route_id")
    for (rid, nom, typ, coul), g in t.groupby(["route_id", "route_short_name", "route_type", "route_color"]):
        forme = g["shape_id"].value_counts()
        if forme.empty or not forme.index[0]:
            continue
        s = sh[sh["shape_id"] == forme.index[0]].sort_values("shape_pt_sequence")
        xy = projeter(s["shape_pt_lat"], s["shape_pt_lon"])
        garde, dernier = [], None
        for k, pt in enumerate(xy):
            if dernier is None or np.linalg.norm(pt - dernier) > 30 or k == len(xy) - 1:
                garde.append(k)
                dernier = pt
        s = s.iloc[garde]
        out.append({"l": nom, "m": "tram" if typ == "0" else "bus", "c": "#" + (coul or "888888"),
                    "xy": [[round(a, 5), round(b, 5)] for a, b in zip(s["shape_pt_lat"], s["shape_pt_lon"])]})
    return out


def propre(x):
    if isinstance(x, pd.DataFrame):
        return json.loads(x.to_json(orient="records", force_ascii=False))
    return x


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    liste = captures()
    if not liste:
        raise SystemExit("Aucune capture : lancez d'abord python src/flux.py")
    gtfs = telecharger_gtfs()
    tous, metas, reseaux = [], [], {}
    gardees = []
    for d in liste:
        meta = json.loads((d / "meta.json").read_text())
        meta["capture"] = d.name
        duree = (pd.Timestamp(meta["fin"]) - pd.Timestamp(meta["debut"])).total_seconds() if meta.get("debut") and meta.get("fin") else 0
        if duree < DUREE_MIN_CAPTURE:
            meta["ecartee"] = f"capture de {duree / 60:.0f} min, moins de {DUREE_MIN_CAPTURE // 60} min"
            metas.append(meta)
            continue
        gardees.append(d)
        p = passages_observes(d)
        enrichi = d / "passages_enrichis.parquet"
        if enrichi.exists():
            p = pd.read_parquet(enrichi)
        elif not p.empty:
            jour = jour_de_service(p)
            try:
                reseaux.setdefault(jour, Reseau(gtfs, jour))
                p = enrichir(p, reseaux[jour])
                p.to_parquet(enrichi, index=False)
            except SystemExit:
                p["retard"], p["theorique"] = p["retard_flux"], np.nan
        meta["passages_observes"] = len(p)
        metas.append(meta)
        if not p.empty:
            tous.append(p)
    if not tous:
        raise SystemExit("Aucun passage observé dans les captures.")
    p = pd.concat(tous, ignore_index=True)
    p = p[p["retard"].notna() & p["retard"].between(-1800, 3600)].copy()
    if p.empty:
        raise SystemExit("Aucun passage avec un retard calculable.")
    liste = gardees
    derniere = liste[-1]
    jour = jour_de_service(p[p["capture"] == derniere.name]) if (p["capture"] == derniere.name).any() else jour_de_service(p)
    r = reseaux.get(jour) or Reseau(gtfs, jour)
    lignes = r.ligne_de_course()
    toutes_lignes = r.trips_tous.merge(r.routes, on="route_id", how="left")[["trip_id", "route_short_name", "route_type", "direction_id"]]
    p = p.merge(toutes_lignes, on="trip_id", how="left")
    p["groupe"] = np.where(p["route_type"] == "0", "Tram " + p["route_short_name"].fillna(""), "Bus")
    h = pd.to_datetime(p["t_obs"], unit="s", utc=True).dt.tz_convert(PARIS)
    p["heure"] = h.dt.hour
    p["semaine"] = h.dt.weekday < 5
    print(f"{len(liste)} captures, {len(p):,} passages observés, {p['trip_id'].nunique():,} courses")

    res = {"captures": metas, "volumes": {"captures": len(liste), "captures_ecartees": int(sum("ecartee" in m for m in metas)), "releves": int(sum(m.get("releves", 0) for m in metas if "ecartee" not in m)),
                                          "positions": int(sum(m.get("positions", 0) for m in metas if "ecartee" not in m)), "passages": int(len(p)),
                                          "courses": int(p["trip_id"].nunique()), "jours": int(p["capture"].nunique())},
           "seuils": {"avance_max_s": AVANCE_MAX, "retard_max_s": RETARD_MAX}}
    res["ponctualite_mode"] = propre(ponctualite(p.assign(mode=np.where(p["route_type"] == "0", "tram", "bus")), ["mode"]))
    pl = ponctualite(p, ["groupe", "route_short_name"])
    res["ponctualite_lignes"] = propre(pl[pl["passages"] >= 200].sort_values("a_l_heure"))
    res["ponctualite_heure"] = propre(ponctualite(p.assign(mode=np.where(p["route_type"] == "0", "tram", "bus")), ["mode", "heure"]))
    res["propagation"] = propre(propagation(p.assign(groupe=np.where(p["route_type"] == "0", p["groupe"], "Bus")), r))
    p_jour = p[p["capture"] == derniere.name]
    res["regularite"] = propre(regularite(p_jour.merge(lignes[["trip_id"]], on="trip_id"), r, lignes) if len(p_jour) else pd.DataFrame())
    print(pd.DataFrame(res["ponctualite_mode"]).round(3).to_string())

    # Réseau prévu, réseau réel, scénario de coupure
    c = carreaux()
    xy_c = projeter(c["lat"], c["lon"])
    from scipy.spatial import cKDTree
    d, _ = cKDTree(r.xy).query(xy_c)
    c = c[d <= 600].reset_index(drop=True)
    xy_c, pop = projeter(c["lat"], c["lon"]), c["pop"].to_numpy()
    supprimees = set(pd.read_parquet(derniere / "supprimees.parquet")["trip_id"]) if (derniere / "supprimees.parquet").exists() else set()
    conn_prevu = r.connexions()
    conn_reel = r.connexions(horaires_observes(r, p_jour, supprimees))
    conn_coupe, n_coupees = connexions_coupees(r, conn_prevu, lignes)
    fen = fenetre_capture(derniere)
    t_prevu, poles_prevu = temps_moyens(r, conn_prevu, xy_c, pop, fen)
    t_reel, poles_reel = temps_moyens(r, conn_reel, xy_c, pop, fen)
    jumeau = {"jour": jour.isoformat(), "fenetre": [f"{fen[0] // 3600:02d}:{fen[0] % 3600 // 60:02d}", f"{fen[1] // 3600:02d}:{fen[1] % 3600 // 60:02d}"],
              "habitants": float(pop.sum()), "carreaux": int(len(c)),
              "temps_prevu_min": float(np.average(t_prevu, weights=pop)), "temps_reel_min": float(np.average(t_reel, weights=pop)),
              "poles_prevu": poles_prevu, "poles_reel": poles_reel, "courses_supprimees": len(supprimees),
              "habitants_plus_5_min_reel": float(pop[(t_reel - t_prevu) > 5].sum()),
              "habitants_moins_5_min_reel": float(pop[(t_reel - t_prevu) < -5].sum())}
    carte = {"lat": c["lat"].round(5).tolist(), "lon": c["lon"].round(5).tolist(), "pop": c["pop"].round(0).tolist(),
             "prevu": np.round(t_prevu, 1).tolist(), "reel": np.round(t_reel, 1).tolist()}
    if n_coupees:
        t_coupe, poles_coupe = temps_moyens(r, conn_coupe, xy_c, pop, fen)
        ecart = t_coupe - t_prevu
        jumeau["coupure"] = {"ligne": COUPURE[0], "entre": [COUPURE[1], COUPURE[2]], "connexions_retirees": n_coupees,
                             "temps_min": float(np.average(t_coupe, weights=pop)), "poles": poles_coupe,
                             "habitants_plus_5_min": float(pop[ecart > 5].sum()), "habitants_plus_10_min": float(pop[ecart > 10].sum()),
                             "ecart_moyen_touches_min": float(np.average(ecart[ecart > 5], weights=pop[ecart > 5])) if (ecart > 5).any() else 0.0}
        carte["coupure"] = np.round(t_coupe, 1).tolist()
    else:
        print("Coupure : aucune connexion trouvée entre", COUPURE)
    res["jumeau"] = jumeau
    print(json.dumps(jumeau, ensure_ascii=False, indent=1))

    page = dict(res)
    page["carreaux"] = carte
    page["rejeu"] = rejeu(derniere, p_jour, toutes_lignes)
    page["traces"] = traces(r, lignes)
    page["routes"] = dict(zip(r.routes["route_id"], r.routes["route_short_name"]))
    page["trams"] = sorted(r.routes.loc[r.routes["route_type"] == "0", "route_id"])
    texte = re.sub(r"\b(NaN|-?Infinity)\b", "null", json.dumps(res, ensure_ascii=False, default=float))
    (OUT / "resultats.json").write_text(texte)
    (DOCS / "donnees.json").write_text(re.sub(r"\b(NaN|-?Infinity)\b", "null", json.dumps(page, ensure_ascii=False, separators=(",", ":"), default=float)))


if __name__ == "__main__":
    main()
