"""Données et modèle de test synthétiques : les tests tournent sans télécharger DVF."""
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "training"), str(ROOT / "monitoring"), str(ROOT)]
import train  # noqa: E402


def ventes(n=1500, seed=0, decalage_surface=0.0):
    rng = np.random.default_rng(seed)
    communes = np.array(["13201", "13208", "13001", "13055"])
    surface = rng.uniform(20, 160, n) * (1 + decalage_surface)
    pieces = np.clip((surface / 25).round(), 1, 8)
    maison = rng.random(n) < 0.3
    lon, lat = rng.uniform(5.3, 5.5, n), rng.uniform(43.2, 43.4, n)
    prix = 3000 + 1500 * (lon - 5.3) * 5 - 4 * surface + 400 * maison + rng.normal(0, 300, n)
    return pd.DataFrame({"surface": surface, "pieces": pieces, "surface_par_piece": surface / pieces, "longitude": lon,
                         "latitude": lat, "terrain": np.where(maison, rng.uniform(100, 800, n), 0), "mois": rng.integers(1, 13, n),
                         "type_local": np.where(maison, "Maison", "Appartement"), "code_commune": rng.choice(communes, n),
                         "prix_m2": prix, "date_mutation": pd.to_datetime("2025-01-01") + pd.to_timedelta(rng.integers(0, 365, n), "D")})


@pytest.fixture(scope="session")
def donnees():
    return ventes()


@pytest.fixture(scope="session")
def dossier_modele(tmp_path_factory, donnees):
    d = tmp_path_factory.mktemp("model")
    modeles = {k: train.pipeline(q).set_params(modele__max_iter=60).fit(donnees[train.NUM + train.CAT], donnees["prix_m2"])
               for k, q in train.QUANTILES.items()}
    joblib.dump(modeles, d / "modeles.joblib")
    meta = {"version": "test", "run_id": "test", "entraine_sur": 2024, "teste_sur": 2025, "departement": "13",
            "variables": train.NUM + train.CAT, "metriques": {"mae_eur_m2": 300.0}, "communes": ["13201", "13208", "13001", "13055"],
            "reference": train.reference(donnees)}
    (d / "metadata.json").write_text(json.dumps(meta))
    return d
