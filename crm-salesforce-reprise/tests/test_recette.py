"""Recette des fichiers de chargement, exécutée par la CI après le pipeline.

Ce qu'une org refuserait au chargement est vérifié avant : colonnes inconnues, valeurs hors
liste, clés externes en double, parent introuvable, SIRET invalide ou incohérent avec son
SIREN. Plus les seuils de qualité du rapprochement.
"""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import pytest

from pipeline import regles

RACINE = Path(__file__).resolve().parents[1]
BULK = RACINE / "outputs" / "bulk"
CHAMPS = RACINE / "salesforce" / "force-app" / "main" / "default" / "objects" / "Account" / "fields"
NS = {"m": "http://soap.sforce.com/2006/04/metadata"}
STANDARD = {"Name", "RecordTypeId", "Industry", "NumberOfEmployees", "BillingStreet", "BillingPostalCode",
            "BillingCity", "BillingCountry", "BillingLatitude", "BillingLongitude"}

pytestmark = pytest.mark.skipif(not (BULK / "Account_2_etablissements.csv").exists(), reason="pipeline non exécuté")


def lire(nom):
    return pd.read_csv(BULK / nom, dtype=str, keep_default_na=False)


@pytest.fixture(scope="module")
def ent():
    return lire("Account_1_entreprises.csv")


@pytest.fixture(scope="module")
def eta():
    return lire("Account_2_etablissements.csv")


def champs_personnalises() -> dict[str, ET.Element]:
    return {f.name.split(".")[0]: ET.parse(f).getroot() for f in CHAMPS.glob("*.field-meta.xml")}


def valeurs_liste(racine: ET.Element) -> set[str] | None:
    v = racine.findall(".//m:valueSetDefinition/m:value/m:fullName", NS)
    return {x.text for x in v} if v else None


def test_colonnes_connues(ent, eta):
    perso = champs_personnalises()
    externes = {n for n, r in perso.items() if r.findtext("m:externalId", namespaces=NS) == "true"}
    for df in (ent, eta, lire("Account_3_reprise_ancien_crm.csv")):
        for col in df.columns:
            if col.startswith("Parent."):
                assert col.split(".")[1] in externes, col
            else:
                assert col in STANDARD or col in perso, f"colonne inconnue de l'org : {col}"


def test_valeurs_de_liste(ent, eta):
    for nom, racine in champs_personnalises().items():
        autorisees = valeurs_liste(racine)
        if not autorisees:
            continue
        for df in (ent, eta):
            if nom in df.columns:
                hors = set(df[nom]) - autorisees - {""}
                assert not hors, f"{nom} : valeurs hors liste {sorted(hors)[:5]}"


def test_longueurs(ent, eta):
    for nom, racine in champs_personnalises().items():
        longueur = racine.findtext("m:length", namespaces=NS)
        for df in (ent, eta):
            if longueur and nom in df.columns:
                assert df[nom].str.len().max() <= int(longueur), nom
    assert ent["Name"].str.len().between(1, 255).all() and eta["Name"].str.len().between(1, 255).all()


def test_cles_externes_uniques(ent, eta):
    assert ent["SIREN__c"].is_unique and eta["SIRET__c"].is_unique


def test_identifiants_valides_et_coherents(ent, eta):
    assert ent["SIREN__c"].map(regles.siren_valide).mean() > 0.999
    assert eta["SIRET__c"].map(regles.siret_valide).all()
    assert (eta["SIRET__c"].str[:9] == eta["Parent.SIREN__c"]).all()


def test_tout_etablissement_a_son_parent(ent, eta):
    assert set(eta["Parent.SIREN__c"]) <= set(ent["SIREN__c"])


def test_geolocalisation_dans_le_departement(eta):
    lat = pd.to_numeric(eta["BillingLatitude"], errors="coerce").dropna()
    lon = pd.to_numeric(eta["BillingLongitude"], errors="coerce").dropna()
    assert len(lat) / len(eta) > 0.8  # Sirene ne géolocalise pas tous les établissements
    assert lat.between(43.1, 43.95).mean() > 0.995 and lon.between(4.2, 5.85).mean() > 0.995


def test_formats(eta):
    assert eta["BillingPostalCode"].str.fullmatch(r"13\d{3}").all()
    assert eta["NumberOfEmployees"].str.fullmatch(r"\d+").all()
    dates = eta["Date_Creation__c"][eta["Date_Creation__c"] != ""]
    assert dates.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()


def test_reprise_pointe_sur_des_comptes_charges(eta):
    rep = lire("Account_3_reprise_ancien_crm.csv")
    assert set(rep["SIRET__c"]) <= set(eta["SIRET__c"])
    assert rep["Ancien_Id_CRM__c"].is_unique and rep["SIRET__c"].is_unique


def test_qualite_du_rapprochement():
    ev = json.loads((RACINE / "outputs" / "evaluation.json").read_text(encoding="utf-8"))
    assert ev["auto"]["precision"] >= 0.97, "trop de fusions erronées : relever le seuil automatique"
    assert ev["auto"]["rappel"] >= 0.80
    assert ev["faux_positifs_auto_sur_absents"] / ev["absents_du_referentiel"] <= 0.05


def test_requetes_soql_lisibles():
    for f in (RACINE / "salesforce" / "soql").glob("*.soql"):
        texte = " ".join(l for l in f.read_text(encoding="utf-8").splitlines() if not l.startswith("//"))
        assert re.match(r"\s*SELECT\s.+\sFROM\s+Account\b", texte, re.S), f.name
