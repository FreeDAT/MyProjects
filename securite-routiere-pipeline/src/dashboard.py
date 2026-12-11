"""Génère le tableau de bord interactif docs/index.html (publiable avec GitHub Pages) à partir de la base SQLite.

Usage : python src/dashboard.py   (après python src/pipeline.py)
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

from departements import DEPARTEMENTS

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "accidents.sqlite"

REQUETE = """
WITH g AS (SELECT num_acc, MAX(CASE WHEN TRIM(grav) IN ('2','3') THEN 1 ELSE 0 END) AS grave,
                  SUM(CASE WHEN TRIM(grav) = '2' THEN 1 ELSE 0 END) AS tues,
                  MAX(CASE WHEN TRIM(catu) = '3' THEN 1 ELSE 0 END) AS pieton
           FROM usagers GROUP BY num_acc),
     v AS (SELECT num_acc,
                  MAX(CASE WHEN TRIM(catv) IN ('1','80') THEN 1 ELSE 0 END) AS velo,
                  MAX(CASE WHEN TRIM(catv) IN ('2','30','31','32','33','34','41','42','43','50','60') THEN 1 ELSE 0 END) AS deux_roues
           FROM vehicules GROUP BY num_acc)
SELECT TRIM(a.dep) AS dep, a.an, a.mois, a.jour, a.hrmn, TRIM(a.agg) AS agg, TRIM(a.lum) AS lum,
       g.grave, g.tues, g.pieton, v.velo, v.deux_roues
FROM accidents a JOIN g USING (num_acc) LEFT JOIN v USING (num_acc)
"""


def resume(d: pd.DataFrame) -> dict:
    heures = d.groupby("heure").agg(n=("grave", "size"), g=("grave", "mean")).reindex(range(24), fill_value=0)
    jours = d.groupby("jour_semaine")["grave"].size().reindex(range(7), fill_value=0)
    nuit = d["lum"].isin(["3", "4", "5"])
    part = lambda m: round(float(d.loc[m, "grave"].mean()), 3) if m.any() else None
    return {"accidents": int(len(d)), "graves": int(d["grave"].sum()), "tues": int(d["tues"].sum()),
            "part_graves": round(float(d["grave"].mean()), 3) if len(d) else 0,
            "heures_n": heures["n"].astype(int).tolist(), "heures_g": heures["g"].round(3).tolist(),
            "jours": jours.astype(int).tolist(),
            "contextes": {"En agglomération": part(d["agg"] == "2"), "Hors agglomération": part(d["agg"] == "1"),
                          "De jour": part(~nuit), "De nuit": part(nuit),
                          "Avec un piéton": part(d["pieton"] == 1), "Avec un vélo": part(d["velo"] == 1),
                          "Avec un deux-roues motorisé": part(d["deux_roues"] == 1)}}


def main() -> None:
    con = sqlite3.connect(DB)
    d = pd.read_sql(REQUETE, con)
    d["heure"] = d["hrmn"].str.extract(r"(\d{1,2})")[0].astype(int)
    d["jour_semaine"] = pd.to_datetime(dict(year=d["an"].astype(int), month=d["mois"].astype(int), day=d["jour"].astype(int))).dt.dayofweek
    payload = {"France": resume(d), "annee": int(d["an"].astype(int).max()),
               "departements": {code: {"nom": DEPARTEMENTS.get(code, code), **resume(g)} for code, g in d.groupby("dep")}}
    html = (ROOT / "src" / "dashboard_template.html").read_text(encoding="utf-8")
    sortie = ROOT / "docs" / "index.html"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(html.replace("/*__DONNEES__*/null", json.dumps(payload, ensure_ascii=False)), encoding="utf-8")
    print("Tableau de bord :", sortie)


if __name__ == "__main__":
    main()
