import pandas as pd

import calcul
import donnees


def test_classes_exclues():
    assert calcul.sauf([2]) == "1,3,4,5,6,7,9,17,18,64,65,66,67"
    assert "3" not in calcul.sauf([3, 4, 5]).split(",")


def test_spearman():
    assert calcul.spearman(pd.Series([1, 2, 3, 4]), pd.Series([10, 20, 30, 40])) == 1.0
    assert calcul.spearman(pd.Series([1, 2, 3, 4]), pd.Series([4, 3, 2, 1])) == -1.0


def test_dalles_et_noms_ign():
    d = donnees.dalles_de_la_zone()
    assert len(d) == 8 and d[0] == (892, 6245) and d[-1] == (893, 6248)
    assert donnees.nom_attendu("https://x/LHD_FXX_0892_6246_PTS_LAMB93_IGN69.copc.laz", 892, 6245)
    assert donnees.url_laz({"nom": "a", "url": "https://x/y.copc.laz?t=1"}) == "https://x/y.copc.laz?t=1"
