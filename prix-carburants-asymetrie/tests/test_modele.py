import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import modele  # noqa: E402


def simuler(asymetrique: bool, n: int = 1400, seed: int = 0):
    """Prix qui répercute 100 % des hausses en 3 jours, et les baisses en 3 jours (symétrique) ou 15 jours."""
    rng = np.random.default_rng(seed)
    dc = rng.normal(0, 0.8, n)
    noyau_h = np.r_[0.5, 0.3, 0.2]
    noyau_b = np.full(15, 1 / 15) if asymetrique else noyau_h
    dp = np.convolve(np.maximum(dc, 0), noyau_h)[:n] + np.convolve(np.minimum(dc, 0), noyau_b)[:n] + rng.normal(0, 0.2, n)
    jours = pd.date_range("2023-01-01", periods=n)
    return pd.Series(100 + np.cumsum(dp), index=jours), pd.Series(50 + np.cumsum(dc), index=jours)


def test_symetrie_non_rejetee():
    p, c = simuler(False)
    cpf = modele.transmission(p, c, k=20)["cpf"]
    assert cpf.loc[20, "hausse"] == pytest.approx(1, abs=0.1) and cpf.loc[20, "baisse"] == pytest.approx(1, abs=0.1)
    assert (cpf["ecart_bas"] <= 0.05).all()


def test_asymetrie_detectee_puis_resorbee():
    p, c = simuler(True)
    res = modele.transmission(p, c, k=20)
    cpf = res["cpf"]
    assert cpf.loc[3, "ecart_bas"] > 0                     # au 3e jour, les hausses sont bien plus transmises
    assert cpf.loc[20, "ecart"] == pytest.approx(0, abs=0.12)   # au bout de 20 jours, tout est transmis
    assert modele.demi_vie(cpf["hausse"], 1) == 0 and modele.demi_vie(cpf["baisse"], 1) >= 6
    assert modele.surcout_asymetrie(p, c, res).mean() > 0      # les baisses lentes coûtent aux automobilistes


def test_hors_tva():
    assert modele.hors_tva(pd.Series([1.8]))[0] == pytest.approx(150.0)


def test_lecture_archive_xml():
    pytest.importorskip("lxml")
    import io
    import zipfile
    import donnees
    xml = b"""<?xml version="1.0" encoding="ISO-8859-1"?><pdv_liste>
<pdv id="1000001" latitude="4620114" longitude="519791" cp="01000" pop="R"><adresse>Rue</adresse><ville>Bourg</ville>
<prix nom="Gazole" id="1" maj="2024-01-02T08:47:00" valeur="1.799"/><prix nom="E10" id="5" maj="2024-01-03 09:00:00" valeur="1829"/>
<prix nom="SP98" id="6" maj="2024-01-03T09:00:00" valeur="1.9"/></pdv>
<pdv id="1000002" latitude="4620200" longitude="519800" cp="01000" pop="A"><prix nom="Gazole" id="1" maj="2024-01-02T10:00:00" valeur="1.759"/></pdv>
</pdv_liste>"""
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("PrixCarburants_annuel_2024.xml", xml)
    p, s = donnees.lire_archive(tampon.getvalue())
    assert sorted(p["carburant"]) == ["gazole", "gazole", "sp95_e10"]
    assert p.loc[p["carburant"] == "sp95_e10", "valeur"].iloc[0] == pytest.approx(1.829)
    assert s.loc[s["station"] == "1000001", "lat"].iloc[0] == pytest.approx(46.20114)
    s["concurrentes_3km"] = s["station"].map(donnees.concurrence(s))
    assert s["concurrentes_3km"].tolist() == [1, 1]
    m = donnees.prix_quotidiens(p, pd.date_range("2024-01-01", "2024-01-12"))
    assert m["gazole"].loc["2024-01-05", "1000001"] == pytest.approx(1.799)
    assert np.isnan(m["gazole"].loc["2024-01-11", "1000001"])          # plus de 7 jours sans mise à jour
