"""Tests unitaires : identifiants, normalisation, et équivalence de la formule Salesforce."""
import random
import re

import pandas as pd
import pytest

from pipeline import ancien_crm, rapprocher, regles
from salesforce import generer_metadonnees as gm


def avec_cle(debut: str) -> str:
    """Complète un numéro par le chiffre qui rend sa clé de Luhn valide."""
    for c in "0123456789":
        if regles.luhn_valide(debut + c):
            return debut + c
    raise AssertionError


def test_luhn_detecte_toute_faute_sur_un_chiffre():
    siret = avec_cle("4433210000001")
    assert regles.siret_valide(siret)
    for i in range(14):
        for c in "0123456789":
            if c != siret[i]:
                assert not regles.siret_valide(siret[:i] + c + siret[i + 1:])


def test_exception_la_poste():
    # Établissements de La Poste : somme des chiffres multiple de 5, pas de clé de Luhn.
    assert regles.siret_valide("35600000000001")  # somme 15 : valide, bien que la clé de Luhn soit fausse
    assert not regles.luhn_valide("35600000000001")
    assert not regles.siret_valide("35600000000002")


def test_formats():
    assert not regles.siret_valide("1234")
    assert not regles.siret_valide("ABCDEFGHIJKLMN")
    assert regles.siren_valide(avec_cle("44332100"))
    assert not regles.siren_valide("443321001")


def test_normalisation_nom():
    assert regles.normaliser_nom("Sté des Établissements MARTIN S.A.S.") == "MARTIN"
    assert regles.normaliser_nom("martin sas") == regles.normaliser_nom("MARTIN")


def test_normalisation_adresse():
    assert regles.normaliser_adresse("12 Bd de la Libération") == regles.normaliser_adresse("12 boulevard de la Liberation")


def test_naf():
    assert regles.industry("62.01Z") == "Technology"
    assert regles.industry("68.20B") == "Other"
    assert regles.section("62.01Z")[0] == "J"
    assert regles.section("01.11Z")[0] == "A"
    assert regles.tranche("12") == ("20 à 49 salariés", 20)


# --- La formule de validation Salesforce donne le même verdict que Python --------------

def evaluer_formule(formule: str, siret: str) -> bool:
    """Interprète la formule de la règle de validation (sous-ensemble utilisé) en Python."""
    env = {
        "AND": lambda *a: all(a), "NOT": lambda a: not a, "IF": lambda c, a, b: a if c else b,
        "ISBLANK": lambda v: v in (None, ""), "REGEX": lambda v, m: re.fullmatch(m, v) is not None,
        "LEFT": lambda v, n: v[:n], "MID": lambda v, d, n: v[d - 1:d - 1 + n],
        "VALUE": lambda v: int(v) if v.isdigit() else 0, "MOD": lambda a, b: a % b,
        "SIRET__c": siret,
    }
    py = formule.replace("<>", "!=")
    py = re.sub(r"(?<![<>!=])=(?!=)", "==", py)
    return eval(py, {"__builtins__": {}}, env)


def test_formule_luhn_equivalente():
    formule = gm.formule_cle_siret()
    rng = random.Random(7)
    cas = ["35600000000001", "35600000000002", "1234567890123", ""]
    for _ in range(3000):
        cas.append("".join(rng.choice("0123456789") for _ in range(14)))
        cas.append(avec_cle("".join(rng.choice("0123456789") for _ in range(13))))
    for s in cas:
        erreur = evaluer_formule(formule, s)
        attendu_erreur = bool(s) and re.fullmatch(r"\d{14}", s) is not None and not regles.siret_valide(s)
        assert erreur == attendu_erreur, s


def test_metadonnees_a_jour():
    """Les fichiers versionnés sont exactement ceux que génère le référentiel des champs."""
    for chemin, contenu in gm.fichiers().items():
        assert chemin.read_text(encoding="utf-8") == contenu, f"{chemin.name} : relancer generer_metadonnees.py"


# --- Rapprochement sur un mini référentiel ------------------------------------------

@pytest.fixture
def referentiel():
    lignes = []
    for i, (nom, rue, cp, ville) in enumerate([
        ("Transports Durance", "12 Avenue de la Libération", "13100", "AIX-EN-PROVENCE"),
        ("Boulangerie du Port", "3 Quai du Port", "13002", "MARSEILLE"),
        ("Société Phocéenne de Nettoyage", "45 Boulevard Michelet", "13008", "MARSEILLE"),
        ("Garlaban Ingénierie", "8 Route de Gémenos", "13400", "AUBAGNE"),
    ]):
        siret = avec_cle(avec_cle(f"{44332100 + i}") + "0001")
        lignes.append({"population": "cible", "siret": siret, "siren": siret[:9], "nom_entreprise": nom,
                       "enseigne": None, "denomination_usuelle": None, "rue": rue, "code_postal": cp, "commune": ville})
    return pd.DataFrame(lignes)


def test_cascade(referentiel):
    r = referentiel
    crm = pd.DataFrame([
        {"Id_ancien": "A1", "Raison_sociale": "x", "Adresse": "", "Code_postal": "", "Ville": "", "SIRET": r.siret[0]},
        {"Id_ancien": "A2", "Raison_sociale": "BOULANGERIE DU PORT SARL", "Adresse": "3 quai du port", "Code_postal": "13007", "Ville": "Marseille 7e", "SIRET": ""},
        {"Id_ancien": "A3", "Raison_sociale": "Ste Phoceene Nettoyage", "Adresse": "45 Bd Michelet", "Code_postal": "13008", "Ville": "MARSEILLE", "SIRET": r.siret[2][:9]},
        {"Id_ancien": "A4", "Raison_sociale": "Pizzeria Inconnue", "Adresse": "1 rue Nulle", "Code_postal": "13600", "Ville": "La Ciotat", "SIRET": ""},
    ])
    res = rapprocher.rapprocher(crm, r).set_index("Id_ancien")
    assert res.loc["A1", "methode"] == "SIRET" and res.loc["A1", "decision"] == "auto"
    assert res.loc["A2", "siret_propose"] == r.siret[1] and res.loc["A2", "decision"] == "auto"
    assert res.loc["A3", "methode"].startswith("SIREN") and res.loc["A3", "siret_propose"] == r.siret[2]
    assert res.loc["A4", "decision"] == "aucun"


def test_degradation_reproductible():
    rng1, rng2 = ancien_crm.np.random.default_rng(1), ancien_crm.np.random.default_rng(1)
    assert ancien_crm.siret_saisi(rng1, "44332100000017") == ancien_crm.siret_saisi(rng2, "44332100000017")
