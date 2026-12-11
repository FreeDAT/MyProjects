"""Les prix à la pompe montent-ils plus vite qu'ils ne baissent ?

Pour le gazole et le SP95-E10, de 2023 à 2026 (après la fin des remises de l'État de 2022), on mesure la
transmission des variations de coût au prix médian des stations, séparément pour les hausses et les baisses :
- coût de référence : prix de gros du produit raffiné (port de New York), et le Brent en variante
- groupes de stations : toutes, isolées (aucune concurrente à moins de 3 km), très concurrencées (5 ou plus),
  autoroutes

Usage : python src/analyses.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from modele import demi_vie, hors_tva, surcout_asymetrie, transmission  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
COUT_PRODUIT = {"gazole": "gros_gazole", "sp95_e10": "gros_essence"}
LIBELLES = {"gazole": "Gazole", "sp95_e10": "SP95-E10", "toutes": "Toutes les stations", "isolees": "Stations isolées",
            "concurrence_forte": "Stations très concurrencées", "autoroute": "Autoroutes"}
K = 42
DEBUT = "2023-01-01"


def resume_cpf(res: dict) -> dict:
    cpf = res["cpf"]
    sig = cpf[cpf["ecart_bas"] > 0]["jour"]
    fin_h, fin_b = cpf["hausse"].iloc[-1], cpf["baisse"].iloc[-1]
    return {"transmission_finale_hausse": float(fin_h), "transmission_finale_baisse": float(fin_b),
            "demi_vie_hausse_jours": demi_vie(cpf["hausse"]), "demi_vie_baisse_jours": demi_vie(cpf["baisse"]),
            "transmission_hausse_7j": float(cpf.loc[7, "hausse"]), "transmission_baisse_7j": float(cpf.loc[7, "baisse"]),
            "ecart_max": float(cpf["ecart"].max()), "jour_ecart_max": int(cpf["ecart"].idxmax()),
            "jours_asymetrie_significative": [int(sig.min()), int(sig.max())] if len(sig) else None,
            "r2": res["r2"], "n_jours": res["n"]}


def main() -> None:
    prix = pd.read_csv(DATA / "prix_journaliers.csv.gz", parse_dates=["date"])
    couts = pd.read_csv(DATA / "couts.csv", parse_dates=["date"]).set_index("date")
    prix = prix[prix["date"] >= DEBUT]
    res, courbes, series = {"periode": [str(prix["date"].min().date()), str(prix["date"].max().date())], "modeles": []}, {}, {}
    for (groupe, carb), g in prix.groupby(["groupe", "carburant"]):
        p = hors_tva(g.set_index("date")["prix_median"])
        for nom_cout in (COUT_PRODUIT[carb], "brent"):
            if nom_cout not in couts or (groupe != "toutes" and nom_cout == "brent"):
                continue
            r = transmission(p, couts[nom_cout], k=K)
            ligne = {"carburant": carb, "groupe": groupe, "cout": nom_cout, "stations_medianes": int(g["stations"].median())} | resume_cpf(r)
            if groupe == "toutes":
                s = surcout_asymetrie(p, couts[nom_cout], r) * 1.2          # retour au prix TTC
                ligne["surcout_moyen_c_par_litre_ttc"] = float(s.mean())
                ligne["surcout_max_c_par_litre_ttc"] = float(s.max())
            res["modeles"].append(ligne)
            courbes[f"{carb}|{groupe}|{nom_cout}"] = r["cpf"][["jour", "hausse", "hausse_bas", "hausse_haut", "baisse",
                                                               "baisse_bas", "baisse_haut", "ecart", "ecart_bas", "ecart_haut"]].round(4).to_dict("list")
            print(ligne)
        if groupe == "toutes":
            c = couts[COUT_PRODUIT[carb]] if COUT_PRODUIT[carb] in couts else couts["brent"]
            m = pd.concat({"prix_ht": p, "cout": c}, axis=1).dropna()
            m["marge_brute"] = m["prix_ht"] - m["cout"]
            hebdo = m.resample("W").mean().round(2)
            series[carb] = {"semaine": hebdo.index.strftime("%Y-%m-%d").tolist(), **{k: hebdo[k].tolist() for k in hebdo}}
    OUT.mkdir(exist_ok=True); DOCS.mkdir(exist_ok=True)
    pd.DataFrame(res["modeles"]).to_csv(OUT / "transmission.csv", index=False)
    (OUT / "resultats.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    (DOCS / "donnees.json").write_text(json.dumps({"resultats": res, "courbes": courbes, "series": series, "libelles": LIBELLES},
                                                  ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
