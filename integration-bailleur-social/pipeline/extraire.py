"""Extraction du patrimoine : RPLS au logement, Bouches-du-Rhône, un fichier par millésime.

Le fichier brut (UTF-8, séparateur « ; ») est contrôlé contre le contrat d'interface, puis
normalisé pour le chargement en masse dans SQL Server : colonnes dans l'ordre du staging,
encodage UTF-16 (BULK INSERT DATAFILETYPE = 'widechar'), tabulations et fins de ligne CRLF.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import requests
import yaml

RACINE = Path(__file__).resolve().parents[1]
API = "https://data.statistiques.developpement-durable.gouv.fr/dido/api/v1"
DATASET = "6390f7cb84f0679b04942fc2"
DATAFILE = "f3c2f2cb-8fb1-40fd-8733-964247744c9a"
DEPARTEMENT = "13"
LANDING = RACINE / "data" / "landing"
BULK = RACINE / "data" / "bulk"


def contrat() -> dict:
    return yaml.safe_load((RACINE / "contrat" / "contrat_interface.yml").read_text(encoding="utf-8"))


def colonnes_staging() -> list[str]:
    return ["millesime", "num_ligne"] + [c["staging"] for c in contrat()["colonnes"]]


def millesimes_disponibles() -> list[str]:
    d = requests.get(f"{API}/datasets/{DATASET}", timeout=60).json()
    f = next(x for x in d["datafiles"] if x["rid"] == DATAFILE)
    return sorted(m["millesime"] for m in f["millesimes"])


def telecharger(millesime: str) -> Path:
    LANDING.mkdir(parents=True, exist_ok=True)
    cible = LANDING / f"rpls_{DEPARTEMENT}_{millesime}.csv"
    if cible.exists() and cible.stat().st_size > 0:
        return cible
    params = {"millesime": millesime, "withColumnName": "true", "withColumnDescription": "false",
              "withColumnUnit": "false", "DEP_CODE": f"eq:{DEPARTEMENT}"}
    with requests.get(f"{API}/datafiles/{DATAFILE}/csv", params=params, stream=True, timeout=600) as r:
        r.raise_for_status()
        tmp = cible.with_suffix(".part")
        with open(tmp, "wb") as f:
            for bloc in r.iter_content(1 << 20):
                f.write(bloc)
    tmp.rename(cible)
    return cible


def resoudre(entete: list[str]) -> dict[str, str]:
    """Associe chaque colonne du contrat à la colonne présente dans le fichier, nom courant ou alias."""
    presentes = set(entete)
    correspondance = {}
    for c in contrat()["colonnes"]:
        for nom in [c["source"], *c.get("alias", [])]:
            if nom in presentes:
                correspondance[c["source"]] = nom
                break
    return correspondance


def controler_schema(entete: list[str]) -> dict:
    """Compare l'en-tête reçu au contrat : obligatoires manquantes, facultatives manquantes, renommées, non reprises."""
    attendues = contrat()["colonnes"]
    trouvees = resoudre(entete)
    manquantes_obl = [c["source"] for c in attendues if c["obligatoire"] and c["source"] not in trouvees]
    manquantes_fac = [c["source"] for c in attendues if not c["obligatoire"] and c["source"] not in trouvees]
    renommees = {s: n for s, n in trouvees.items() if s != n}
    en_trop = sorted(set(entete) - set(trouvees.values()))
    return {"manquantes_obligatoires": manquantes_obl, "manquantes_facultatives": manquantes_fac,
            "renommees": renommees, "colonnes_non_reprises": len(en_trop)}


def nettoyer(valeur: str | None) -> str:
    if valeur is None:
        return ""
    return valeur.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


def normaliser(source: Path, millesime: str) -> tuple[Path, int, dict]:
    """Écrit le fichier de chargement en masse ; renvoie son chemin, le nombre de lignes et le contrôle de schéma."""
    BULK.mkdir(parents=True, exist_ok=True)
    cible = BULK / f"rpls_{DEPARTEMENT}_{millesime}.tsv"
    sources = [c["source"] for c in contrat()["colonnes"]]
    with open(source, encoding="utf-8", newline="") as f:
        lecteur = csv.reader(f, delimiter=";", quotechar='"')
        entete = next(lecteur)
        schema = controler_schema(entete)
        if schema["manquantes_obligatoires"]:
            print("En-tête reçu :", entete, flush=True)
            raise ValueError(f"Colonnes obligatoires absentes de l'extraction {millesime} : {schema['manquantes_obligatoires']}")
        position = {nom: i for i, nom in enumerate(entete)}
        index = {c: position[n] for c, n in resoudre(entete).items()}
        n = 0
        with open(cible, "w", encoding="utf-16", newline="\r\n") as sortie:
            sortie.write("\t".join(colonnes_staging()) + "\n")
            for n, ligne in enumerate(lecteur, start=1):
                valeurs = [millesime, str(n)] + [nettoyer(ligne[index[c]]) if c in index and index[c] < len(ligne) else "" for c in sources]
                sortie.write("\t".join(valeurs) + "\n")
    return cible, n, schema


def main(millesimes: list[str] | None = None) -> dict:
    millesimes = millesimes or millesimes_disponibles()
    bilan = {}
    for m in millesimes:
        brut = telecharger(m)
        fichier, n, schema = normaliser(brut, m)
        bilan[m] = {"fichier": fichier.name, "lignes": n, **schema}
        print(m, n, "lignes", schema, flush=True)
    (RACINE / "data" / "extraction.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=2), encoding="utf-8")
    return bilan


if __name__ == "__main__":
    main(sys.argv[1:] or None)
