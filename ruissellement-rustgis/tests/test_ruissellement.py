import pandas as pd

import calcul


def test_habitants_au_prorata_de_l_emprise():
    h = calcul.habitants_exposes(pd.Series([50.0, 0.0, 10.0]), pd.Series([200.0, 100.0, 0.0]), pd.Series([1000.0, 500.0, 80.0]))
    assert h.tolist() == [250.0, 0.0, 0.0]


def test_seuil_en_cellules():
    assert calcul.cellules_pour(20, 5) == 8000
    assert calcul.cellules_pour(100, 5) == 40000


def test_json_strict():
    assert calcul.sans_nan({"a": float("nan"), "b": [1.0]}) == {"a": None, "b": [1.0]}
