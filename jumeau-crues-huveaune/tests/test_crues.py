import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import modele  # noqa: E402
from modele import RES, Grille  # noqa: E402


def vallee(levee: bool = True):
    """Vallée de 600 m x 300 m : lit rectangulaire de 9 m de large au centre (fond à 0 m, pente 1 ‰ vers l'est),
    berges à 2 m, coteaux qui montent ; une cuvette à 1 m derrière une digue à 4 m au nord."""
    ny, nx = 100, 200
    y = (np.arange(ny) - ny // 2) * RES
    x = np.arange(nx) * RES
    z = np.where(np.abs(y)[:, None] <= 4.5, 0.0, 2.0 + 0.02 * np.maximum(np.abs(y)[:, None] - 4.5, 0)) + 0 * x[None, :]
    z = z - 0.001 * x[None, :]
    if levee:
        z[20:24, 50:150] = 4.0          # digue
        z[5:20, 60:140] = 1.0           # cuvette derrière la digue
        z[0:5, :] = 6.0
        z[5:24, 40:50] = 6.0
        z[5:24, 150:160] = 6.0
    g = Grille(z.astype(np.float32), 0.0, ny * RES)
    chemin = np.array([[0.0, ny * RES / 2 - 1.5], [nx * RES - 0.1, ny * RES / 2 - 1.5]])
    return g, chemin


def test_terrain_relatif_et_connexion():
    g, chemin = vallee()
    r, c, s, z_lit = modele.profil(g, chemin)
    assert np.all(np.diff(z_lit) <= 0)
    rem, proche, dist, lit = modele.terrain_relatif(g, r, c, z_lit)
    seuil = modele.seuil_connexion(rem, lit)
    berge = seuil[53, 100]                         # 9 m au sud de l'axe : berge à 2,09 m
    cuvette = seuil[10, 100]
    assert abs(berge - 2.09) < 0.1                 # la berge est atteinte dès 2 m d'eau
    assert rem[10, 100] < 1.5 and cuvette > 3.9    # la cuvette est basse mais protégée jusqu'à la hauteur de la digue


def test_lit_retrouve_malgre_un_trace_decale():
    g, chemin = vallee(levee=False)
    chemin = chemin + np.array([0.0, 6.5])          # tracé décalé de 6,5 m vers le nord, sur la berge
    r, c, s, z_lit = modele.profil(g, chemin)
    assert abs(z_lit[len(z_lit) // 2] - g.z[50, 100]) < 0.1
    rem, proche, dist, lit = modele.terrain_relatif(g, r, c, z_lit)
    assert lit[49:52, 100].all() and not lit[47, 100]
    seuil = modele.seuil_connexion(rem, lit)
    assert seuil[50, 100] < 0.1                     # le lit est en eau dès les premiers centimètres


def test_courbe_de_tarage_canal_rectangulaire():
    g, chemin = vallee(levee=False)
    r, c, s, z_lit = modele.profil(g, chemin)
    rem, proche, dist, lit = modele.terrain_relatif(g, r, c, z_lit)
    seuil = modele.seuil_connexion(rem, lit)
    qc, qf, infos, bief = modele.courbes_de_tarage(g, rem, seuil, proche, s, z_lit, lit)
    q1 = qc + qf
    k = int(np.argmin(np.abs(modele.HAUTEURS - 1.0)))
    largeur = 3 * RES                              # le lit couvre 3 cellules de 3 m
    attendu = largeur * 1.0 * 1.0 ** (2 / 3) * np.sqrt(infos.loc[0, "pente"])
    assert abs(q1[0, k] / attendu - 1) < 0.15
    assert np.all(np.diff(q1[0]) >= 0)
    h = modele.hauteur(modele.debit_bief(qc[0], qf[0], 0.05, 0.05), [q1[0, k] / 0.05])
    assert abs(h[0] - 1.0) < 0.06


def test_gumbel_l_moments():
    rng = np.random.default_rng(0)
    x = rng.gumbel(100, 40, 20000)
    u, a = modele.gumbel(x)
    assert abs(u - 100) < 2 and abs(a - 40) < 2
    assert abs(modele.quantile_gumbel(u, a, 100) - (100 - 40 * np.log(-np.log(0.99)))) < 6


def test_habitants_repartis_selon_les_logements(tmp_path, monkeypatch):
    monkeypatch.setattr(modele, "DATA", tmp_path)
    x, y = 895000.0, 6245000.0
    lx, ly = modele.VERS_LAEA.transform(x, y)
    pd.DataFrame({"x3035": [np.floor(lx / 200) * 200], "y3035": [np.floor(ly / 200) * 200], "pop": [40.0]}).to_csv(tmp_path / "carreaux.csv", index=False)
    carre = lambda dx, log, usage: {"geometry": {"type": "Polygon", "coordinates": [[[x + dx, y], [x + dx + 5, y], [x + dx + 5, y + 5], [x + dx, y + 5], [x + dx, y]]]},
                                    "properties": {"usage_1": usage, "nombre_de_logements": log}}
    feats = [carre(0, 1, "Résidentiel"), carre(10, 3, "Résidentiel"), carre(20, 0, "Commercial et services")]
    hab = modele.habitants(feats)
    assert np.allclose(hab, [10, 30, 0])


def test_debit_de_reference_le_long_de_la_riviere():
    q = modele.debit_reference("moyen", np.array([0.0, 5000.0, 10000.0, 20000.0]), 10000.0, 20000.0)
    assert np.allclose(q[[0, 2, 3]], [297, 374, 460])
    assert 297 < q[1] < 374 and abs(q[1] - np.sqrt(297 * 374)) < 1e-6
