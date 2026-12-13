import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import territoires as T  # noqa: E402


def vallee(n=60):
    # une vallée en V qui descend vers le sud, avec une cuvette de 1 m au milieu
    i, j = np.mgrid[0:n, 0:n].astype(float)
    z = 100 - 0.5 * i + 0.8 * np.abs(j - n // 2)
    z[28:32, 28:32] -= 3.0
    return z


def test_remplir_comble_la_cuvette_sans_toucher_au_reste():
    z = vallee()
    p = T.remplir(z, 0.0)
    assert (p >= z - 1e-9).all()
    assert p[30, 30] == pytest.approx(z[32, 30])                # la cuvette est comblée jusqu'au seuil de débordement, en aval
    assert p[5, 5] == pytest.approx(z[5, 5])                    # le versant est intact


def test_ecoulement_suit_le_fond_de_vallee():
    z = vallee()
    p = T.remplir(z, 1e-4)
    aval = T.directions_d8(p)
    ordre = np.argsort(-p.ravel(), kind="stable")
    acc = T.accumuler(ordre, aval, np.ones(z.size))
    acc = acc.reshape(z.shape)
    assert acc[-2, 30] == acc[-2].max()                         # en bas, l'eau est concentrée dans le talweg
    assert acc[-2, 30] > 0.5 * z.size / 60 * 30                 # qui draine une bonne partie de la grille
    lignes = T.reseau(acc.ravel(), aval, p, z.shape[1], 0.0, 300.0, 5.0, 200.0)
    assert lignes and max(l["acc"] for l in lignes) >= 200


def test_aucune_cellule_sans_exutoire():
    z = vallee() + np.random.default_rng(0).normal(0, 0.3, (60, 60))
    p = T.remplir(z, 1e-4)
    aval = T.directions_d8(p)
    ny, nx = p.shape
    interieur = np.zeros_like(p, bool)
    interieur[1:-1, 1:-1] = True
    assert (aval.reshape(ny, nx)[interieur] >= 0).all()         # toute cellule intérieure s'écoule quelque part


def test_plan_actions_probabilites():
    rng = np.random.default_rng(1)
    t = pd.DataFrame({"temperature": rng.normal(size=200), "ombre_15h": rng.uniform(size=200), "fragiles": rng.integers(0, 100, 200),
                      "aper_m2": np.where(rng.uniform(size=200) < 0.2, 3000.0, 0.0), "ruis_hab_axe": rng.integers(0, 50, 200),
                      "ruis_hab_cuvette": 0, "emprise": rng.uniform(size=200), "mineral": rng.uniform(size=200),
                      "old_non_conforme_m2": 0.0, "old_habitants": 0.0, "ind": 100.0})
    info, d = T.plan_actions(t, tirages=300)
    assert d["p_top10"].between(0, 1).all() and info["carreaux_top10"] == 20
    assert (d.loc[d["aper_m2"] == 0, "levier_parkings"] == 0).all()   # pas de levier « parkings » sans parking obligé
