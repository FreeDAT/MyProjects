import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import donnees as D   # noqa: E402
import faux           # noqa: E402
import marche as M    # noqa: E402


def test_lecture_du_format_francais():
    txt = "ATC5;l_atc5;nbc;REM;BSE;BOITES\nN02BE01;PARACÉTAMOL;1.234.567;1.000.000,50;2,00;3.000.000\n".encode("latin-1")
    d = D.lire_csv(txt)
    assert d.loc[0, "nbc"] == 1_234_567 and d.loc[0, "REM"] == pytest.approx(1_000_000.5) and d.loc[0, "l_atc5"] == "PARACÉTAMOL"


def test_decomposition_prix_volume():
    s, _, _ = faux.jeu()
    s["ATC1"], s["ATC2"] = s.ATC5.str[0], s.ATC5.str[:3]
    pv = M.prix_volume(s, 2019, 2025)
    assert pv["rem_debut"] + pv["volume"] + pv["prix"] + pv["entrees"] + pv["sorties"] == pytest.approx(pv["rem_fin"], rel=1e-9)
    assert pv["substances_entrees"] == 1 and pv["entrees"] > 0   # le sémaglutide apparaît en 2020
    assert pv["prix"] < 0                                       # baisse de prix de l'adalimumab


def test_croissance_et_projection():
    assert M.croissance_annuelle(100, 121, 2) == pytest.approx(0.1)
    p = M.projeter(pd.Series({2021: 100.0, 2022: 110.0, 2023: 121.0, 2024: 133.1}))
    assert p["annee"] == 2025 and p["valeur"] == pytest.approx(146.41, rel=1e-3) and p["bas"] < p["valeur"] < p["haut"]


def test_liens_de_telechargement(monkeypatch):
    page = '<a href="./download_file.php?token=abc&amp;file=Open_MEDIC_Bases_Complementaires/2024_ATC5/NB_2024_atc5.CSV.gz">x</a>'
    monkeypatch.setattr(D, "obtenir", lambda url: type("R", (), {"text": page})())
    assert D.liens(2024, "ATC5") == {"NB_2024_atc5.CSV.gz": D.BASE + "download_file.php?token=abc&file=Open_MEDIC_Bases_Complementaires/2024_ATC5/NB_2024_atc5.CSV.gz"}


def test_harmonisation_des_codes_atc():
    s = pd.DataFrame({"ATC5": ["A10BX07", "A10BJ02", "A10BJ02", "N02BE01"], "l_atc5": ["LIRAGLUTIDE", "Liraglutide", "LIRAGLUTIDE", "PARACÉTAMOL"],
                      "nbc": [1, 2, 3, 4], "REM": [10.0, 20.0, 30.0, 40.0], "BSE": [1.0] * 4, "BOITES": [1, 1, 1, 1], "annee": [2019, 2020, 2021, 2021]})
    h, ch = M.harmoniser(s)
    assert set(h.ATC5) == {"A10BJ02", "N02BE01"} and h[h.ATC5 == "A10BJ02"].set_index("annee").REM.to_dict() == {2019: 10.0, 2020: 20.0, 2021: 30.0}
    assert ch == [{"ancien": "A10BX07", "nouveau": "A10BJ02", "nom": "Liraglutide"}]


def test_entetes_en_majuscules():
    txt = "ATC5;L_ATC5;NBC;REM;BSE;BOITES\nA01AA01;SODIUM FLUORURE;7042;8.735,78;26.031,27;20113\n".encode("latin-1")
    d = D.lire_csv(txt)
    assert list(d.columns) == ["ATC5", "l_atc5", "nbc", "REM", "BSE", "BOITES"] and d.REM[0] == pytest.approx(8735.78)


def test_deux_codes_la_meme_annee_restent_distincts():
    s = pd.DataFrame({"ATC5": ["A07EA02", "H02AB09", "A07EA02", "H02AB09"], "l_atc5": ["HYDROCORTISONE"] * 4,
                      "nbc": [1] * 4, "REM": [1.0, 2.0, 3.0, 4.0], "BSE": [1.0] * 4, "BOITES": [1] * 4, "annee": [2020, 2020, 2021, 2021]})
    h, ch = M.harmoniser(s)
    assert set(h.ATC5) == {"A07EA02", "H02AB09"} and ch == []


def test_annee_de_bascule_commune():
    # osimertinib : L01XE35 jusqu'en 2022, L01EB04 à partir de 2022, les deux codes la même année de bascule
    s = pd.DataFrame({"ATC5": ["L01XE35", "L01XE35", "L01EB04", "L01EB04"], "l_atc5": ["OSIMERTINIB"] * 4,
                      "nbc": [1] * 4, "REM": [10.0, 4.0, 8.0, 15.0], "BSE": [1.0] * 4, "BOITES": [1] * 4, "annee": [2021, 2022, 2022, 2023]})
    h, ch = M.harmoniser(s)
    assert set(h.ATC5) == {"L01EB04"} and h.set_index("annee").REM.to_dict() == {2021: 10.0, 2022: 12.0, 2023: 15.0}
    assert ch[0]["ancien"] == "L01XE35"


def test_json_sans_nan():
    import math
    assert M.propre({"a": [1.0, float("nan")], "b": {"c": math.inf}}) == {"a": [1.0, None], "b": {"c": None}}
