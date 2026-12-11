import json

import joblib
import numpy as np

import drift
import train
from conftest import ventes


def test_quantiles_ordonnes(dossier_modele, donnees):
    m = joblib.load(dossier_modele / "modeles.joblib")
    x = donnees[train.NUM + train.CAT]
    bas, med, haut = (m[k].predict(x) for k in ("bas", "median", "haut"))
    assert np.mean(bas <= med) > 0.95 and np.mean(med <= haut) > 0.95


def test_intervalle_couvre_environ_80_pourcent(dossier_modele):
    m = joblib.load(dossier_modele / "modeles.joblib")
    neuf = ventes(seed=1)
    x, y = neuf[train.NUM + train.CAT], neuf["prix_m2"].to_numpy()
    couverture = np.mean((y >= m["bas"].predict(x)) & (y <= m["haut"].predict(x)))
    assert 0.65 < couverture < 0.92


def test_psi_nul_sans_derive(donnees):
    ref = train.reference(donnees)
    assert drift.psi(ref["surface"], ventes(seed=2)["surface"].to_numpy()) < 0.05


def test_psi_detecte_une_derive(donnees):
    ref = train.reference(donnees)
    assert drift.psi(ref["surface"], ventes(seed=2, decalage_surface=0.4)["surface"].to_numpy()) > 0.2


def test_psi_gere_les_valeurs_repetees(donnees):
    """terrain vaut 0 pour 70 % des ventes : les déciles sont confondus, le PSI doit rester bas."""
    ref = train.reference(donnees)
    assert drift.psi(ref["terrain"], ventes(seed=3)["terrain"].to_numpy()) < 0.05


def test_rapport_declenche_une_alerte(dossier_modele):
    meta = json.loads((dossier_modele / "metadata.json").read_text())
    m = joblib.load(dossier_modele / "modeles.joblib")
    assert drift.rapport(ventes(seed=4), meta, m)["statut"] == "OK"
    r = drift.rapport(ventes(seed=4, decalage_surface=0.5), meta, m)
    assert r["statut"] == "ALERTE" and any("surface" in a for a in r["alertes"])
