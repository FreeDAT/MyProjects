import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Polygon

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import batiments as B  # noqa: E402

RIEN_AU_LOIN = np.zeros((1, B.N_AZ), np.uint8)


def soleil_sur(dsm, i, j, loin=RIEN_AU_LOIN):
    # un soleil au sud à 30° (100 Wh), un au sud à 10° (50 Wh), un à l'est à 20° (25 Wh)
    az, el, w = np.array([180.0, 180.0, 90.0]), np.array([30.0, 10.0, 20.0]), np.array([100.0, 50.0, 25.0])
    wn = w / np.sin(np.radians(el))
    zero = np.zeros(1)
    d, dh, c = B.soleil_toits(dsm.astype(np.float64), np.array([i]), np.array([j]), np.array([0]), loin, az, el, wn, zero, zero, B.N_AZ, 200.0, 1.0, 0.2)
    assert float(d[0]) == pytest.approx(float(dh[0]), rel=1e-5)          # un plan horizontal : les deux calculs coïncident
    return float(d[0]), float(c[0])


def test_toit_degage_recoit_tout():
    direct, ciel = soleil_sur(np.full((300, 300), 10.0), 150, 150)
    assert direct == pytest.approx(175.0) and ciel == pytest.approx(1.0)


def test_mur_au_sud_cache_le_soleil_bas():
    dsm = np.full((300, 300), 10.0)
    dsm[170:175, :] = 20.0                      # mur de 10 m, 20 m au sud (les lignes croissent vers le sud)
    direct, ciel = soleil_sur(dsm, 150, 150)
    # horizon au sud : atan(9,8 / 20) = 26° ; le soleil à 10° est caché, celui à 30° passe, celui de l'est aussi
    assert direct == pytest.approx(125.0) and 0.85 < ciel < 0.99
    assert soleil_sur(dsm, 100, 150)[0] == pytest.approx(175.0)     # à 70 m du mur, l'horizon tombe à 8°


def test_horizon_lointain_des_collines():
    relief = np.zeros((400, 400))
    relief[:100, :] = 500.0                     # plateau de 500 m au nord (ligne 0 = nord), pixels de 50 m
    x0, y1 = 0.0, 20_000.0
    h = B.horizon_lointain(relief, x0, y1, 50.0, np.array([10_000.0]), np.array([10_000.0]), np.array([0.0]), B.N_AZ, 200.0, 15_000.0)
    # le bord du plateau est à 5 000 m au nord : atan(500 / 5000) = 5,7°, soit 11 demi-degrés
    assert h[0, 0] == 11 and h[0, B.N_AZ // 2] == 0
    loin = np.zeros((1, B.N_AZ), np.uint8)
    loin[0, B.N_AZ // 2] = 40                   # colline de 20° plein sud
    assert soleil_sur(np.full((300, 300), 10.0), 150, 150, loin)[0] == pytest.approx(125.0)


def test_rasterisation_nord_en_haut_et_cour():
    bbox = (1000.0, 2000.0, 1100.0, 2100.0)
    cour = [[1040, 2040], [1060, 2040], [1060, 2060], [1040, 2060], [1040, 2040]]
    feats = [{"g": [[[[1010, 2010], [1090, 2010], [1090, 2090], [1010, 2090], [1010, 2010]], cour]]}, {"g": [[[[1000, 2095], [1005, 2095], [1005, 2100], [1000, 2100], [1000, 2095]]]]}]
    ident = B.rasteriser(feats, bbox, n=100)
    assert abs((ident == 1).sum() - (80 * 80 - 20 * 20)) < 250 and ident[50, 50] == 0
    assert ident[2, 2] == 2 and ident[97, 2] == 0          # le petit bâtiment est au nord-ouest : en haut à gauche


def test_houppiers_deux_arbres():
    yy, xx = np.mgrid[0:80, 0:80]
    mnh = np.maximum(0, 9 - 0.9 * np.hypot(yy - 20, xx - 20)) + np.maximum(0, 6 - 0.9 * np.hypot(yy - 55, xx - 50))
    bati = np.zeros_like(mnh, bool)
    bati[60:80, 0:20] = True
    mnh[60:80, 0:20] = 12.0                                  # un bâtiment n'est pas un arbre
    r, c, h = B.houppiers(mnh.astype(np.float32), bati)
    assert sorted(zip(r.tolist(), c.tolist())) == [(20, 20), (55, 50)] and h.max() == pytest.approx(9.0, abs=0.1)


def test_arbres_a_moins_de_25_m_des_murs():
    carre = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    arbres = np.array([[30.0, 5.0], [36.0, 5.0], [-20.0, -10.0], [5.0, 5.0], [200.0, 200.0]])
    n = B.arbres_autour([carre], np.array([[5.0, 5.0]]), arbres)
    assert n.tolist() == [3]                                  # 20 m, 26 m (exclu), 22,4 m, 0 m, loin


def test_vegetation_calee_sur_l_infrarouge(tmp_path, monkeypatch):
    # une tuile : un grand bâtiment (indice 5), un bois loin du bâti (indice 60)
    import donnees as D
    monkeypatch.setattr(D, "RASTERS", tmp_path)
    monkeypatch.setattr(B, "RASTERS", tmp_path)
    mnh = np.zeros((B.N, B.N), np.float32)
    mnh[200:500, 200:500] = 12.0
    mnh[800:1200, 800:1200] = 9.0
    ndvi = np.full((B.N, B.N), 3, np.int8)
    ndvi[800:1200, 800:1200] = 60
    np.savez_compressed(tmp_path / "1_1.npz", mnh=D.coder(mnh), mns=D.coder(mnh + 30, 100.0))
    np.savez_compressed(tmp_path / "1_1_irc.npz", ndvi=ndvi)
    bbox = D.boite_tuile(1, 1)
    x0, y1 = bbox[0], bbox[3]
    carre = [[x0 + 200, y1 - 500], [x0 + 500, y1 - 500], [x0 + 500, y1 - 200], [x0 + 200, y1 - 200], [x0 + 200, y1 - 500]]
    monkeypatch.setattr(B, "lire_bati", lambda i, j: [{"g": [[carre]], "p": {}}])
    c = B.calibrer_vegetation([(1, 1)])
    assert 4 < c["seuil"] <= 60 and c["b"] > 0 and c["test_ising"]["justesse"] == pytest.approx(1.0) and c["mediane_toits"] == 3 and c["mediane_arbres"] == 60


def test_ising_exact_sur_une_petite_grille():
    # la coupe minimale doit trouver le même optimum que l'énumération des 2^9 cartes possibles
    import itertools
    rng = np.random.default_rng(3)
    for _ in range(20):
        cote, beta = rng.normal(0, 1.5, (3, 3)), float(rng.uniform(0, 2))
        def energie(x):
            e = np.where(x, np.maximum(0, -cote), np.maximum(0, cote)).sum()
            return e + beta * ((x[:, 1:] != x[:, :-1]).sum() + (x[1:, :] != x[:-1, :]).sum())
        meilleure = min(energie(np.array(t, bool).reshape(3, 3)) for t in itertools.product([0, 1], repeat=9))
        assert energie(B.ising(cote, beta)) == pytest.approx(meilleure)


def test_ising_retire_le_bruit_sans_effacer_le_bois():
    rng = np.random.default_rng(0)
    vrai = np.zeros((120, 120), bool)
    vrai[30:90, 30:90] = True
    cote = np.where(vrai, 1.0, -1.0) + rng.normal(0, 1.2, vrai.shape)        # un pixel sur cinq environ est mal classé seul
    seul, lisse = B.ising(cote, 0.0), B.ising(cote, 1.0)
    assert (seul != vrai).mean() > 0.15 and (lisse != vrai).mean() < 0.02
    assert (B.ising(cote, 0.0) == (cote > 0)).all()


def test_un_mat_n_est_pas_un_arbre():
    yy, xx = np.mgrid[0:80, 0:80]
    mnh = (np.maximum(0, 9 - 0.9 * np.hypot(yy - 20, xx - 20)) + np.where((abs(yy - 55) <= 1) & (abs(xx - 50) <= 1), 9.0, 0.0)).astype(np.float32)
    veg = np.hypot(yy - 20, xx - 20) < 12                     # l'infrarouge ne voit de la végétation qu'autour de l'arbre
    r, c, h = B.houppiers(mnh, np.zeros_like(veg), veg)
    assert list(zip(r.tolist(), c.tolist())) == [(20, 20)]
    sans = B.houppiers(mnh, np.zeros_like(veg))               # sans infrarouge, le mât est pris pour un arbre
    assert len(sans[0]) == 2


def test_sommes_par_carreau_sur_le_kilometre_central():
    mnh = np.zeros((B.N, B.N), np.float32)
    mnh[:, :700] = 8.0                                        # moitié ouest arborée
    ident = np.zeros((B.N, B.N), np.int32)
    ident[600:800, 900:1100] = 1                              # un bâtiment de 200 m de côté
    mnh[600:800, 900:1100] = 15.0
    bbox = B.boite_tuile(893, 6249)
    c = B.sommes_par_carreau(mnh, ident, bbox, (np.array([700]), np.array([300]), np.array([8.0])))
    assert c["px"].sum() == 1_000_000 and c["bati"].sum() == 40_000 and c["arbre"].sum() == 500_000
    assert c["h_bati"].sum() == pytest.approx(600_000) and c["arbres"].sum() == 1 and c["arbres_etablis"].sum() == 1
    assert 25 <= len(c) <= 42                                 # un kilomètre carré touche 25 à 42 carreaux de la grille tournée
    assert c["herbe"].sum() == 0 and c["mineral"].sum() == 1_000_000 - 40_000 - 500_000       # sans infrarouge : pas d'herbe
    # avec l'infrarouge : seule la moitié nord est végétale ; au sud, ce qui est haut devient « objet », ce qui est ras « minéral »
    veg = np.zeros((B.N, B.N), bool)
    veg[:700, :] = True
    c2 = B.sommes_par_carreau(mnh, ident, bbox, (np.array([700]), np.array([300]), np.array([8.0])), veg, veg)
    assert c2["arbre"].sum() == 250_000 and c2["objets"].sum() == 250_000 and c2["arbre_brut"].sum() == 500_000
    assert c2["herbe"].sum() + c2["mineral"].sum() == 460_000 and c2["herbe"].sum() == 500 * 500 - 100 * 200


def test_polygone_invalide_ou_vide():
    noeud = [[[0, 0], [10, 10], [10, 0], [0, 10], [0, 0]]]    # nœud papillon
    assert B.polygone([noeud]).is_valid and B.polygone([[[[0, 0], [1, 1]]]]).is_empty


def test_paquets_de_soleil():
    az, el, w = np.array([100.2, 100.9, 181.0, 200.0]), np.array([10.2, 10.7, 45.0, -3.0]), np.array([1.0, 2.0, 5.0, 9.0])
    a, e, p = B.paquets(az, el, w)
    assert len(a) == 2 and p.sum() == 8.0                     # les deux premières heures tombent dans le même paquet, la nuit est écartée
    assert pd.Series(p).max() == 5.0


def test_pan_sud_recoit_plus_que_pan_nord():
    # toit à deux pans de 30°, faîtage est-ouest : le pan sud reçoit plus que le plat, le pan nord moins
    dsm = np.full((60, 60), 0.0)
    ident = np.zeros((60, 60), np.int32)
    ident[10:50, 10:50] = 1
    rows = np.arange(60)[:, None]
    toitz = 10 + np.tan(np.radians(30)) * (20 - np.abs(rows - 30))     # le faîtage au milieu
    dsm = np.where(ident > 0, np.broadcast_to(toitz, (60, 60)), 0.0)
    pente, orient = B.pentes_toits(dsm, ident > 0, ident)
    assert pente[40, 30] == pytest.approx(30, abs=2) and orient[40, 30] == pytest.approx(180, abs=3)   # pan sud
    assert pente[20, 30] == pytest.approx(30, abs=2) and orient[20, 30] == pytest.approx(0, abs=3)     # pan nord
    az, el = np.array([180.0, 135.0, 225.0]), np.array([40.0, 25.0, 25.0])
    wn = np.array([800.0, 500.0, 500.0])
    rr, cc = np.array([40, 20, 40]), np.array([30, 30, 30])
    pp, oo = np.array([pente[40, 30], pente[20, 30], 0.0]), np.array([orient[40, 30], orient[20, 30], 180.0])
    d, dh, _ = B.soleil_toits(dsm + 0.0, rr, cc, np.zeros(3, np.int64), RIEN_AU_LOIN, az, el, wn, pp, oo, B.N_AZ, 200.0, 1.0, 0.2)
    assert d[0] > d[2] > d[1] and dh[0] == pytest.approx(dh[2], rel=0.05)


def test_ombre_au_sol():
    dsm = np.zeros((100, 100))
    dsm[40:60, 60:62] = 10.0                                   # mur de 10 m à l'est du point
    r, c = np.array([50, 50]), np.array([55, 30])
    az, el = np.array([90.0, 270.0]), np.array([45.0, 45.0])     # soleil à l'est puis à l'ouest, à 45°
    m = B.ombre_au_sol(dsm, r, c, np.zeros(2), az, el, 1.0, 200.0)
    assert m[0] == 1 and m[1] == 0                             # le point à 5 m du mur est à l'ombre le matin seulement


def test_vehicules_comptes_et_mats_ecartes():
    mnh = np.zeros((B.N, B.N), np.float32)
    c0 = int(B.HALO / B.RES)
    mnh[c0 + 100:c0 + 102, c0 + 100:c0 + 105] = 1.5            # une voiture de 2 × 5 m
    mnh[c0 + 200:c0 + 205, c0 + 200:c0 + 220] = 1.6            # une file de 5 m × 20 m : une dizaine de voitures
    mnh[c0 + 300:c0 + 330, c0 + 300:c0 + 330] = 1.8            # une grande tache de 30 × 30 m (un hangar bas) : écartée
    mnh[c0 + 400, c0 + 400] = 1.5                              # un pixel isolé : écarté
    v = B.vehicules(mnh, np.zeros((B.N, B.N), bool), None, (0.0, 0.0, B.N * B.RES, B.N * B.RES))
    assert sorted(v["n"].tolist()) == [1, 11]
