"""Prédiction du prix au m² des appartements à Marseille à partir des données DVF.

Étapes : téléchargement, nettoyage, ingénierie de variables, comparaison de modèles
scikit-learn en validation croisée, évaluation sur un jeu de test tenu à l'écart,
puis graphiques et rapport de résultats dans outputs/.

Usage :
    python src/pipeline.py                  # télécharge DVF (Bouches-du-Rhône) 2021-2024
    python src/pipeline.py --annees 2023 2024
    python src/pipeline.py --fichier data/dvf_13.csv.gz   # fichier déjà téléchargé
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error, r2_score
from sklearn.model_selection import KFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "outputs"
URL = "https://files.data.gouv.fr/geo-dvf/latest/csv/{annee}/departements/13.csv.gz"
VIEUX_PORT = (43.2951, 5.3740)  # lat, lon
COLS = ["id_mutation", "date_mutation", "nature_mutation", "valeur_fonciere", "code_commune",
        "nom_commune", "type_local", "surface_reelle_bati", "nombre_pieces_principales",
        "longitude", "latitude"]


def telecharger(annees: list[int]) -> pd.DataFrame:
    DATA.mkdir(exist_ok=True)
    frames = []
    for annee in annees:
        cible = DATA / f"dvf_13_{annee}.csv.gz"
        if not cible.exists():
            print(f"Téléchargement DVF {annee}…")
            r = requests.get(URL.format(annee=annee), timeout=120)
            r.raise_for_status()
            cible.write_bytes(r.content)
        frames.append(pd.read_csv(cible, usecols=COLS, low_memory=False))
    return pd.concat(frames, ignore_index=True)


def nettoyer(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Garde les ventes d'un seul appartement à Marseille et retire les valeurs aberrantes."""
    journal = {"lignes_brutes": len(df)}
    df = df[df["nom_commune"].str.startswith("Marseille", na=False)]
    df = df[df["nature_mutation"] == "Vente"]
    # Une mutation peut regrouper plusieurs lots : on garde les ventes d'un seul logement,
    # avec ou sans dépendances (cave, parking), dont le prix porte alors sur le logement.
    n_locaux = df.groupby("id_mutation")["type_local"].transform(lambda s: s.isin(["Appartement", "Maison", "Local industriel. commercial ou assimilé"]).sum())
    df = df[(n_locaux == 1) & (df["type_local"] == "Appartement")].copy()
    journal["ventes_appartement_unique"] = len(df)

    df = df.dropna(subset=["valeur_fonciere", "surface_reelle_bati", "latitude", "longitude"])
    df = df[df["surface_reelle_bati"].between(9, 300)]
    df["prix_m2"] = df["valeur_fonciere"] / df["surface_reelle_bati"]
    bas, haut = df["prix_m2"].quantile([0.01, 0.99])
    df = df[df["prix_m2"].between(bas, haut)]
    journal["apres_valeurs_aberrantes"] = len(df)
    journal["bornes_prix_m2"] = [round(bas), round(haut)]
    return df, journal


def enrichir(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    date = pd.to_datetime(df["date_mutation"])
    df["mois_depuis_debut"] = (date.dt.year - date.dt.year.min()) * 12 + date.dt.month
    df["arrondissement"] = df["nom_commune"].str.extract(r"(\d+)")[0].fillna("NA")
    lat0, lon0 = np.radians(VIEUX_PORT)
    lat, lon = np.radians(df["latitude"]), np.radians(df["longitude"])
    a = np.sin((lat - lat0) / 2) ** 2 + np.cos(lat0) * np.cos(lat) * np.sin((lon - lon0) / 2) ** 2
    df["km_vieux_port"] = 6371 * 2 * np.arcsin(np.sqrt(a))
    df["pieces"] = df["nombre_pieces_principales"].clip(upper=6).fillna(df["nombre_pieces_principales"].median())
    df["surface_par_piece"] = df["surface_reelle_bati"] / df["pieces"].replace(0, 1)
    return df


NUM = ["surface_reelle_bati", "pieces", "surface_par_piece", "km_vieux_port", "latitude", "longitude", "mois_depuis_debut"]
CAT = ["arrondissement"]


def modeles() -> dict[str, Pipeline]:
    prep_lin = ColumnTransformer([("num", StandardScaler(), NUM), ("cat", OneHotEncoder(handle_unknown="ignore"), CAT)])
    prep_arbres = ColumnTransformer([("num", "passthrough", NUM), ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CAT)])
    return {
        "Référence (médiane)": Pipeline([("prep", prep_lin), ("m", DummyRegressor(strategy="median"))]),
        "Ridge": Pipeline([("prep", prep_lin), ("m", RidgeCV(alphas=np.logspace(-2, 3, 20)))]),
        "Random Forest": Pipeline([("prep", prep_arbres), ("m", RandomForestRegressor(n_estimators=300, min_samples_leaf=3, n_jobs=-1, random_state=42))]),
        "Gradient Boosting": Pipeline([("prep", prep_arbres), ("m", HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, random_state=42))]),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--annees", nargs="+", type=int, default=[2024])
    p.add_argument("--fichier", type=Path, help="fichier DVF déjà téléchargé (csv ou csv.gz)")
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)

    brut = pd.read_csv(args.fichier, usecols=COLS, low_memory=False) if args.fichier else telecharger(args.annees)
    df, journal = nettoyer(brut)
    df = enrichir(df)
    X, y = df[NUM + CAT], df["prix_m2"]
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    cv = KFold(5, shuffle=True, random_state=42)
    resultats = {}
    for nom, modele in modeles().items():
        s = cross_validate(modele, X_train, y_train, cv=cv, scoring=["neg_mean_absolute_error", "r2"], n_jobs=1)
        resultats[nom] = {"MAE_cv": float(-s["test_neg_mean_absolute_error"].mean()), "R2_cv": float(s["test_r2"].mean())}
        print(f"{nom:22s} MAE {resultats[nom]['MAE_cv']:7.0f} €/m²  R² {resultats[nom]['R2_cv']:.3f}")

    meilleur = min((n for n in resultats if n != "Référence (médiane)"), key=lambda n: resultats[n]["MAE_cv"])
    modele = modeles()[meilleur].fit(X_train, y_train)
    pred = modele.predict(X_test)
    test = {"modele": meilleur, "MAE": float(mean_absolute_error(y_test, pred)),
            "MAPE": float(mean_absolute_percentage_error(y_test, pred)), "R2": float(r2_score(y_test, pred))}

    imp = permutation_importance(modele, X_test, y_test, n_repeats=5, random_state=42, scoring="neg_mean_absolute_error")
    importances = pd.Series(imp.importances_mean, index=X_test.columns).sort_values()

    # Graphiques
    fig, ax = plt.subplots(1, 2, figsize=(13, 5))
    ax[0].scatter(y_test, pred, s=4, alpha=0.3)
    lim = [y_test.min(), y_test.max()]
    ax[0].plot(lim, lim, color="black", lw=1)
    ax[0].set(xlabel="Prix réel (€/m²)", ylabel="Prix prédit (€/m²)", title=f"{meilleur} : réel vs prédit (test)")
    importances.plot.barh(ax=ax[1], color="#243B6B")
    ax[1].set(title="Importance des variables (permutation)", xlabel="Hausse de l'erreur absolue (€/m²)")
    fig.tight_layout(); fig.savefig(OUT / "modele.png", dpi=150)

    med = df.groupby("arrondissement")["prix_m2"].median().sort_values()
    fig, ax = plt.subplots(figsize=(8, 6))
    med.plot.barh(ax=ax, color="#0F766E")
    ax.set(title="Prix médian au m² par arrondissement", xlabel="€/m²", ylabel="Arrondissement")
    fig.tight_layout(); fig.savefig(OUT / "prix_par_arrondissement.png", dpi=150)

    fig, ax = plt.subplots(figsize=(7, 7))
    sc = ax.scatter(df["longitude"], df["latitude"], c=df["prix_m2"], s=2, cmap="viridis", vmax=df["prix_m2"].quantile(0.95))
    fig.colorbar(sc, label="€/m²"); ax.set(title="Ventes d'appartements à Marseille", xlabel="Longitude", ylabel="Latitude")
    ax.set_aspect(1 / np.cos(np.radians(43.3)))
    fig.tight_layout(); fig.savefig(OUT / "carte_prix.png", dpi=150)

    rapport = {"nettoyage": journal, "validation_croisee": resultats, "test": test,
               "importances": importances.sort_values(ascending=False).round(1).to_dict()}
    (OUT / "resultats.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=2))
    print(json.dumps(test, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
