"""Génère le simulateur interactif docs/index.html (valeur d'un logement selon son étiquette DPE).

Usage : python src/dashboard.py   (après src/valeur_verte.py)
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


def main() -> None:
    eti = pd.read_csv(OUT / "effet_etiquettes.csv", index_col=0)
    cles = json.loads((OUT / "indicateurs.json").read_text(encoding="utf-8"))
    m = pd.read_csv(OUT / "ventes_appariees.csv.gz")
    m = m[m["etiquette_dpe"] == "D"]   # prix de référence : logements classés D
    g = m.groupby(["nom_commune", "type_local"]).agg(ventes=("prix_m2", "size"), prix=("prix_m2", "median")).reset_index()
    g = g[g["ventes"] >= 15]
    communes = {}
    for _, r in g.iterrows():
        communes.setdefault(r["nom_commune"], {})[r["type_local"]] = {"prix": round(r["prix"]), "ventes": int(r["ventes"])}
    payload = {"effets": {e: {"effet": round(float(r.effet_prix), 4), "bas": round(float(r.ic_bas), 4), "haut": round(float(r.ic_haut), 4)}
                          for e, r in eti.iterrows()},
               "communes": communes, "repartition": cles["repartition_parc"], "ventes": cles["ventes_appariees"],
               "logements": cles["logements_diagnostiques"]}
    html = (ROOT / "src" / "dashboard_template.html").read_text(encoding="utf-8")
    (ROOT / "docs").mkdir(exist_ok=True)
    sortie = ROOT / "docs" / "index.html"
    sortie.write_text(html.replace("/*__DONNEES__*/null", json.dumps(payload, ensure_ascii=False)), encoding="utf-8")
    print("Tableau de bord :", sortie, len(communes), "communes")


if __name__ == "__main__":
    main()
