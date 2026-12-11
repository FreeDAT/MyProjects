"""Prix à la pompe de toutes les stations-service de France et coûts du pétrole.

- Archives annuelles du site prix-carburants.gouv.fr : chaque changement de prix de chaque station (XML)
- Brent et taux de change euro-dollar (FRED, Banque fédérale de Saint-Louis), prix de gros du gazole et de
  l'essence au port de New York (FRED), convertis en centimes d'euro par litre

Sorties dans data/ :
- prix_journaliers.csv.gz : prix médian par jour, carburant et groupe de stations (toutes, isolées, très
  concurrencées, autoroute)
- stations.csv : position, type de route et nombre de concurrentes à moins de 3 km
- couts.csv : coûts amont en c€/L par jour

Usage : python src/donnees.py
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from lxml import etree
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ANNEES = [2023, 2024, 2025, 2026]
ARCHIVE = "https://donnees.roulez-eco.fr/opendata/annee/{annee}"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}"
CARBURANTS = {"Gazole": "gazole", "E10": "sp95_e10"}
LITRES_PAR_BARIL, LITRES_PAR_GALLON = 158.987, 3.78541
FRAICHEUR_JOURS = 7            # un prix non mis à jour depuis plus de 7 jours n'est plus utilisé
RAYON_CONCURRENCE_KM = 3.0


def _get(url: str) -> bytes:
    r = requests.get(url, timeout=600, headers={"User-Agent": "Mozilla/5.0 (projet data open source)"})
    r.raise_for_status()
    return r.content


def lire_archive(contenu: bytes) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Lecture en flux du XML : une ligne par changement de prix, et une ligne par station."""
    with zipfile.ZipFile(io.BytesIO(contenu)) as z:
        nom = next(n for n in z.namelist() if n.lower().endswith(".xml"))
        prix, stations = [], {}
        for _, pdv in etree.iterparse(z.open(nom), events=("end",), tag="pdv", recover=True):
            sid = pdv.get("id")
            stations[sid] = (pdv.get("latitude"), pdv.get("longitude"), pdv.get("cp"), pdv.get("pop"))
            for p in pdv.iterfind("prix"):
                nom_c = p.get("nom")
                if nom_c in CARBURANTS and p.get("valeur") and p.get("maj"):
                    prix.append((sid, CARBURANTS[nom_c], p.get("maj"), p.get("valeur")))
            pdv.clear()
            while pdv.getprevious() is not None:
                del pdv.getparent()[0]
    p = pd.DataFrame(prix, columns=["station", "carburant", "maj", "valeur"])
    p["maj"] = pd.to_datetime(p["maj"].str.replace("T", " ").str[:19], errors="coerce")
    p["valeur"] = pd.to_numeric(p["valeur"], errors="coerce")
    p.loc[p["valeur"] > 100, "valeur"] /= 1000            # anciens fichiers : millièmes d'euro
    p = p.dropna()
    p = p[p["valeur"].between(0.8, 3.5)]
    s = pd.DataFrame.from_dict(stations, orient="index", columns=["lat", "lon", "cp", "route"])
    s[["lat", "lon"]] = s[["lat", "lon"]].apply(pd.to_numeric, errors="coerce") / 100000
    return p, s.rename_axis("station").reset_index()


def prix_quotidiens(changements: pd.DataFrame, jours: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    """Matrice jour × station du prix en vigueur en fin de journée, pour chaque carburant."""
    out = {}
    for carb, g in changements.groupby("carburant"):
        g = g.sort_values("maj").assign(jour=g["maj"].dt.normalize())
        fin_de_jour = g.groupby(["jour", "station"])["valeur"].last().unstack()
        out[carb] = fin_de_jour.reindex(jours).ffill(limit=FRAICHEUR_JOURS)
    return out


def concurrence(stations: pd.DataFrame) -> pd.Series:
    ok = stations.dropna(subset=["lat", "lon"])
    xy = np.c_[np.radians(ok["lon"]) * np.cos(np.radians(ok["lat"])), np.radians(ok["lat"])] * 6371
    voisins = cKDTree(xy).query_ball_point(xy, RAYON_CONCURRENCE_KM, return_length=True) - 1
    return pd.Series(voisins, index=ok["station"])


def groupes(stations: pd.DataFrame) -> dict[str, set]:
    s = stations.set_index("station")
    return {"toutes": set(s.index), "isolees": set(s.index[s["concurrentes_3km"] == 0]),
            "concurrence_forte": set(s.index[s["concurrentes_3km"] >= 5]), "autoroute": set(s.index[s["route"] == "A"])}


def couts() -> pd.DataFrame:
    """Coûts amont en centimes d'euro par litre, jours calendaires (valeur du dernier jour ouvré)."""
    series = {}
    for serie in ("DCOILBRENTEU", "DEXUSEU", "DDFUELNYH", "DGASNYH"):
        try:
            d = pd.read_csv(io.BytesIO(_get(FRED.format(serie=serie))), na_values=".")
            d.columns = ["date", serie]
            series[serie] = d.set_index(pd.to_datetime(d["date"]))[serie]
        except Exception as e:                                  # une série indisponible ne bloque pas le reste
            print(f"Série {serie} indisponible : {e}")
    d = pd.DataFrame(series)
    d = d.reindex(pd.date_range(d.index.min(), d.index.max())).ffill()
    out = pd.DataFrame(index=d.index)
    out["brent"] = d["DCOILBRENTEU"] / d["DEXUSEU"] / LITRES_PAR_BARIL * 100
    if "DDFUELNYH" in d:
        out["gros_gazole"] = d["DDFUELNYH"] / d["DEXUSEU"] / LITRES_PAR_GALLON * 100
    if "DGASNYH" in d:
        out["gros_essence"] = d["DGASNYH"] / d["DEXUSEU"] / LITRES_PAR_GALLON * 100
    return out.rename_axis("date")


def main() -> None:
    DATA.mkdir(exist_ok=True)
    tous_changements, toutes_stations = [], []
    for a in ANNEES:
        try:
            p, s = lire_archive(_get(ARCHIVE.format(annee=a)))
        except Exception as e:
            print(f"Archive {a} indisponible : {e}")
            continue
        print(f"{a} : {len(p):,} changements de prix, {len(s):,} stations, {p['maj'].min()} → {p['maj'].max()}")
        tous_changements.append(p)
        toutes_stations.append(s.assign(annee=a))
    changements = pd.concat(tous_changements, ignore_index=True)
    stations = pd.concat(toutes_stations).sort_values("annee").drop_duplicates("station", keep="last").drop(columns="annee")
    stations["concurrentes_3km"] = stations["station"].map(concurrence(stations)).fillna(0).astype(int)
    stations.to_csv(DATA / "stations.csv", index=False)
    jours = pd.date_range(changements["maj"].min().normalize(), changements["maj"].max().normalize())
    matrices = prix_quotidiens(changements, jours)
    lignes = []
    for nom, ids in groupes(stations).items():
        for carb, m in matrices.items():
            cols = [c for c in m.columns if c in ids]
            sous = m[cols]
            lignes.append(pd.DataFrame({"date": jours, "groupe": nom, "carburant": carb,
                                        "prix_median": sous.median(axis=1).to_numpy(),
                                        "stations": sous.notna().sum(axis=1).to_numpy()}))
    pd.concat(lignes).to_csv(DATA / "prix_journaliers.csv.gz", index=False)
    couts().to_csv(DATA / "couts.csv")
    print(stations["concurrentes_3km"].describe().to_string())


if __name__ == "__main__":
    main()
