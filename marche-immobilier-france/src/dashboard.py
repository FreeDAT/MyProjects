"""Génère le tableau de bord interactif docs/index.html à partir de la base SQLite et des indicateurs.

Usage : python src/dashboard.py   (après src/ingestion.py et src/indicateurs.py)
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

from indicateurs import DB, OUT, charger

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    df = charger(sqlite3.connect(DB))
    annees = sorted(df["annee"].unique().tolist())

    def resume(d: pd.DataFrame) -> dict:
        a = d.groupby("annee").agg(ventes=("valeur", "size"), montant=("valeur", "sum"))
        p = d.groupby(["annee", "type"])["prix_m2"].median().unstack("type")
        t = d.groupby(["annee", "trimestre"]).size()
        return {"ventes": [int(a["ventes"].get(x, 0)) for x in annees],
                "montant": [round(float(a["montant"].get(x, 0)) / 1e6, 1) for x in annees],
                "prix_appart": [None if pd.isna(p.get("Appartement", pd.Series()).get(x)) else round(float(p["Appartement"][x])) for x in annees],
                "prix_maison": [None if pd.isna(p.get("Maison", pd.Series()).get(x)) else round(float(p["Maison"][x])) for x in annees],
                "trimestres": [int(t.get((x, q), 0)) for x in annees for q in (1, 2, 3, 4)]}

    depts = {}
    for code, d in df.groupby("dep"):
        depts[code] = resume(d)
    com = pd.read_csv(OUT / "communes.csv", dtype={"code_commune": str, "dep": str})
    p0, p1 = annees[0], annees[-1]
    communes = [[r["commune"], r["dep"], round(r["lon"], 3), round(r["lat"], 3), int(r[f"ventes_{p1}"]),
                 round(r[f"prix_m2_{p1}"]), round(r["evol_prix"], 3)] for _, r in com.iterrows()]
    payload = {"annees": annees, "france": resume(df), "departements": depts, "communes": communes,
               "noms": json.loads((ROOT / "src" / "departements.json").read_text(encoding="utf-8"))}
    html = (ROOT / "src" / "dashboard_template.html").read_text(encoding="utf-8")
    (ROOT / "docs").mkdir(exist_ok=True)
    sortie = ROOT / "docs" / "index.html"
    sortie.write_text(html.replace("/*__DONNEES__*/null", json.dumps(payload, ensure_ascii=False)), encoding="utf-8")
    print("Tableau de bord :", sortie, f"({sortie.stat().st_size / 1e6:.1f} Mo)")


if __name__ == "__main__":
    main()
