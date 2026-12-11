"""PFAS dans l'eau du robinet : résultats du contrôle sanitaire des ARS (API Hub'Eau « qualité de l'eau potable »).

On récupère, pour la France entière, tous les résultats depuis 2023 :
- somme des 20 PFAS (code 8847), dont la limite de qualité est 0,1 µg/L
- somme de 4 PFAS (PFOA, PFNA, PFHxS, PFOS ; code 9268)
- les principales molécules individuelles, pour reconnaître les « signatures » de contamination

Une requête Hub'Eau renvoie au plus 20 000 lignes : la période est découpée automatiquement jusqu'à passer sous ce seuil.

Usage : python src/donnees.py
"""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
API = "https://hubeau.eaufrance.fr/api/v1/qualite_eau_potable/resultats_dis"
DEBUT, FIN = pd.Timestamp("2023-01-01"), pd.Timestamp("2026-12-31")
PARAMETRES = {"8847": "somme_20", "9268": "somme_4", "5347": "PFOA", "6561": "PFOS", "6830": "PFHxS", "6508": "PFNA",
              "5980": "PFBA", "5979": "PFPeA", "5978": "PFHxA", "5977": "PFHpA", "6025": "PFBS", "6509": "PFDA"}
CHAMPS = ["code_commune", "nom_commune", "code_parametre", "resultat_numerique", "resultat_alphanumerique",
          "date_prelevement", "reseaux", "nom_distributeur", "nom_moa", "code_prelevement"]
MAX_LIGNES = 19000


def _get(params: dict) -> dict:
    for essai in range(6):
        try:
            r = requests.get(API, params=params, timeout=120)
            if r.status_code in (200, 206):
                return r.json()
            r.raise_for_status()
        except requests.RequestException:
            if essai == 5:
                raise
            time.sleep(5 * (essai + 1))
    raise RuntimeError(params)


def compter(code: str, debut: pd.Timestamp, fin: pd.Timestamp) -> int:
    return _get({"code_parametre": code, "date_min_prelevement": debut.strftime("%Y-%m-%d"),
                 "date_max_prelevement": fin.strftime("%Y-%m-%d"), "size": 1})["count"]


def recuperer(code: str, debut: pd.Timestamp = DEBUT, fin: pd.Timestamp = FIN) -> list[dict]:
    n = compter(code, debut, fin)
    if n == 0:
        return []
    if n > MAX_LIGNES and (fin - debut).days > 1:          # trop de lignes : on coupe la période en deux
        milieu = debut + (fin - debut) / 2
        return recuperer(code, debut, milieu.normalize()) + recuperer(code, milieu.normalize() + pd.Timedelta(days=1), fin)
    lignes, page = [], 1
    while len(lignes) < n:
        r = _get({"code_parametre": code, "date_min_prelevement": debut.strftime("%Y-%m-%d"),
                  "date_max_prelevement": fin.strftime("%Y-%m-%d"), "size": 5000, "page": page, "fields": ",".join(CHAMPS)})
        if not r["data"]:
            break
        lignes += r["data"]
        page += 1
    return lignes


def main() -> None:
    DATA.mkdir(exist_ok=True)
    tout = []
    for code, nom in PARAMETRES.items():
        lignes = recuperer(code)
        print(f"{nom} ({code}) : {len(lignes):,} résultats")
        d = pd.DataFrame(lignes)
        if len(d):
            d["parametre"] = nom
            # un prélèvement peut concerner plusieurs réseaux de distribution (UDI) : une ligne par réseau
            d = d.explode("reseaux")
            d["reseau"] = d["reseaux"].apply(lambda r: r.get("code") if isinstance(r, dict) else None)
            d["nom_reseau"] = d["reseaux"].apply(lambda r: r.get("nom") if isinstance(r, dict) else None)
            tout.append(d.drop(columns=["reseaux"]))
    pd.concat(tout, ignore_index=True).to_csv(DATA / "resultats_pfas.csv.gz", index=False)
    communes_desservies().to_csv(DATA / "communes_udi.csv.gz", index=False)


def communes_desservies(annee: int = 2025) -> pd.DataFrame:
    """Correspondance réseau de distribution (UDI) → communes desservies, département par département."""
    url = "https://hubeau.eaufrance.fr/api/v1/qualite_eau_potable/communes_udi"
    deps = [f"{i:02d}" for i in range(1, 96) if i != 20] + ["2A", "2B", "971", "972", "973", "974", "976"]
    lignes = []
    for dep in deps:
        page = 1
        while True:
            for essai in range(5):
                try:
                    r = requests.get(url, params={"annee": annee, "code_departement": dep, "size": 5000, "page": page}, timeout=120)
                    break
                except requests.RequestException:
                    time.sleep(5 * (essai + 1))
            if r.status_code not in (200, 206):
                break
            data = r.json().get("data", [])
            lignes += [{"code_commune": x.get("code_commune"), "reseau": x.get("code_reseau"), "nom_reseau": x.get("nom_reseau"),
                        "nom_quartier": x.get("nom_quartier")} for x in data]
            if len(data) < 5000:
                break
            page += 1
    d = pd.DataFrame(lignes).drop_duplicates(["code_commune", "reseau"])
    print(f"{len(d):,} couples commune-réseau, {d['reseau'].nunique():,} réseaux")
    return d


if __name__ == "__main__":
    main()
