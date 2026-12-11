"""Entraînement du modèle de prix au m² (Bouches-du-Rhône), suivi des expériences avec MLflow.

- Données : DVF géolocalisées, ventes d'un seul logement
- Validation temporelle : entraînement sur une année, test sur l'année suivante (comme en production)
- Trois modèles Gradient Boosting : médiane (prix estimé) et quantiles 10 % et 90 % (fourchette)
- Tout est tracé dans MLflow : paramètres, métriques, modèle ; le modèle retenu est exporté dans model/

Usage : python training/train.py --annee-train 2024 --annee-test 2025
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import requests
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder

ROOT = Path(__file__).resolve().parents[1]
DATA, MODEL, OUT = ROOT / "data", ROOT / "model", ROOT / "outputs"
URL = "https://files.data.gouv.fr/geo-dvf/latest/csv/{annee}/departements/{dep}.csv.gz"
DEP = "13"
NUM = ["surface", "pieces", "surface_par_piece", "longitude", "latitude", "terrain", "mois"]
CAT = ["type_local", "code_commune"]
QUANTILES = {"bas": 0.1, "median": 0.5, "haut": 0.9}


def telecharger(annee: int) -> Path:
    DATA.mkdir(exist_ok=True)
    f = DATA / f"dvf_{DEP}_{annee}.csv.gz"
    if not f.exists():
        r = requests.get(URL.format(annee=annee, dep=DEP), timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    return f


def preparer(fichier: Path) -> pd.DataFrame:
    d = pd.read_csv(fichier, dtype={"code_commune": str, "id_mutation": str}, low_memory=False)
    d = d[d["nature_mutation"] == "Vente"]
    logement = d["type_local"].isin(["Appartement", "Maison"])
    n_log = logement.groupby(d["id_mutation"]).transform("sum")
    n_local = (d["type_local"] == "Local industriel. commercial ou assimilé").groupby(d["id_mutation"]).transform("sum")
    terrain = d.groupby("id_mutation")["surface_terrain"].transform("sum")
    v = d[logement & (n_log == 1) & (n_local == 0)].drop_duplicates("id_mutation").assign(terrain=terrain)
    v = v.dropna(subset=["valeur_fonciere", "surface_reelle_bati", "longitude", "latitude"])
    v = v.rename(columns={"surface_reelle_bati": "surface", "nombre_pieces_principales": "pieces"})
    v = v[v["surface"].between(9, 400)]
    v["prix_m2"] = v["valeur_fonciere"] / v["surface"]
    v = v[v["prix_m2"].between(500, 15000)]
    v["pieces"] = v["pieces"].clip(1, 8)
    v["surface_par_piece"] = v["surface"] / v["pieces"]
    v["terrain"] = v["terrain"].fillna(0).clip(0, 20000)
    v["mois"] = pd.to_datetime(v["date_mutation"]).dt.month
    return v[NUM + CAT + ["prix_m2", "date_mutation"]].reset_index(drop=True)


def pipeline(quantile: float) -> Pipeline:
    prep = ColumnTransformer([("num", "passthrough", NUM),
                              ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), CAT)])
    gb = HistGradientBoostingRegressor(loss="quantile", quantile=quantile, max_iter=500, learning_rate=0.05,
                                       max_leaf_nodes=63, categorical_features=[len(NUM), len(NUM) + 1], random_state=42)
    return Pipeline([("prep", prep), ("modele", gb)])


def reference(df: pd.DataFrame) -> dict:
    """Profil des données d'entraînement (bornes des déciles et part réelle de chaque classe),
    utilisé ensuite par le monitoring de dérive. Les parts réelles gèrent les valeurs répétées (terrain = 0)."""
    ref = {}
    for c in ["surface", "pieces", "longitude", "latitude", "terrain", "prix_m2"]:
        bords = np.unique(np.quantile(df[c], np.linspace(0, 1, 11)))
        interieurs = bords[1:-1]
        parts = np.bincount(np.searchsorted(interieurs, df[c].to_numpy(), side="right"), minlength=len(interieurs) + 1) / len(df)
        ref[c] = {"bords": interieurs.round(5).tolist(), "parts": parts.round(5).tolist(), "moyenne": float(df[c].mean())}
    ref["part_maisons"] = float((df["type_local"] == "Maison").mean())
    return ref


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--annee-train", type=int, default=2024)
    p.add_argument("--annee-test", type=int, default=2025)
    a = p.parse_args()
    import mlflow  # importé ici : le reste du module (préparation, modèles) s'utilise sans MLflow
    import mlflow.sklearn
    MODEL.mkdir(exist_ok=True); OUT.mkdir(exist_ok=True)
    train, test = preparer(telecharger(a.annee_train)), preparer(telecharger(a.annee_test))
    mlflow.set_tracking_uri(f"sqlite:///{ROOT / 'mlflow.db'}")
    mlflow.set_experiment("prix_m2_bouches_du_rhone")
    with mlflow.start_run(run_name=f"train_{a.annee_train}_test_{a.annee_test}") as run:
        mlflow.log_params({"departement": DEP, "annee_train": a.annee_train, "annee_test": a.annee_test,
                           "n_train": len(train), "n_test": len(test), "variables": ",".join(NUM + CAT)})
        modeles, preds = {}, {}
        for nom, q in QUANTILES.items():
            modeles[nom] = pipeline(q).fit(train[NUM + CAT], train["prix_m2"])
            preds[nom] = modeles[nom].predict(test[NUM + CAT])
        y = test["prix_m2"].to_numpy()
        metriques = {
            "mae_eur_m2": float(mean_absolute_error(y, preds["median"])),
            "mape": float(mean_absolute_percentage_error(y, preds["median"])),
            "r2": float(r2_score(y, preds["median"])),
            "couverture_intervalle_80": float(np.mean((y >= preds["bas"]) & (y <= preds["haut"]))),
            "largeur_intervalle_mediane_eur_m2": float(np.median(preds["haut"] - preds["bas"])),
            "mae_reference_mediane_commune": float(mean_absolute_error(
                y, test["code_commune"].map(train.groupby("code_commune")["prix_m2"].median()).fillna(train["prix_m2"].median()))),
        }
        mlflow.log_metrics(metriques)
        version = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
        joblib.dump(modeles, MODEL / "modeles.joblib")
        meta = {"version": version, "run_id": run.info.run_id, "entraine_sur": a.annee_train, "teste_sur": a.annee_test,
                "departement": DEP, "variables": NUM + CAT, "metriques": metriques, "communes": sorted(train["code_commune"].unique().tolist()),
                "reference": reference(train)}
        (MODEL / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
        mlflow.log_artifact(str(MODEL / "metadata.json"))
        # Modèle produit par ce script lui-même : sérialisation cloudpickle (le format skops refuse les arbres de HistGradientBoosting)
        mlflow.sklearn.log_model(modeles["median"], name="modele_median", serialization_format="cloudpickle")
    (OUT / "metriques.json").write_text(json.dumps({"version": version, **metriques, "n_train": len(train), "n_test": len(test)}, indent=2))
    print(json.dumps(metriques, indent=2))


if __name__ == "__main__":
    main()
