import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import acces  # noqa: E402


def test_poids_par_bandes():
    assert acces.poids(np.array([0, 5, 7, 10, 15, 20, 25])).tolist() == [1, 1, 0.68, 0.68, 0.22, 0.22, 0]


def test_distance_projection():
    xy = acces.en_km([5.37, 5.37], [43.30, 43.39])          # 0,09° de latitude ≈ 10 km
    assert np.linalg.norm(xy[0] - xy[1]) == pytest.approx(10.0, rel=0.01)


def test_un_medecin_une_commune():
    a = acces.e2sfca(np.array([[0.0, 0.0]]), np.array([1000.0]), np.array([[1.0, 0.0]]), np.array([2.0]))
    assert a[0] == pytest.approx(20.0)                       # 2 médecins pour 1 000 habitants = 20 pour 10 000


def test_offre_partagee_entre_communes_proches():
    pop_xy = np.array([[0.0, 0.0], [3.0, 0.0], [50.0, 0.0]])
    a = acces.e2sfca(pop_xy, np.array([1000.0, 1000.0, 1000.0]), np.array([[0.0, 0.0]]), np.array([2.0]))
    assert a[0] == pytest.approx(a[1]) == pytest.approx(10.0)   # le village voisin partage le médecin
    assert a[2] == 0                                             # la commune à 50 km n'y a pas accès


def test_moyenne_ponderee_egale_densite_globale():
    rng = np.random.default_rng(0)
    pop_xy, pop = rng.uniform(0, 100, (400, 2)), rng.integers(100, 20000, 400).astype(float)
    offre_xy, offre = pop_xy[rng.choice(400, 120)] + rng.normal(0, 1, (120, 2)), rng.integers(1, 6, 120).astype(float)
    a = acces.e2sfca(pop_xy, pop, offre_xy, offre)
    assert np.average(a, weights=pop) == pytest.approx(offre.sum() / pop.sum() * 1e4, rel=1e-9)


def test_calculer_et_niveaux():
    communes = pd.DataFrame({"code_commune": ["01001", "01002", "01003"], "nom": ["A", "B", "C"], "dep": "01",
                             "population": [10000, 2000, 3000], "lon": [5.0, 5.03, 5.8], "lat": [45.0, 45.0, 45.0]})
    medecins = pd.DataFrame({"code_commune": ["01001"] * 9, "lon": 5.0, "lat": 45.0})
    c, r = acces.calculer(communes, medecins)
    assert r["densite_nationale"] == pytest.approx(6.0) and r["moyenne_ponderee_2sfca"] == pytest.approx(6.0)
    assert c.set_index("nom").loc["C", "niveau"] == "très sous-dotée"            # à ~60 km
    assert c.set_index("nom").loc["B", "medecins_commune"] == 0
    assert r["communes_sans_medecin_mais_bien_desservies"] == 1                  # B, à 2,4 km de A
    d = acces.par_departement(c)
    assert d.loc[0, "population"] == 15000 and d.loc[0, "part_tres_sous_dotee"] == pytest.approx(0.2)


def test_regroupement_conserve_le_nombre_de_medecins():
    m = pd.DataFrame({"lon": [5.0, 5.0001, 5.3], "lat": [45.0, 45.0001, 45.0]})
    g = acces.regrouper_offre(m)
    assert g["medecins"].sum() == 3 and len(g) == 2
