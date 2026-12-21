"""Trafic routier et météo du jumeau de Marseille.

Deux sources de trafic, de natures différentes :
- routes : la base routière de la Métropole (2020), trafic moyen journalier annuel (TMJA) de chaque tronçon,
  tous véhicules et poids lourds. Une partie est mesurée par des comptages, le reste est modélisé : la base
  sert à la cartographie du bruit, chaque tronçon garde son origine.
- capture : l'état de circulation en temps réel du réseau national non concédé (Bison Futé, DATEX II), vitesse
  moyenne et débit toutes les 6 minutes aux stations de comptage des autoroutes urbaines (A7, A50, A55, A507…).
  Le flux n'est servi qu'en HTTP et sans en-tête CORS : une page web ne peut pas le lire en direct. La CI le
  capture donc pendant une pointe (toutes les 6 minutes), publie la capture et l'ajoute à un historique.
La météo de la période capturée vient d'Open-Meteo ; la page lit la météo en direct au même endroit.

    python src/trafic.py routes
    python src/trafic.py capture --minutes 180
"""
from __future__ import annotations

import argparse
import io
import json
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
from pyproj import Transformer

RACINE = Path(__file__).resolve().parents[1]
DOCS = RACINE / "docs"
PARIS = ZoneInfo("Europe/Paris")
ROUTES = "https://data.ampmetropole.fr/api/explore/v2.1/catalog/datasets/comptage-routier-base-routiere-metropole-2020/exports/geojson"
QTV = "http://tipi.bison-fute.gouv.fr/bison-fute-ouvert/publicationsDIR/QTV-DIR/qtvDir.xml"
REF = "http://tipi.bison-fute.gouv.fr/bison-fute-ouvert/publicationsDIR/QTV-DIR/refDir.csv"
METEO = ("https://api.open-meteo.com/v1/forecast?latitude=43.2965&longitude=5.3698&timezone=Europe%2FParis"
         "&hourly=temperature_2m,precipitation,wind_speed_10m,weather_code&past_days=2&forecast_days=1")
BOITE = (5.20, 43.15, 5.58, 43.42)          # Marseille et ses entrées d'autoroute
NS = {"d": "http://datex2.eu/schema/2/2_0"}
CLASSES_TMJA = [0, 2_000, 5_000, 10_000, 20_000, 50_000, 100_000, 10**9]


def telecharger(url: str, essais: int = 4, timeout: int = 300) -> bytes:
    for k in range(essais):
        try:
            r = requests.get(url, timeout=timeout)
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            print(f"  essai {k + 1} : {e}")
            time.sleep(10 * (k + 1))
    raise SystemExit(f"Échec du téléchargement : {url}")


# ---------------------------------------------------------------- base routière (TMJA)

def routes() -> None:
    brut = json.loads(telecharger(ROUTES, timeout=900))
    garde, km = [], {}
    for f in brut["features"]:
        p = f["properties"]
        if not str(p.get("nomcomm") or "").startswith("Marseille") or not f.get("geometry"):
            continue
        g = f["geometry"]
        lignes = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        tv = p.get("tmja_tv")
        if tv is None:
            continue
        mesure = "modélisée" not in str(p.get("specificites") or "").lower()
        for c in lignes:
            pts = [[round(x, 5), round(y, 5)] for x, y in c]
            pts = [q for i, q in enumerate(pts) if i == 0 or q != pts[i - 1]]
            if len(pts) < 2:
                continue
            garde.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": pts},
                          "properties": {"t": int(tv), "pl": int(p.get("tmja_pl") or 0), "v": p.get("vitesse"),
                                         "n": p.get("nb_voies"), "a": p.get("axe") or "", "m": int(mesure)}})
        km_troncon = float(p.get("shape_length") or 0) / 1000
        k = np.searchsorted(CLASSES_TMJA, tv, side="right") - 1
        km[int(k)] = km.get(int(k), 0) + km_troncon
    garde.sort(key=lambda f: f["properties"]["t"])          # les plus chargés dessinés en dernier
    DOCS.joinpath("trafic_routes.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": garde},
                                                                 separators=(",", ":"), ensure_ascii=False))
    df = pd.DataFrame([f["properties"] for f in garde])
    axes = (df[df.a != ""].groupby("a").t.max().sort_values(ascending=False).head(12))
    resume = {"source": "Base routière de la Métropole Aix-Marseille-Provence (cartographie du bruit, 2020)",
              "troncons": int(len(df)), "part_mesuree": float(df.m.mean()),
              "km_par_classe": [{"de": CLASSES_TMJA[k], "a": CLASSES_TMJA[k + 1] if CLASSES_TMJA[k + 1] < 10**9 else None,
                                  "km": round(v, 1)} for k, v in sorted(km.items())],
              "axes": [{"axe": a, "tmja": int(t)} for a, t in axes.items()]}
    DOCS.joinpath("trafic_routes_resume.json").write_text(json.dumps(resume, ensure_ascii=False, indent=1))
    taille = DOCS.joinpath("trafic_routes.geojson").stat().st_size / 1e6
    print(f"{len(garde)} tronçons à Marseille, {taille:.1f} Mo ; part mesurée {resume['part_mesuree']:.1%}")
    print(resume["axes"][:6])


# ---------------------------------------------------------------- stations et capture DATEX II

def stations() -> pd.DataFrame:
    ref = pd.read_csv(io.BytesIO(telecharger(REF)), sep=";", dtype=str)
    for c in ("x_deb", "y_deb", "x_fin", "y_fin"):
        ref[c] = pd.to_numeric(ref[c], errors="coerce")
    ref = ref.dropna(subset=["x_deb", "y_deb"])
    t = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)
    ref["lon"], ref["lat"] = t.transform(ref.x_deb.values, ref.y_deb.values)
    xf, yf = ref.x_fin.fillna(ref.x_deb), ref.y_fin.fillna(ref.y_deb)
    ref["lon2"], ref["lat2"] = t.transform(xf.values, yf.values)
    x0, y0, x1, y1 = BOITE
    dedans = ref.lon.between(x0, x1) & ref.lat.between(y0, y1)
    return ref[dedans].reset_index(drop=True)


def lire_qtv(contenu: bytes) -> tuple[str, dict[str, dict]]:
    racine = ET.fromstring(contenu)
    pub = racine.findtext(".//d:payloadPublication/d:publicationTime", namespaces=NS)
    mesures = {}
    for sm in racine.iterfind(".//d:siteMeasurements", NS):
        ref = sm.find("d:measurementSiteReference", NS)
        if ref is None:
            continue
        m = mesures.setdefault(ref.get("id"), {})
        debit = sm.findtext(".//d:vehicleFlowRate", namespaces=NS)
        vitesse = sm.findtext(".//d:averageVehicleSpeed/d:speed", namespaces=NS)
        if debit is not None:
            m["q"] = float(debit)
        if vitesse is not None:
            m["v"] = float(vitesse)
    return pub, mesures


def meteo_periode(debut: datetime, fin: datetime) -> dict:
    try:
        h = json.loads(telecharger(METEO, timeout=60))["hourly"]
    except SystemExit:
        return {}
    df = pd.DataFrame(h)
    df["time"] = pd.to_datetime(df["time"]).dt.tz_localize(PARIS)
    s = df[(df.time >= debut.replace(minute=0, second=0, microsecond=0)) & (df.time <= fin)]
    if s.empty:
        return {}
    return {"temperature": round(float(s.temperature_2m.mean()), 1), "pluie_mm": round(float(s.precipitation.sum()), 1),
            "vent_kmh": round(float(s.wind_speed_10m.mean()), 1), "code_meteo": int(s.weather_code.max())}


def periode(t: datetime) -> str:
    h = t.hour + t.minute / 60
    return "matin" if 5 <= h < 11 else ("soir" if 15 <= h < 21 else "autre")


def capture(minutes: int) -> None:
    st = stations()
    ids = set(st.code_pme)
    print(f"{len(st)} stations dans la zone : {sorted(st.axe.dropna().unique())}")
    vues, series = [], {}
    fin_prevue = time.time() + minutes * 60
    while True:
        try:
            pub, mesures = lire_qtv(telecharger(QTV, timeout=120))
        except Exception as e:                       # une publication manquée n'arrête pas la capture
            print("  publication illisible :", e)
            pub, mesures = None, {}
        if pub and (not vues or pub != vues[-1]):
            vues.append(pub)
            for i in ids & mesures.keys():
                series.setdefault(i, {})[pub] = mesures[i]
            print(f"  {pub} : {len(ids & mesures.keys())} stations mesurées")
        if time.time() + 60 > fin_prevue:
            break
        time.sleep(max(30, min(360, fin_prevue - time.time() - 30)))
    if len(vues) < 2:
        raise SystemExit("Capture trop courte.")

    pas = sorted(vues)
    actives = [i for i in st.code_pme if i in series and sum("v" in series[i].get(p, {}) for p in pas) >= max(2, len(pas) // 3)]
    s = st.set_index("code_pme").loc[actives]
    vit = {i: [series[i].get(p, {}).get("v") for p in pas] for i in actives}
    deb = {i: [series[i].get(p, {}).get("q") for p in pas] for i in actives}

    # vitesse de référence (fluide) : 90e centile des vitesses observées à la station, sur l'historique et la capture
    chemin_h = DOCS / "trafic_historique.json"
    histo = json.loads(chemin_h.read_text()) if chemin_h.exists() else {"stations": {}, "jours": []}
    ref_v = {}
    for i in actives:
        obs = [v for v in vit[i] if v is not None] + histo["stations"].get(i, {}).get("v90_obs", [])
        ref_v[i] = float(np.percentile(obs, 90)) if obs else None
        histo["stations"].setdefault(i, {})["v90_obs"] = sorted(obs)[-200:]

    debut = datetime.fromisoformat(pas[0]).astimezone(PARIS)
    fin = datetime.fromisoformat(pas[-1]).astimezone(PARIS)
    met = meteo_periode(debut, fin)

    # indicateurs de la capture : vitesse moyenne pondérée par le débit, part du temps en congestion (< 60 % du fluide)
    lignes = []
    for i in actives:
        for k, p in enumerate(pas):
            v, q = vit[i][k], deb[i][k]
            if v is not None:
                lignes.append({"id": i, "k": k, "v": v, "q": q, "r": v / ref_v[i] if ref_v[i] else None})
    L = pd.DataFrame(lignes)
    L["q"] = L["q"].fillna(0)
    par_pas = L.groupby("k").apply(lambda g: pd.Series({
        "vitesse": float(np.average(g.v, weights=g.q)) if g.q.sum() > 0 else float(g.v.mean()),
        "congestion": float((g.r < 0.6).mean()), "debit": float(g.q.sum())}), include_groups=False)
    pire = par_pas.congestion.idxmax()
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    resume = {"date": debut.strftime("%Y-%m-%d"), "jour": jours[debut.weekday()], "periode": periode(debut),
              "debut": debut.strftime("%H:%M"), "fin": fin.strftime("%H:%M"), "publications": len(pas),
              "stations": len(actives), "vitesse_moyenne": round(float(par_pas.vitesse.mean()), 1),
              "part_congestion": round(float((L.r < 0.6).mean()), 3), "pic_congestion": round(float(par_pas.congestion.max()), 3),
              "heure_pic": datetime.fromisoformat(pas[int(pire)]).astimezone(PARIS).strftime("%H:%M"),
              "meteo": met}
    histo["jours"] = [j for j in histo["jours"] if not (j["date"] == resume["date"] and j["periode"] == resume["periode"])] + [resume]
    histo["jours"].sort(key=lambda j: (j["date"], j["debut"]))
    chemin_h.write_text(json.dumps(histo, ensure_ascii=False, separators=(",", ":")))

    sortie = {"resume": resume,
              "pas": [datetime.fromisoformat(p).astimezone(PARIS).strftime("%H:%M") for p in pas],
              "par_pas": {k: [round(x, 3) for x in par_pas[k].tolist()] for k in par_pas.columns},
              "stations": [{"id": i, "axe": s.at[i, "axe"], "sens": s.at[i, "sens_cardinal"] if isinstance(s.at[i, "sens_cardinal"], str) else "",
                            "lon": round(float(s.at[i, "lon"]), 5), "lat": round(float(s.at[i, "lat"]), 5),
                            "lon2": round(float(s.at[i, "lon2"]), 5), "lat2": round(float(s.at[i, "lat2"]), 5),
                            "fluide": round(ref_v[i], 1) if ref_v[i] else None,
                            "v": [None if v is None else round(v) for v in vit[i]], "q": [None if q is None else round(q) for q in deb[i]]}
                           for i in actives]}
    (DOCS / "trafic_capture.json").write_text(json.dumps(sortie, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps(resume, ensure_ascii=False))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("mode", choices=["routes", "capture"])
    a.add_argument("--minutes", type=int, default=180)
    args = a.parse_args()
    routes() if args.mode == "routes" else capture(args.minutes)
