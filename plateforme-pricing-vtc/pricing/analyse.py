"""Synthèse pour le tableau de bord, à partir des marts gold publiés et des journaux de la plateforme.

Usage : python -m pricing.analyse
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .config import ROOT

EXP, OUT = ROOT / "data" / "exports", ROOT / "outputs"


def lire_json(nom: str) -> dict | None:
    f = OUT / nom
    return json.loads(f.read_text()) if f.exists() else None


def main() -> None:
    pz = pd.read_parquet(EXP / "prix_zone_heure.parquet")
    op = pd.read_parquet(EXP / "operateurs.parquet")
    dec = pd.read_parquet(EXP / "decomposition_prix.parquet")
    ch = pd.read_parquet(EXP / "courbe_heure.parquet")
    zo = pd.read_parquet(EXP / "zones.parquet").set_index("zone")
    pz["nom"] = pz["zone_depart"].map(zo["nom"])
    pz["arrondissement"] = pz["zone_depart"].map(zo["arrondissement"])

    tot = op.groupby("operateur").agg(courses=("courses", "sum"), ca=("ca_tarif_base", "sum"), chauffeurs=("remuneration_chauffeurs", "sum"),
                                       pourboires=("pourboires", "sum"), frais=("frais_et_taxes", "sum"))
    tot["part_chauffeur"] = tot["chauffeurs"] / tot["ca"]
    tot["part_marche"] = tot["courses"] / tot["courses"].sum()
    # relation entre demande et prix au sein d'une même zone (association, pas un effet causal)
    pz["log_prix"], pz["log_demande"] = np.log(pz["indice_prix"]), np.log(pz["indice_demande"])
    sens = float(pz[["log_prix", "log_demande"]].cov().iloc[0, 1] / pz["log_demande"].var())
    pic = pz[pz["courses"] >= 100].nlargest(15, "indice_prix")[["zone_depart", "nom", "arrondissement", "type_jour", "heure", "indice_prix", "indice_demande", "prix_mile_median", "courses"]]
    zones_cheres = (pz[pz["type_jour"] == "semaine"].groupby(["zone_depart", "nom", "arrondissement"])
                    .apply(lambda g: pd.Series({"prix_mile_median": (g["prix_mile_median"] * g["courses"]).sum() / g["courses"].sum(),
                                                "courses": g["courses"].sum()}), include_groups=False)
                    .reset_index().query("courses >= 2000"))
    resultat = {
        "mois": sorted(op["mois"].unique().tolist()),
        "courses": int(op["courses"].sum()),
        "operateurs": tot.reset_index().to_dict(orient="records"),
        "decomposition": dec.sort_values("mois").to_dict(orient="records"),
        "courbe_heure": ch.sort_values(["type_jour", "heure"]).to_dict(orient="records"),
        "elasticite_demande_prix": sens,
        "pics_tension": pic.to_dict(orient="records"),
        "zones_cheres": zones_cheres.nlargest(10, "prix_mile_median").to_dict(orient="records"),
        "zones_abordables": zones_cheres.nsmallest(10, "prix_mile_median").to_dict(orient="records"),
        "cellules_publiees": int(len(pz)), "zones_couvertes": int(pz["zone_depart"].nunique()),
        "plateforme": {"lakehouse": lire_json("journal_lakehouse.json"), "s3": lire_json("publication_s3.json"),
                       "kubernetes": lire_json("kubernetes.json"), "terraform": lire_json("terraform.json")},
    }
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "donnees.json").write_text(json.dumps(resultat, ensure_ascii=False, default=str, separators=(",", ":")))
    (OUT / "synthese.json").write_text(json.dumps({k: v for k, v in resultat.items() if k not in ("plateforme", "courbe_heure")},
                                                  ensure_ascii=False, indent=1, default=str))
    print(json.dumps({"courses": resultat["courses"], "mois": resultat["mois"], "elasticite": round(sens, 3),
                      "operateurs": tot[["part_marche", "part_chauffeur"]].round(3).to_dict()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
