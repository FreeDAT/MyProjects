"""Téléchargement et préparation des données : médecins généralistes (BPE 2025), population et position des communes.

Sorties dans data/ :
- medecins.csv    : un lieu d'exercice de médecin généraliste libéral par ligne (commune, coordonnées)
- communes.csv    : code commune (arrondissement pour Paris, Lyon, Marseille), nom, population, longitude, latitude

Usage : python src/telecharger.py
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BPE = "https://www.insee.fr/fr/statistiques/fichier/8217525/BPE25.parquet"
COMPARATEUR = "https://www.insee.fr/fr/statistiques/fichier/2521169/comparateur_csv.zip"
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}
GENERALISTE = "D265"
COMMUNES_A_ARRONDISSEMENTS = {"75056", "69123", "13055"}


def _get(url: str, fichier: Path) -> Path:
    if not fichier.exists():
        with requests.get(url, timeout=600, headers=ENTETES, stream=True) as r:
            r.raise_for_status()
            with open(fichier, "wb") as f:
                for bloc in r.iter_content(1 << 20):
                    f.write(bloc)
    return fichier


def medecins_et_centres(bpe: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Médecins généralistes, et centre de chaque commune = position moyenne de tous ses équipements (BPE)."""
    eq = pd.read_parquet(bpe, columns=["DEPCOM", "TYPEQU", "LONGITUDE", "LATITUDE"]).dropna(subset=["LONGITUDE", "LATITUDE"])
    eq["DEPCOM"] = eq["DEPCOM"].astype(str)
    centres = eq.groupby("DEPCOM")[["LONGITUDE", "LATITUDE"]].median().rename(columns={"LONGITUDE": "lon_bpe", "LATITUDE": "lat_bpe"})
    med = eq[eq["TYPEQU"] == GENERALISTE].rename(columns={"DEPCOM": "code_commune", "LONGITUDE": "lon", "LATITUDE": "lat"})
    return med[["code_commune", "lon", "lat"]].reset_index(drop=True), centres


def population(zip_comparateur: Path) -> pd.DataFrame:
    """Dernière population connue de chaque commune et arrondissement municipal (comparateur de territoires)."""
    with zipfile.ZipFile(zip_comparateur) as z:
        nom = next(n for n in z.namelist() if n.lower().endswith(".csv") and "metadata" not in n.lower())
        morceaux = []
        for ch in pd.read_csv(io.TextIOWrapper(z.open(nom), encoding="utf-8"), sep=";", dtype=str, chunksize=1_000_000):
            ch.columns = ch.columns.str.upper()
            morceaux.append(ch[(ch["TAB_MEASURE"] == "POP") & ch["GEO_OBJECT"].isin(["COM", "ARM"])])
    pop = pd.concat(morceaux)
    pop["valeur"] = pd.to_numeric(pop["OBS_VALUE"], errors="coerce")
    pop = pop.dropna(subset=["valeur"]).sort_values("TIME_PERIOD").groupby("GEO").last()
    pop = pop[~pop.index.isin(COMMUNES_A_ARRONDISSEMENTS)]
    return pd.DataFrame({"code_commune": pop.index, "population": pop["valeur"].round().astype(int).values,
                         "annee_population": pop["TIME_PERIOD"].values})


def communes(pop: pd.DataFrame, centres_bpe: pd.DataFrame) -> pd.DataFrame:
    """Position : centre des ventes immobilières (ref/communes_dvf.csv) ou, à défaut (Alsace-Moselle), centre des équipements."""
    ref = pd.read_csv(ROOT / "ref" / "communes_dvf.csv", dtype={"code_commune": str, "dep": str})
    c = pop.merge(ref, on="code_commune", how="left").merge(centres_bpe, left_on="code_commune", right_index=True, how="left")
    c["lon"], c["lat"] = c["lon"].fillna(c["lon_bpe"]), c["lat"].fillna(c["lat_bpe"])
    c["dep"] = c["dep"].fillna(c["code_commune"].str[:3].where(c["code_commune"].str.startswith("97"), c["code_commune"].str[:2]))
    c["nom"] = c["nom"].fillna(c["code_commune"])
    return c.dropna(subset=["lon", "lat"])[["code_commune", "nom", "dep", "population", "annee_population", "lon", "lat"]]


def main() -> None:
    DATA.mkdir(exist_ok=True)
    med, centres = medecins_et_centres(_get(BPE, DATA / "BPE25.parquet"))
    pop = population(_get(COMPARATEUR, DATA / "comparateur_csv.zip"))
    com = communes(pop, centres)
    med.to_csv(DATA / "medecins.csv", index=False)
    com.to_csv(DATA / "communes.csv", index=False)
    print(f"{len(med)} lieux d'exercice de médecins généralistes ; {len(com)} communes ; "
          f"{com['population'].sum():,} habitants ; {len(pop) - len(com)} communes sans position")


if __name__ == "__main__":
    main()
