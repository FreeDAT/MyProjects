"""Prix à la pompe de toutes les stations-service de France et coûts du pétrole.

- Archives annuelles du site prix-carburants.gouv.fr : chaque changement de prix de chaque station (XML)
- Brent et prix de gros du gazole et de l'essence au port de New York (FRED, Banque fédérale de Saint-Louis ;
  à défaut, mêmes séries téléchargées chez l'EIA américaine), taux de change euro-dollar (FRED ; à défaut, BCE),
  convertis en centimes d'euro par litre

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
EIA = "https://www.eia.gov/dnav/pet/hist_xls/{code}d.xls"           # mêmes séries que FRED, source d'origine
EIA_CODES = {"DCOILBRENTEU": "RBRTE", "DDFUELNYH": "EER_EPD2DXL0_PF4_Y35NY_DPG", "DGASNYH": "EER_EPMRU_PF4_Y35NY_DPG"}
BCE = "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?format=csvdata&startPeriod=2022-06-01"
CARBURANTS = {"Gazole": "gazole", "E10": "sp95_e10"}
LITRES_PAR_BARIL, LITRES_PAR_GALLON = 158.987, 3.78541
FRAICHEUR_JOURS = 7            # un prix non mis à jour depuis plus de 7 jours n'est plus utilisé
RAYON_CONCURRENCE_KM = 3.0


def _get(url: str, timeout: int = 600) -> bytes:
    r = requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0 (projet data open source)"})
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


def _fred(serie: str) -> pd.Series:
    d = pd.read_csv(io.BytesIO(_get(FRED.format(serie=serie), timeout=90)), na_values=".")
    d.columns = ["date", serie]
    return d.set_index(pd.to_datetime(d["date"]))[serie]


def _eia(serie: str) -> pd.Series:
    d = pd.read_excel(io.BytesIO(_get(EIA.format(code=EIA_CODES[serie]), timeout=120)), sheet_name="Data 1", skiprows=2)
    d.columns = ["date", serie]
    return d.set_index(pd.to_datetime(d["date"]))[serie].astype(float)


def _bce(serie: str) -> pd.Series:
    d = pd.read_csv(io.BytesIO(_get(BCE, timeout=120)))
    return d.set_index(pd.to_datetime(d["TIME_PERIOD"]))["OBS_VALUE"].astype(float).rename(serie)


def serie_cout(serie: str) -> pd.Series | None:
    """FRED d'abord (deux essais), puis la source d'origine : EIA pour les prix, BCE pour le change."""
    secours = [_eia] if serie in EIA_CODES else [_bce]
    for source in [_fred, _fred] + secours:
        try:
            s = source(serie).dropna()
            if len(s):
                print(f"{serie} : {len(s)} jours ({source.__name__.strip('_').upper()})")
                return s
        except Exception as e:
            print(f"{serie} indisponible via {source.__name__.strip('_').upper()} : {str(e)[:120]}")
    return None


def couts() -> pd.DataFrame:
    """Coûts amont en centimes d'euro par litre, jours calendaires (valeur du dernier jour ouvré)."""
    series = {k: s for k in ("DCOILBRENTEU", "DEXUSEU", "DDFUELNYH", "DGASNYH") if (s := serie_cout(k)) is not None}
    if "DEXUSEU" not in series or not ({"DCOILBRENTEU", "DDFUELNYH", "DGASNYH"} & series.keys()):
        raise RuntimeError("Coûts amont indisponibles : ni FRED, ni l'EIA, ni la BCE n'ont répondu")
    d = pd.DataFrame(series)
    d = d.reindex(pd.date_range(d.index.min(), d.index.max())).ffill()
    out = pd.DataFrame(index=d.index)
    if "DCOILBRENTEU" in d:
        out["brent"] = d["DCOILBRENTEU"] / d["DEXUSEU"] / LITRES_PAR_BARIL * 100
    if "DDFUELNYH" in d:
        out["gros_gazole"] = d["DDFUELNYH"] / d["DEXUSEU"] / LITRES_PAR_GALLON * 100
    if "DGASNYH" in d:
        out["gros_essence"] = d["DGASNYH"] / d["DEXUSEU"] / LITRES_PAR_GALLON * 100
    return out.rename_axis("date")


def main() -> None:
    DATA.mkdir(exist_ok=True)
    if (DATA / "prix_journaliers.csv.gz").exists() and (DATA / "stations.csv").exists():
        print("Prix déjà calculés (cache de la semaine) : seuls les coûts amont sont retéléchargés")
        couts().to_csv(DATA / "couts.csv")
        return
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
