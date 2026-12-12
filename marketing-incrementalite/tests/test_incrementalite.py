import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import ciblage as C      # noqa: E402
import experience as E   # noqa: E402
import modeles as M      # noqa: E402


def test_repartition_des_groupes():
    assert E.srm(850_000, 1_000_000)["p_valeur"] > 0.99
    assert E.srm(848_000, 1_000_000)["p_valeur"] < 1e-6


def test_effet_et_intervalle():
    r = np.random.default_rng(1)
    t = (r.random(400_000) < 0.85).astype(int)
    y = (r.random(400_000) < np.where(t == 1, 0.05, 0.04)).astype(float)
    e = E.effet(y, t)
    assert e["ic"][0] < 0.01 < e["ic"][1] and e["relatif"] == pytest.approx(0.25, abs=0.08)


def donnees_confondues(n=300_000, graine=2):
    """Le groupe publicité dépend d'une variable qui fait aussi visiter : la différence brute est biaisée."""
    r = np.random.default_rng(graine)
    x = r.normal(size=n)
    e = 1 / (1 + np.exp(-(1.7 + 0.5 * x)))
    t = (r.random(n) < e).astype(int)
    p0 = 1 / (1 + np.exp(-(-3 + 0.8 * x)))
    y = (r.random(n) < np.where(t == 1, p0 + 0.01, p0)).astype(float)
    return x, t, y, e, p0


def test_doublement_robuste_corrige_le_desequilibre():
    x, t, y, e, p0 = donnees_confondues()
    brut = E.effet(y, t)["ecart"]
    dr = E.aipw(y, t, p0 + 0.01, p0, e)
    assert brut > 0.015                                  # biais vers le haut
    assert dr["ic"][0] < 0.01 < dr["ic"][1]
    faux_modele = E.aipw(y, t, np.full(len(y), y.mean()), np.full(len(y), y.mean()), e)   # seul le modèle de propension est juste
    assert faux_modele["ic"][0] < 0.01 < faux_modele["ic"][1]


def test_cupac_reduit_la_variance_sans_deplacer_l_effet():
    r = np.random.default_rng(3)
    n = 300_000
    x = r.normal(size=n)
    t = (r.random(n) < 0.85).astype(int)
    p = 1 / (1 + np.exp(-(-2 + 1.2 * x)))
    y = (r.random(n) < p + 0.01 * t).astype(float)
    c, b = E.cupac(y, t, p), E.effet(y, t)
    assert c["reduction_variance"] > 0.05 and abs(c["ecart"] - b["ecart"]) < 2 * b["se"]


def test_effet_sur_les_exposes():
    r = np.random.default_rng(4)
    n = 600_000
    actif = r.random(n) < 0.1                            # seuls les internautes actifs voient une annonce
    t = (r.random(n) < 0.85).astype(int)
    expo = (t == 1) & actif
    base = np.where(actif, 0.20, 0.02)                   # et ils visitent davantage, publicité ou pas
    y = (r.random(n) < base + 0.05 * expo).astype(float)
    x = E.effet_exposes(y, t, expo.astype(int))
    assert x["effet_sur_exposes"] == pytest.approx(0.05, abs=0.01)
    assert x["ecart_naif"] > 0.2                         # la comparaison exposés / témoins mélange effet et sélection


def test_taille_d_echantillon():
    n = E.taille_echantillon(0.10, 0.10, 0.5)            # 10 % → 11 %, groupes égaux
    assert n == pytest.approx(2 * 14_750, rel=0.02)
    assert E.effet_detectable(0.10, n, 0.5) == pytest.approx(0.10, rel=1e-3)
    assert E.taille_echantillon(0.10, 0.10, 0.85) > n    # un témoin de 15 % coûte plus cher


def test_courbe_de_ciblage():
    r = np.random.default_rng(5)
    n = 200_000
    tau = np.where(r.random(n) < 0.2, 0.05, 0.0)
    t = (r.random(n) < 0.85).astype(int)
    y = (r.random(n) < 0.03 + tau * t).astype(float)
    z = C.contributions(y, t, np.full(n, 0.85))
    bon, _ = C.courbe(tau + r.normal(0, 0.001, n), z)
    hasard, _ = C.courbe(r.random(n), z)
    assert bon[-1] == pytest.approx(hasard[-1]) == pytest.approx(z.mean() * 1e6)
    assert bon[20] / bon[-1] > 0.8 > hasard[20] / hasard[-1]


def test_validation_croisee():
    r = np.random.default_rng(6)
    X = r.normal(size=(6_000, 3)).astype(np.float32)
    t = (r.random(6_000) < 0.85).astype(int)
    y = (r.random(6_000) < 0.2 + 0.1 * (X[:, 0] > 0) * t).astype(int)
    p = M.croiser(X, t, {"visite": y}, M.plis(6_000), arbres=10)
    assert set(p.columns) == {"pli", "mu1_visite", "mu0_visite", "e"} and p.e.between(0, 1).all()
    assert (p.mu1_visite - p.mu0_visite)[X[:, 0] > 0].mean() > (p.mu1_visite - p.mu0_visite)[X[:, 0] <= 0].mean()
