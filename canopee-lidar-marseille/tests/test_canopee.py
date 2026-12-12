import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import canopee as C  # noqa: E402


def test_plan_respecte_la_capacite_et_l_ordre():
    d = pd.DataFrame({"libre_m2": [4000.0, 40_000, 400], "valides": [40_000.0] * 3, "vulnerables": [100.0, 10, 50], "ind": [500.0, 100, 200]})
    r = C.planter(d, np.array([2, 0, 1]), beta_10pt=-0.5, arbres=15, couronne_m2=40, part_plantable=0.10)
    # capacités : 10, 100, 1 arbres ; ordre 2 puis 0 puis 1
    assert r["arbres"].tolist() == [10, 4, 1] and r["arbres_plantes"] == 15
    # 10 arbres de 40 m² sur 40 000 m² = 1 point de canopée, soit 0,05 °C avec -0,5 °C par 10 points
    assert r["vulnerables_degres"] == pytest.approx(100 * 0.05 + 10 * 0.02 + 50 * 0.005)


def test_indice_entre_0_et_1_et_poids():
    d = pd.DataFrame({"temperature": [1.0, 3.0, 2.0], "canopee": [0.3, 0.1, 0.2], "vulnerables": [10.0, 30, 20], "surface_ha": [4.0] * 3,
                      "pauvrete": [0.1, 0.3, 0.2]})
    s = C.indice(C.rangs(d))
    assert s.idxmax() == 1 and s.idxmin() == 0 and s.between(0, 1).all()
    assert C.indice(C.rangs(d), {"chaleur": 1.0}).tolist() == pytest.approx(d.temperature.rank(pct=True).tolist())


def test_deciles_partagent_les_habitants():
    rng = np.random.default_rng(0)
    n = 500
    d = pd.DataFrame({"ind": rng.uniform(10, 500, n), "niveau_vie": rng.uniform(10_000, 40_000, n), "canopee": rng.uniform(0, 0.5, n),
                      "temperature": rng.normal(0, 1, n), "vulnerables": 10.0, "libre": 0.2})
    d["arbre"] = d.canopee * 40_000
    dec = C.deciles_niveau_vie(d)
    hab = [x["habitants"] for x in dec]
    assert len(dec) == 10 and max(hab) / min(hab) < 1.6 and dec[0]["niveau_vie"] < dec[-1]["niveau_vie"]


def test_json_propre():
    assert C.propre({"a": [np.float64("nan"), np.int64(2)], "b": np.inf}) == {"a": [None, 2], "b": None}


def test_sensibilite_bornee():
    rng = np.random.default_rng(1)
    n = 60
    d = pd.DataFrame({"libre_m2": rng.uniform(2000, 20000, n), "valides": 40_000.0, "vulnerables": rng.uniform(5, 200, n), "ind": rng.uniform(50, 900, n),
                      "temperature": rng.normal(2, 1, n), "canopee": rng.uniform(0, 0.5, n), "surface_ha": 4.0, "pauvrete": rng.uniform(0, 0.5, n)})
    s = C.sensibilite(d, C.rangs(d), -0.7, tirages=20)
    assert 0 < s["carreaux_communs_p10"] <= s["carreaux_communs_mediane"] <= 1 and s["gain_relatif_mediane"] > 0
