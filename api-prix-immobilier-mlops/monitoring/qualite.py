"""Contrat de données : chaque lot de ventes entrant est contrôlé avant d'être utilisé (prédiction ou réentraînement).

Une ligne est invalide si une valeur manque ou sort de son domaine. Le lot est refusé si plus de 1 % des lignes
sont invalides : mieux vaut bloquer un flux cassé que réentraîner un modèle sur des données fausses.
"""
from __future__ import annotations

import pandas as pd

DOMAINES = {"surface": (9, 400), "pieces": (1, 8), "longitude": (4.2, 6.0), "latitude": (43.1, 43.95),
            "terrain": (0, 20000), "mois": (1, 12)}
TYPES = {"Appartement", "Maison"}
TAUX_MAX_INVALIDES = 0.01


def controler(lot: pd.DataFrame) -> dict:
    valide = lot["type_local"].isin(TYPES) & lot["code_commune"].astype(str).str.match(r"^13\d{3}$")
    motifs = {}
    for col, (bas, haut) in DOMAINES.items():
        ok = lot[col].between(bas, haut)
        motifs[col] = int((~ok).sum())
        valide &= ok
    taux = float(1 - valide.mean()) if len(lot) else 0.0
    return {"valide": valide, "taux_invalides": taux, "motifs": {k: v for k, v in motifs.items() if v},
            "lot_accepte": taux <= TAUX_MAX_INVALIDES}
