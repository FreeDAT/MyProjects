"""Construit les comptes Salesforce (Account) à partir du référentiel Sirene.

Deux fichiers de chargement au format Bulk API 2.0, à charger dans cet ordre en upsert :
1. Account_1_entreprises.csv     clé externe SIREN__c, type d'enregistrement Entreprise ;
2. Account_2_etablissements.csv  clé externe SIRET__c, type Établissement, rattaché à son
   entreprise par la colonne Parent.SIREN__c (relation résolue par clé externe, sans Id).
La colonne RecordTypeId contient le nom développeur du type ; le script de chargement la
remplace par l'Id de l'org cible, qui diffère d'une org à l'autre.
"""
from __future__ import annotations

from pathlib import Path

import re

import numpy as np
import pandas as pd
from pyproj import Transformer

from pipeline import regles

RACINE = Path(__file__).resolve().parents[1]
SOURCE = RACINE / "data" / "sirene_13.parquet"
BULK = RACINE / "outputs" / "bulk"

TYPES_VOIE = {
    "ALL": "Allée", "AV": "Avenue", "BD": "Boulevard", "CAR": "Carrefour", "CHE": "Chemin", "CHEM": "Chemin",
    "CHS": "Chaussée", "CITE": "Cité", "CRS": "Cours", "DOM": "Domaine", "ESP": "Esplanade", "FG": "Faubourg",
    "HAM": "Hameau", "IMP": "Impasse", "LD": "Lieu-dit", "LOT": "Lotissement", "MTE": "Montée", "PARC": "Parc",
    "PAS": "Passage", "PL": "Place", "PRV": "Parvis", "QUA": "Quartier", "QUAI": "Quai", "R": "Rue", "RUE": "Rue",
    "RES": "Résidence", "RPT": "Rond-point", "RTE": "Route", "SQ": "Square", "TRA": "Traverse", "VLA": "Villa",
    "ZA": "ZA", "ZAC": "ZAC", "ZI": "ZI",
}
INDICES = {"B": "bis", "T": "ter", "Q": "quater", "C": "quinquies"}


def _txt(v) -> str:
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) or pd.isna(v) else str(v).strip()


def rue(ligne) -> str:
    morceaux = [_txt(ligne.numero_voie), INDICES.get(_txt(ligne.indice).upper(), _txt(ligne.indice).lower()),
                TYPES_VOIE.get(_txt(ligne.type_voie).upper(), _txt(ligne.type_voie).title()),
                _txt(ligne.libelle_voie).title()]
    adresse = " ".join(m for m in morceaux if m)
    complement = _txt(ligne.complement).title()
    return f"{adresse}\n{complement}" if complement and adresse else (adresse or complement)


SIGLES = {"EDF", "GDF", "IBM", "BNP", "SFR", "CGM", "CMA", "RTE", "HLM", "SA", "SAS", "SARL", "ESAT", "EHPAD", "IME", "OGEC", "AP", "HP", "UGAP", "URSSAF", "CAF", "CPAM", "SNCF", "RATP", "ONET", "AXA", "BPI", "ADP", "CEA", "CNRS", "INRAE", "IRD", "ITER"}
PETITS_MOTS = {"de", "du", "des", "en", "sur", "la", "le", "les", "et", "aux", "l", "d"}


def _mot(m: str, premier: bool) -> str:
    nu = m.strip("().,")
    if nu.isalpha() and nu.isupper() and (nu in SIGLES or not re.search("[AEIOUY]", nu)):
        return m  # sigle : BTP, SNCF, EDF
    parties = []
    for k, p in enumerate(m.split("-")):
        bas = p.lower()
        parties.append(bas if (bas in PETITS_MOTS and (k > 0 or not premier)) else re.sub(r"[a-zà-ÿ]", lambda x: x.group().upper(), bas, count=1))
    return "-".join(parties)


def titre(texte: str) -> str:
    """Casse de titre pour l'affichage (Aix-en-Provence, Fos-sur-Mer), sigles courts conservés."""
    return " ".join(_mot(m, i == 0) for i, m in enumerate(_txt(texte).split()))


def preparer(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["siren"] = df["siren"].astype(str).str.zfill(9)
    df["siret"] = df["siret"].astype(str).str.zfill(14)
    df["siege"] = df["siege"].astype(str).str.lower().isin(["true", "1", "t", "o"])
    for col in ("x", "y"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    ok = df["x"].notna() & df["y"].notna()
    lon = np.full(len(df), np.nan)
    lat = np.full(len(df), np.nan)
    if ok.any():
        t = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)
        lon[ok.values], lat[ok.values] = t.transform(df.loc[ok, "x"].values, df.loc[ok, "y"].values)
    df["lon"], df["lat"] = np.round(lon, 6), np.round(lat, 6)
    df["rue"] = [rue(l) for l in df.itertuples()]
    df["nom_entreprise"] = df["denomination"].fillna(df["sigle"]).fillna("").map(titre)
    complement = df["enseigne"].fillna(df["denomination_usuelle"])
    df["nom_etablissement"] = [
        f"{e} - {titre(c)}" if _txt(c) and regles.normaliser_nom(c) != regles.normaliser_nom(e) else f"{e} - {titre(v)}"
        for e, c, v in zip(df["nom_entreprise"], complement, df["commune"])
    ]
    return df


def entreprises(df: pd.DataFrame, source: str) -> pd.DataFrame:
    ul = df.drop_duplicates("siren").copy()
    tranche = ul["tranche_ul"].map(regles.tranche)
    section = ul["naf_ul"].map(regles.section)
    return pd.DataFrame({
        "SIREN__c": ul["siren"],
        "Name": ul["nom_entreprise"].str.slice(0, 255),
        "RecordTypeId": "Entreprise",
        "Industry": ul["naf_ul"].map(regles.industry),
        "Code_NAF__c": ul["naf_ul"].fillna(""),
        "Section_NAF__c": [s[0] or "" for s in section],
        "Tranche_Effectif__c": [t[0] or "" for t in tranche],
        "NumberOfEmployees": [t[1] if t[1] is not None else "" for t in tranche],
        "Categorie_Entreprise__c": ul["categorie_entreprise"].fillna(""),
        "Categorie_Juridique__c": ul["categorie_juridique"].fillna(""),
        "ESS__c": ul["ess"].fillna("").eq("O").map({True: "true", False: "false"}),
        "Date_Creation__c": ul["date_creation_ul"].fillna(""),
        "Statut_Sirene__c": ul["etat_ul"].map({"A": "Actif", "C": "Fermé"}).fillna("Actif"),
        "Source_Donnees__c": source,
    }).pipe(lambda d: d.drop(columns="Categorie_Entreprise__c") if d["Categorie_Entreprise__c"].eq("").all() else d
    ).sort_values("SIREN__c")


def etablissements(df: pd.DataFrame, source: str) -> pd.DataFrame:
    tranche = df["tranche"].map(regles.tranche)
    section = df["naf"].map(regles.section)
    return pd.DataFrame({
        "SIRET__c": df["siret"],
        "Name": df["nom_etablissement"].str.slice(0, 255),
        "RecordTypeId": "Etablissement",
        "Parent.SIREN__c": df["siren"],
        "Siege__c": df["siege"].map({True: "true", False: "false"}),
        "BillingStreet": df["rue"],
        "BillingPostalCode": df["code_postal"].fillna(""),
        "BillingCity": df["commune"].fillna("").map(titre),
        "BillingCountry": "France",
        "BillingLatitude": df["lat"],
        "BillingLongitude": df["lon"],
        "Industry": df["naf"].map(regles.industry),
        "Code_NAF__c": df["naf"].fillna(""),
        "Section_NAF__c": [s[0] or "" for s in section],
        "Tranche_Effectif__c": [t[0] or "" for t in tranche],
        "NumberOfEmployees": [t[1] if t[1] is not None else "" for t in tranche],
        "Date_Creation__c": df["date_creation"].fillna(""),
        "Statut_Sirene__c": df["etat"].map({"A": "Actif", "F": "Fermé"}),
        "Source_Donnees__c": source,
    }).sort_values("SIRET__c")


def charger_referentiel() -> pd.DataFrame:
    return preparer(pd.read_parquet(SOURCE))


def main() -> None:
    ref = charger_referentiel()
    source = f"Sirene {pd.Timestamp.today():%Y-%m}"
    cible = ref[ref["population"] == "cible"]
    BULK.mkdir(parents=True, exist_ok=True)
    e = entreprises(cible, source)
    s = etablissements(cible, source)
    e.to_csv(BULK / "Account_1_entreprises.csv", index=False, encoding="utf-8", lineterminator="\n")
    s.to_csv(BULK / "Account_2_etablissements.csv", index=False, encoding="utf-8", lineterminator="\n")
    print(f"Comptes Entreprise : {len(e)} · comptes Établissement : {len(s)}")


if __name__ == "__main__":
    main()
