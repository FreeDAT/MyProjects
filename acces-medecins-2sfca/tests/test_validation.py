import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import acces  # noqa: E402
import apl  # noqa: E402
import routier  # noqa: E402
import validation  # noqa: E402


def test_e2sfca_paires_equivaut_a_la_version_distance():
    rng = np.random.default_rng(0)
    pop_xy, pop = rng.uniform(0, 80, (300, 2)), rng.integers(100, 5000, 300).astype(float)
    off_xy, off = rng.uniform(0, 80, (60, 2)), rng.integers(1, 5, 60).astype(float)
    i, j, d = acces.paires_proches(pop_xy, off_xy)
    assert np.allclose(acces.e2sfca_paires(i, j, acces.poids(d), pop, off), acces.e2sfca(pop_xy, pop, off_xy, off))


def test_poids_temps_par_paliers():
    assert routier.poids_temps(np.array([5, 10, 12, 15, 18, 20, 25])).tolist() == [1, 1, 0.66, 0.66, 0.33, 0.33, 0]


def test_commune_parente_des_arrondissements():
    s = pd.Series(["75112", "69381", "13208", "13001", "75056"])
    assert acces.commune_parente(s).tolist() == ["75056", "69123", "13055", "13001", "75056"]


def test_demande_standardisee_appliquee_aux_arrondissements():
    communes = pd.DataFrame({"code_commune": ["13201", "13001"], "population": [1000, 2000]})
    a = pd.DataFrame({"code_commune": ["13055", "13001"], "population_standardisee": [1100, 1800], "population_apl": [1000, 2000]})
    r = acces.ajouter_demande_standardisee(communes, a)
    assert r["population_standardisee"].tolist() == pytest.approx([1100, 1800])


def test_accord_parfait_si_meme_classement():
    m = pd.DataFrame({"apl": [1.0, 2.0, 3.0, 4.0], "nous": [2.0, 4.0, 6.0, 8.0], "population": [100, 100, 100, 100]})
    r = validation.accord_sous_dotation(m, "nous")
    assert r["part_population_sous_dotee_apl"] == 0.5 and r["rappel"] == 1 and r["precision"] == 1


def test_agregation_a_la_geographie_apl():
    c = pd.DataFrame({"code_commune": ["13201", "13202", "13001"], "nom": ["M1", "M2", "Aix"], "dep": "13",
                      "population": [100, 300, 200], "medecins_commune": [2, 1, 3], "acces_2sfca": [10.0, 6.0, 8.0]})
    r = validation.ramener_a_la_geographie_apl(c, pd.DataFrame({"code_commune": ["13055", "13001"]})).set_index("code_commune")
    assert r.at["13055", "acces_2sfca"] == pytest.approx(7.0) and r.at["13055", "population"] == 400


def test_lecture_apl_repere_les_colonnes(tmp_path):
    f = tmp_path / "apl.xlsx"
    with pd.ExcelWriter(f) as w:
        pd.DataFrame([["Accessibilité potentielle localisée 2022", None, None, None]]).to_excel(w, sheet_name="APL 2022", header=False, index=False)
        haut = pd.DataFrame([["Titre", None, None, None, None], [None] * 5,
                             ["Code commune INSEE", "Commune", "APL aux médecins généralistes", "APL aux médecins généralistes de moins de 65 ans",
                              "Population standardisée par la consommation de soins par tranche d'âge"],
                             ["1001", "L'Abergement", 2.1, 1.9, 812.0], ["13055", "Marseille", 4.2, 3.8, 900000.0]])
        haut.to_excel(w, sheet_name="APL 2023", header=False, index=False)
    d = apl.lire(f)
    assert d.attrs["annee"] == 2023 and d["code_commune"].tolist() == ["01001", "13055"]
    assert d["apl"].tolist() == [2.1, 4.2] and d["population_standardisee"].tolist() == [812.0, 900000.0]
