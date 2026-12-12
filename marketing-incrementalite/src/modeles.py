"""Modèles en validation croisée (2 plis) : chaque internaute reçoit des prévisions de modèles qui ne l'ont pas vu.

- probabilité de visite et d'achat avec publicité, μ1(x), et sans publicité, μ0(x) : deux modèles par résultat ;
  leur différence est l'effet individuel estimé de la publicité (« uplift », méthode des deux modèles) ;
- effet individuel par la méthode doublement robuste (« DR-learner ») : régression, sur les variables d'avant test, du
  résultat corrigé ψ = μ1 − μ0 + T (Y − μ1) / e − (1 − T) (Y − μ0) / (1 − e), elle aussi en validation croisée ;
- probabilité d'être dans le groupe publicité, e(x) : elle devrait valoir 85 % pour tout le monde si le tirage
  au sort était parfait ; elle sert à vérifier l'équilibre des groupes et à corriger l'estimation (doublement robuste).
"""
from __future__ import annotations

from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
VARIABLES = [f"f{i}" for i in range(12)]
GRAINE = 2026
PARAMS = {"objective": "binary", "learning_rate": 0.1, "num_leaves": 63, "min_child_samples": 1000, "feature_fraction": 0.9,
          "bagging_fraction": 0.8, "bagging_freq": 1, "verbose": -1, "seed": GRAINE, "num_threads": 0}
ARBRES = 200


def plis(n: int, k: int = 2, graine: int = GRAINE) -> np.ndarray:
    return np.random.default_rng(graine).integers(0, k, n).astype(np.int8)


def ajuster(X, y, arbres=ARBRES, params=PARAMS) -> lgb.Booster:
    return lgb.train(params, lgb.Dataset(X, y, free_raw_data=True), arbres)


def croiser(X: np.ndarray, t: np.ndarray, resultats: dict[str, np.ndarray], pli: np.ndarray, arbres: int = ARBRES) -> pd.DataFrame:
    out = {"pli": pli}
    for k in np.unique(pli):
        app, pred = pli != k, pli == k
        for nom, y in resultats.items():
            for groupe in (1, 0):
                sel = app & (t == groupe)
                m = ajuster(X[sel], y[sel], arbres)
                out.setdefault(f"mu{groupe}_{nom}", np.zeros(len(t), np.float32))[pred] = m.predict(X[pred])
        e = ajuster(X[app], t[app], arbres)
        out.setdefault("e", np.zeros(len(t), np.float32))[pred] = e.predict(X[pred])
    return pd.DataFrame(out)


PARAMS_DR = {"objective": "regression", "learning_rate": 0.05, "num_leaves": 15, "min_child_samples": 20_000, "verbose": -1,
             "seed": GRAINE, "num_threads": 0}


def pseudo_resultat(y, t, mu1, mu0, e) -> np.ndarray:
    e = np.clip(e, 0.01, 0.99)
    return mu1 - mu0 + t * (y - mu1) / e - (1 - t) * (y - mu0) / (1 - e)


def dr_learner(X: np.ndarray, psi: np.ndarray, pli: np.ndarray, arbres: int = 150) -> np.ndarray:
    tau = np.zeros(len(psi), np.float32)
    for k in np.unique(pli):
        m = lgb.train(PARAMS_DR, lgb.Dataset(X[pli != k], psi[pli != k]), arbres)
        tau[pli == k] = m.predict(X[pli == k])
    return tau


def main() -> None:
    df = pd.read_parquet(DATA / "criteo.parquet")
    X, t = df[VARIABLES].to_numpy(np.float32), df.treatment.to_numpy()
    resultats = {"visite": df.visit.to_numpy(), "achat": df.conversion.to_numpy()}
    fichier = DATA / "predictions.parquet"
    pred = pd.read_parquet(fichier) if fichier.exists() else croiser(X, t, resultats, plis(len(df)))
    for nom, y in resultats.items():
        psi = pseudo_resultat(y.astype(np.float64), t, pred[f"mu1_{nom}"].to_numpy(np.float64), pred[f"mu0_{nom}"].to_numpy(np.float64),
                              pred.e.to_numpy(np.float64))
        pred[f"tau_{nom}"] = dr_learner(X, psi, pred.pli.to_numpy())
    pred.to_parquet(fichier, index=False)
    print(pred.describe().T)


if __name__ == "__main__":
    main()
