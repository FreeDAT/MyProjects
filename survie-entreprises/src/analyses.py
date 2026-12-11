"""Survie des entreprises françaises : qui tient 3 ans, 5 ans, 10 ans ?

- Taux de survie à k ans d'une cohorte = part des entreprises créées l'année N qui ne sont pas cessées au répertoire
  k ans après leur création. C'est une survie administrative : une entreprise en sommeil reste inscrite tant
  qu'elle n'est pas radiée. Elle dépasse donc la pérennité mesurée par l'enquête Sine de l'Insee (activité réelle),
  à laquelle on la compare. Une cohorte n'est retenue pour un horizon que si toutes ses entreprises ont pu être suivies
  jusqu'au bout (31 décembre de l'année N + k ans avant la date d'extraction) : pas de censure à corriger.
- Comparaisons par forme juridique, par secteur (section NAF) et par département.
- Effet territoire : survie observée d'un département moins la survie attendue compte tenu de ses secteurs et de
  ses cohortes (standardisation indirecte sur les taux nationaux) ; un territoire n'est pas pénalisé parce qu'il
  compte beaucoup de restaurants.
- Flux : créations et cessations par mois depuis 1990.

Usage : python src/analyses.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
HORIZONS = {1: "cessees_1an", 2: "cessees_2ans", 3: "cessees_3ans", 5: "cessees_5ans", 10: "cessees_10ans"}
SECTIONS = {"A": "Agriculture", "B": "Industries extractives", "C": "Industrie manufacturière", "D": "Énergie",
            "E": "Eau et déchets", "F": "Construction", "G": "Commerce", "H": "Transports et entreposage",
            "I": "Hébergement et restauration", "J": "Information et communication", "K": "Finance et assurance",
            "L": "Immobilier", "M": "Activités spécialisées, scientifiques et techniques", "N": "Services administratifs et de soutien",
            "O": "Administration publique", "P": "Enseignement", "Q": "Santé et action sociale", "R": "Arts et spectacles",
            "S": "Autres services", "T": "Ménages employeurs", "U": "Extraterritorial"}
FORMES = ["société commerciale", "entrepreneur individuel"]
# Le répertoire ne garde pas les unités cessées depuis longtemps (unités purgées) : pour les cohortes des années 1990,
# les entreprises disparues manquent et la survie paraît proche de 100 %. Le biais disparaît au début des années 2000.
PREMIERE_COHORTE = 2005


def cohortes_completes(extraction: pd.Timestamp, k: int) -> int:
    """Dernière cohorte entièrement suivie sur k ans."""
    return extraction.year - k - (0 if (extraction.month, extraction.day) == (12, 31) else 1)


def taux(d: pd.DataFrame, k: int) -> pd.Series:
    return 1 - d[HORIZONS[k]] / d["creees"]


def par_cohorte(s: pd.DataFrame, extraction: pd.Timestamp) -> pd.DataFrame:
    g = s[s["cohorte"] >= PREMIERE_COHORTE].groupby(["cohorte", "forme"])[["creees"] + list(HORIZONS.values())].sum().reset_index()
    for k in HORIZONS:
        g[f"survie_{k}"] = taux(g, k).where(g["cohorte"] <= cohortes_completes(extraction, k))
    return g


def par_section(s: pd.DataFrame, extraction: pd.Timestamp, forme: str, k: int = 3, fenetre: int = 8) -> pd.DataFrame:
    fin = cohortes_completes(extraction, k)
    d = s[(s["forme"] == forme) & s["cohorte"].between(fin - fenetre + 1, fin) & (s["section"] != "?")]
    g = d.groupby("section")[["creees", HORIZONS[k]]].sum()
    g = g[g["creees"] >= 1000]
    g[f"survie_{k}"] = 1 - g[HORIZONS[k]] / g["creees"]
    g["libelle"] = g.index.map(SECTIONS)
    g["cohortes"] = f"{fin - fenetre + 1}-{fin}"
    return g.reset_index().sort_values(f"survie_{k}")


def metropole(dep: pd.Series) -> pd.Series:
    d = dep.astype(str)
    return d.isin(["2A", "2B"]) | (d.str.fullmatch(r"\d{2}") & (pd.to_numeric(d, errors="coerce") <= 95))


def effet_territoire(s: pd.DataFrame, extraction: pd.Timestamp, forme: str, k: int = 3, fenetre: int = 8) -> pd.DataFrame:
    """Survie observée moins survie attendue (taux nationaux par cohorte et section appliqués aux créations du
    département), en points, avec un intervalle à 95 % binomial. Métropole seulement : outre-mer, les cessations
    sont très peu enregistrées au répertoire (survie à 3 ans proche de 98 %), ce qui fausserait la comparaison."""
    fin = cohortes_completes(extraction, k)
    d = s[(s["forme"] == forme) & s["cohorte"].between(fin - fenetre + 1, fin) & metropole(s["departement"])].copy()
    nat = d.groupby(["cohorte", "section"])[["creees", HORIZONS[k]]].sum()
    d = d.join((nat[HORIZONS[k]] / nat["creees"]).rename("taux_national"), on=["cohorte", "section"])
    d["attendues"] = d["creees"] * d["taux_national"]
    g = d.groupby("departement").agg(creees=("creees", "sum"), cessees=(HORIZONS[k], "sum"), attendues=("attendues", "sum"))
    g = g[g["creees"] >= 500]
    g["survie_observee"] = 1 - g["cessees"] / g["creees"]
    g["survie_attendue"] = 1 - g["attendues"] / g["creees"]
    g["ecart_points"] = 100 * (g["survie_observee"] - g["survie_attendue"])
    g["ic_points"] = 100 * 1.96 * np.sqrt(g["survie_observee"] * (1 - g["survie_observee"]) / g["creees"])
    return g.reset_index().sort_values("ecart_points")


def outre_mer(s: pd.DataFrame, extraction: pd.Timestamp, k: int = 3, fenetre: int = 8) -> list[dict]:
    """Contrôle de qualité : survie à 3 ans des sociétés en métropole et outre-mer."""
    fin = cohortes_completes(extraction, k)
    d = s[(s["forme"] == "société commerciale") & s["cohorte"].between(fin - fenetre + 1, fin) & (s["departement"] != "?")]
    d = d.assign(zone=np.where(metropole(d["departement"]), "métropole", np.where(d["departement"].astype(str).str.startswith("97"), "outre-mer", "autre")))
    g = d.groupby("zone")[["creees", HORIZONS[k]]].sum()
    g["survie_3"] = 1 - g[HORIZONS[k]] / g["creees"]
    return g.reset_index().to_dict("records")


# Pérennité à 5 ans mesurée par l'enquête Sine de l'Insee (activité réelle, hors micro-entrepreneurs)
INSEE_SINE = {"societes_2014_5ans": 0.67, "societes_2018_5ans": 0.706, "ensemble_hors_micro_2014_5ans": 0.61, "ensemble_hors_micro_2018_5ans": 0.69,
              "micro_entrepreneurs_2018_5ans": 0.28}


def flux_annuels(f: pd.DataFrame, fin: int) -> pd.DataFrame:
    f = f.assign(annee=f["mois"].str[:4].astype(int)).fillna({"creations": 0, "cessations": 0})
    f = f[f["annee"].between(PREMIERE_COHORTE, fin)]
    return f.groupby(["annee", "forme"])[["creations", "cessations"]].sum().reset_index()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    meta = json.loads((DATA / "meta.json").read_text())
    extraction = pd.Timestamp(meta["extraction"])
    s = pd.read_parquet(DATA / "survie.parquet")
    f = pd.read_parquet(DATA / "flux.parquet")
    coh = par_cohorte(s, extraction)
    sections = {forme: par_section(s, extraction, forme).to_dict("records") for forme in FORMES}
    territoires = {forme: effet_territoire(s, extraction, forme).to_dict("records") for forme in FORMES}
    fa = flux_annuels(f, extraction.year)
    recent = coh[coh["forme"].isin(FORMES)]
    res = {"meta": meta, "derniere_cohorte_3ans": cohortes_completes(extraction, 3), "derniere_cohorte_5ans": cohortes_completes(extraction, 5),
           "survie_par_cohorte": recent.round(4).to_dict("records"), "sections": sections, "territoires": territoires,
           "flux_annuels": fa.to_dict("records"), "outre_mer": outre_mer(s, extraction), "insee_sine": INSEE_SINE}
    texte = json.dumps(res, ensure_ascii=False, default=float)
    texte = re.sub(r"\b(NaN|-?Infinity)\b", "null", texte)
    (OUT / "resultats.json").write_text(texte)
    # Dates de création erronées (années 2106, 4015…) : on s'arrête au dernier mois complet avant l'extraction
    mensuel = f[(f["mois"] >= "2015-01") & (f["mois"] < extraction.strftime("%Y-%m"))].fillna({"creations": 0, "cessations": 0})
    page = json.loads(texte) | {"flux_mensuels": mensuel.to_dict("records")}
    (DOCS / "donnees.json").write_text(re.sub(r"\b(NaN|-?Infinity)\b", "null", json.dumps(page, ensure_ascii=False, separators=(",", ":"), default=float)))
    print(json.dumps(meta))
    print(recent[["cohorte", "forme", "creees", "survie_1", "survie_3", "survie_5", "survie_10"]].tail(30).round(3).to_string())
    for forme in FORMES:
        print(forme, pd.DataFrame(sections[forme])[["section", "libelle", "creees", "survie_3"]].round(3).to_string())
        t = pd.DataFrame(territoires[forme])
        print(t.head(5).round(2).to_string(), t.tail(5).round(2).to_string())


if __name__ == "__main__":
    main()
