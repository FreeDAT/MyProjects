import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import donnees as D  # noqa: E402


def carre(x0, y0, cote, trou=None):
    ext = [[x0, y0], [x0 + cote, y0], [x0 + cote, y0 + cote], [x0, y0 + cote], [x0, y0]]
    coords = [ext] + ([trou] if trou else [])
    return {"geometry": {"type": "Polygon", "coordinates": coords}, "properties": {"cleabs": f"B{x0}", "hauteur": 12.0}}


def test_rasterisation_et_trou():
    x0, y0 = 890_000, 6_245_000
    trou = [[x0 + 40, y0 + 40], [x0 + 60, y0 + 40], [x0 + 60, y0 + 60], [x0 + 40, y0 + 60], [x0 + 40, y0 + 40]]
    ident = D.rasteriser([carre(x0 + 10, y0 + 10, 80, trou), carre(x0 + 500, y0 + 500, 10)], x0, y0)
    assert ident.shape == (1000, 1000)
    assert abs((ident == 1).sum() - (80 * 80 - 20 * 20)) < 200
    assert abs((ident == 2).sum() - 100) < 30
    # le nord est en haut de l'image : le bâtiment 1, au sud-ouest, est dans les dernières lignes
    assert (ident[-100:, :100] == 1).any() and not (ident[:100, :100] == 1).any()


def test_classes_de_pixels():
    h = np.zeros((4, 4))
    h[0, :] = [10, 10, 5, 0.2]       # bâti, bâti, arbre, sol libre
    h[1, :] = [1.0, np.nan, 4, 0]    # végétation basse, sans valeur, arbre, sol libre
    ident = np.zeros((4, 4), int)
    ident[0, :2] = 1
    r = D.resumer(h, ident, np.zeros(16, np.int64))
    assert r.px.iloc[0] == 16 and r.valides.iloc[0] == 15 and r.bati.iloc[0] == 2 and r.arbre.iloc[0] == 2 and r.bas.iloc[0] == 1
    assert r.libre.iloc[0] == 10 and r.h_bati.iloc[0] == 20


def test_cle_de_carreau_dans_la_grille_insee():
    cle = D.cle_carreau(892_000, 6_246_000, n=1000)
    x, y = cle // 10_000_000, cle % 10_000_000
    assert (x % 200 == 0).all() and (y % 200 == 0).all()
    # un kilomètre carré couvre 25 carreaux de 200 m, un peu plus avec la rotation entre les deux projections
    assert 25 <= len(np.unique(cle)) <= 42


def test_tuiles_couvrent_les_carreaux():
    c = pd.DataFrame({"x3035": [3_961_800.0, 3_962_000.0], "y3035": [2_239_400.0, 2_239_400.0]})
    t = D.tuiles_necessaires(c)
    x, y = D.VERS_2154.transform(3_961_900.0, 2_239_500.0)
    assert (int(x // 1000), int(y // 1000)) in t and len(t) <= 8


def test_hauteur_par_batiment():
    h = np.array([[10.0, 12.0, 3.0], [1.0, np.nan, 20.0]])
    ident = np.array([[1, 1, 0], [1, 2, 2]])
    b = [{"properties": {"cleabs": "A", "hauteur": 11}}, {"properties": {"cleabs": "B", "hauteur": 18}}]
    r = D.hauteurs_batiments(h, ident, b)
    assert r.h_lidar.tolist() == [11.0, 20.0] and r.px.tolist() == [2, 1]
