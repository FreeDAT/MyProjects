"""Surveillance de la dérive : les données récentes ressemblent-elles encore à celles d'entraînement ?

- PSI (Population Stability Index) par variable, sur les déciles de référence enregistrés à l'entraînement
- Dérive de la cible (prix au m²) et dégradation de l'erreur mois par mois
- Alerte si un PSI dépasse 0,2 (dérive significative) ou si l'erreur augmente de plus de 15 %

Usage : python monitoring/drift.py --annee 2025
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))
from train import CAT, NUM, preparer, telecharger  # noqa: E402

SEUIL_PSI, SEUIL_DEGRADATION = 0.2, 0.15


def psi(reference: dict, valeurs: np.ndarray) -> float:
    """PSI = somme (observé - attendu) x ln(observé / attendu) sur les classes de référence.
    Repères usuels : < 0,1 stable ; 0,1-0,2 à surveiller ; > 0,2 dérive significative."""
    interieurs = np.asarray(reference["bords"])
    attendu = np.asarray(reference["parts"])
    observe = np.bincount(np.searchsorted(interieurs, valeurs, side="right"), minlength=len(attendu)) / len(valeurs)
    observe, attendu = np.clip(observe, 1e-4, None), np.clip(attendu, 1e-4, None)
    return float(np.sum((observe - attendu) * np.log(observe / attendu)))


def rapport(df: pd.DataFrame, meta: dict, modeles: dict) -> dict:
    ref = meta["reference"]
    psis = {c: round(psi(ref[c], df[c].to_numpy()), 4) for c in ["surface", "pieces", "longitude", "latitude", "terrain", "prix_m2"]}
    df = df.assign(pred=modeles["median"].predict(df[NUM + CAT]), mois_vente=pd.to_datetime(df["date_mutation"]).dt.to_period("M").astype(str))
    df["erreur"] = (df["pred"] - df["prix_m2"]).abs()
    par_mois = df.groupby("mois_vente").agg(ventes=("prix_m2", "size"), mae=("erreur", "mean"), prix_m2_median=("prix_m2", "median"))
    mae_ref = meta["metriques"]["mae_eur_m2"]
    alertes = [f"dérive de {c} (PSI {v})" for c, v in psis.items() if v > SEUIL_PSI]
    mae_recent = float(par_mois["mae"].tail(3).mean())
    if mae_recent > mae_ref * (1 + SEUIL_DEGRADATION):
        alertes.append(f"erreur des 3 derniers mois {mae_recent:.0f} €/m² contre {mae_ref:.0f} au test")
    return {"psi": psis, "seuil_psi": SEUIL_PSI, "part_maisons": round(float((df["type_local"] == "Maison").mean()), 3),
            "part_maisons_reference": round(ref["part_maisons"], 3), "mae_reference": round(mae_ref, 1),
            "mae_3_derniers_mois": round(mae_recent, 1), "par_mois": par_mois.round(1).reset_index().to_dict("records"),
            "alertes": alertes, "statut": "ALERTE" if alertes else "OK"}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--annee", type=int, default=2025)
    a = p.parse_args()
    meta = json.loads((ROOT / "model" / "metadata.json").read_text(encoding="utf-8"))
    modeles = joblib.load(ROOT / "model" / "modeles.joblib")
    r = rapport(preparer(telecharger(a.annee)), meta, modeles)
    (ROOT / "outputs").mkdir(exist_ok=True)
    (ROOT / "outputs" / "rapport_derive.json").write_text(json.dumps(r, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in r.items() if k != "par_mois"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
