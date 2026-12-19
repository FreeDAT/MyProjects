"""Règles métier partagées : contrôle des identifiants, normalisation, correspondances."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parents[1]

# --- Identifiants -------------------------------------------------------------

LA_POSTE = "356000000"


def luhn_valide(chiffres: str) -> bool:
    """Clé de Luhn, celle des SIREN et SIRET."""
    total = 0
    for i, c in enumerate(reversed(chiffres)):
        n = int(c)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def siren_valide(siren: str | None) -> bool:
    return bool(siren) and bool(re.fullmatch(r"\d{9}", siren)) and luhn_valide(siren)


def siret_valide(siret: str | None) -> bool:
    """14 chiffres et clé de Luhn. Les établissements de La Poste font exception :
    leur SIRET est valide quand la somme de ses chiffres est un multiple de 5."""
    if not siret or not re.fullmatch(r"\d{14}", siret):
        return False
    if siret.startswith(LA_POSTE):
        return sum(int(c) for c in siret) % 5 == 0
    return luhn_valide(siret)


# --- Normalisation des raisons sociales et des adresses ----------------------

FORMES = r"\b(SARL|SASU|SAS|SA|EURL|SCI|SNC|SCOP|SCP|SELARL|SELAS|GIE|SEM|SPL|SCIC|EARL|GAEC)\b"
MOTS_VIDES = r"\b(SOCIETE|STE|ETABLISSEMENTS?|ETS|ET|DE|DES|DU|LA|LE|LES|L|D|ET CIE|CIE)\b"
VOIES = {
    "AV": "AVENUE", "BD": "BOULEVARD", "BLD": "BOULEVARD", "CHE": "CHEMIN", "CHEM": "CHEMIN",
    "RTE": "ROUTE", "PL": "PLACE", "IMP": "IMPASSE", "ALL": "ALLEE", "QU": "QUAI",
    "TRA": "TRAVERSE", "TSSE": "TRAVERSE", "CRS": "COURS", "ZA": "ZONE ARTISANALE",
    "ZI": "ZONE INDUSTRIELLE", "ZAC": "ZONE AMENAGEMENT CONCERTE", "R": "RUE", "LOT": "LOTISSEMENT",
}


def sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))


def _base(texte: str | None) -> str:
    if not texte:
        return ""
    t = sans_accents(str(texte)).upper()
    t = re.sub(r"(?<=\b[A-Z])\.(?=[A-Z]\b)", "", t)  # S.A.S. -> SAS
    t = re.sub(r"[^A-Z0-9 ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def normaliser_nom(nom: str | None) -> str:
    t = _base(nom)
    t = re.sub(FORMES, " ", t)
    t = re.sub(MOTS_VIDES, " ", t)
    return re.sub(r"\s+", " ", t).strip()


def normaliser_adresse(adresse: str | None) -> str:
    mots = [VOIES.get(m, m) for m in _base(adresse).split()]
    return " ".join(mots)


# --- Référentiel NAF -> Salesforce -------------------------------------------


@lru_cache
def referentiel() -> dict:
    return yaml.safe_load((RACINE / "referentiel" / "naf_vers_salesforce.yml").read_text(encoding="utf-8"))


def division(code_naf: str | None) -> str | None:
    if not code_naf or not re.match(r"\d{2}", str(code_naf)):
        return None
    return str(code_naf)[:2]


def industry(code_naf: str | None) -> str:
    d = division(code_naf)
    return referentiel()["industry"].get(d, "Other") if d else "Other"


def section(code_naf: str | None) -> tuple[str, str] | tuple[None, None]:
    d = division(code_naf)
    if d is None:
        return (None, None)
    for lettre, debut, fin, libelle in referentiel()["sections"]:
        if debut <= d <= fin:
            return (lettre, libelle)
    return (None, None)


def tranche(code: str | None) -> tuple[str | None, int | None]:
    v = referentiel()["tranches"].get(str(code) if code is not None else "")
    return (v[0], v[1]) if v else (None, None)
