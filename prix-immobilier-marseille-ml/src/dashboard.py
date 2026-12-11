"""Génère le tableau de bord interactif docs/index.html (publiable avec GitHub Pages).

Le modèle Random Forest est entraîné sur toutes les ventes nettoyées, puis ses estimations sont
pré-calculées pour chaque arrondissement, surface et nombre de pièces, au centre de gravité des
ventes de l'arrondissement. La page HTML est autonome (sans dépendance externe).

Usage : python src/dashboard.py --fichier data/dvf_13_2024.csv.gz
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import cross_val_predict, KFold

from pipeline import CAT, COLS, NUM, enrichir, modeles, nettoyer

ROOT = Path(__file__).resolve().parents[1]
SURFACES = list(range(15, 151, 5))
PIECES = [1, 2, 3, 4, 5]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--fichier", type=Path, default=ROOT / "data" / "dvf_13_2024.csv.gz")
    args = p.parse_args()
    df = enrichir(nettoyer(pd.read_csv(args.fichier, usecols=COLS, low_memory=False))[0])
    X, y = df[NUM + CAT], df["prix_m2"]

    # Erreur réelle par arrondissement, mesurée hors échantillon (validation croisée)
    pred_cv = cross_val_predict(modeles()["Random Forest"], X, y, cv=KFold(5, shuffle=True, random_state=42))
    df["erreur_abs"] = np.abs(pred_cv - y)
    modele = modeles()["Random Forest"].fit(X, y)

    arr = {}
    for a, g in df.groupby("arrondissement"):
        centre = g[["latitude", "longitude", "km_vieux_port"]].median()
        grille = pd.DataFrame([(s, n) for s in SURFACES for n in PIECES], columns=["surface_reelle_bati", "pieces"])
        grille = grille.assign(surface_par_piece=grille["surface_reelle_bati"] / grille["pieces"],
                               latitude=centre["latitude"], longitude=centre["longitude"], km_vieux_port=centre["km_vieux_port"],
                               mois_depuis_debut=df["mois_depuis_debut"].max(), arrondissement=a)
        estim = modele.predict(grille[NUM + CAT]).reshape(len(SURFACES), len(PIECES))
        hist, bords = np.histogram(g["prix_m2"], bins=np.arange(0, 9001, 500))
        arr[a] = {"ventes": int(len(g)), "median": round(float(g["prix_m2"].median())),
                  "q1": round(float(g["prix_m2"].quantile(0.25))), "q3": round(float(g["prix_m2"].quantile(0.75))),
                  "surface_mediane": round(float(g["surface_reelle_bati"].median())),
                  "mae": round(float(g["erreur_abs"].mean())), "estimations": np.round(estim).astype(int).tolist(),
                  "histogramme": hist.tolist()}
    payload = {"surfaces": SURFACES, "pieces": PIECES, "arrondissements": arr, "bords": list(range(0, 9001, 500)),
               "ventes": int(len(df)), "mediane_ville": round(float(df["prix_m2"].median())),
               "annees": sorted(pd.to_datetime(df["date_mutation"]).dt.year.unique().tolist())}
    html = (ROOT / "src" / "dashboard_template.html").read_text(encoding="utf-8")
    sortie = ROOT / "docs" / "index.html"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(html.replace("/*__DONNEES__*/null", json.dumps(payload, ensure_ascii=False)), encoding="utf-8")
    print("Tableau de bord :", sortie)


if __name__ == "__main__":
    main()
