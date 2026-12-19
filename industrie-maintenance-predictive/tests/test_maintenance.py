import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import donnees as D       # noqa: E402
import maintenance as M   # noqa: E402


def flotte(n_moteurs=30, graine=1, jeu="FD001"):
    """Faux moteurs : un capteur dérive vers la panne, avec deux régimes de vol."""
    r = np.random.default_rng(graine)
    lignes = []
    for m in range(1, n_moteurs + 1):
        vie = int(r.integers(150, 300))
        c = np.arange(1, vie + 1)
        reg = r.integers(0, 2, vie)
        usure = np.maximum(0, c - vie + 100) / 100
        d = {"moteur": m, "cycle": c, "reglage1": reg * 20.0, "reglage2": reg * 0.7, "reglage3": 100.0, "jeu": jeu}
        for i in range(1, 22):
            d[f"s{i}"] = 500 + 40 * reg + (3 * usure if i in (2, 11) else 0) + r.normal(0, 0.3, vie) * (i not in (1, 5))
        lignes.append(pd.DataFrame(d).assign(rul=vie - c))
    return pd.concat(lignes, ignore_index=True)


def test_normalisation_par_regime():
    f = flotte()
    (z,), utiles = M.normaliser(f)
    assert z.groupby("regime").s3.mean().abs().max() < 0.05      # le décalage dû au régime disparaît
    assert "s2" in utiles and "s1" not in utiles


def test_pente_glissante():
    assert M.pente(np.arange(10.0) * 2) == pytest.approx(2.0)
    assert M.pente(np.ones(5)) == 0


def test_le_modele_apprend_la_duree_de_vie():
    f = flotte(40)
    (z,), utiles = M.normaliser(f)
    X, d = M.variables(z, utiles, M.orientations(z, utiles))
    y = np.minimum(d.rul.to_numpy(), M.PLAFOND)
    app = d.moteur.to_numpy() <= 30
    p = M.ajuster(X[app], y[app], arbres=150).predict(X[~app])
    assert np.sqrt(np.mean((p - y[~app]) ** 2)) < 25
    assert X.groupby(d.moteur).indice_sante.apply(lambda s: s.iloc[-1] > s.iloc[0]).mean() > 0.9   # l'indice monte avec l'usure


def test_score_asymetrique():
    assert M.score_nasa(np.array([10.0])) > M.score_nasa(np.array([-10.0]))     # en retard coûte plus cher


def test_politiques_de_maintenance():
    vies = np.array([100, 200])
    i = M.politique_intervalle(vies, [150])[0]
    assert i == {"intervalle": 150, "pannes": 1, "entretiens": 1, "cycles": 250.0}
    moteur = np.repeat(["a", "b"], [100, 200])
    cycle = np.concatenate([np.arange(1, 101), np.arange(1, 201)])
    vie = np.repeat(vies, vies)
    vrai = vie - cycle
    s = M.politique_seuil(vrai.astype(float), moteur, cycle, vie, [10])[0]
    assert s["pannes"] == 0 and s["cycles"] == 90 + 190 and s["vie_perdue_moyenne"] == 10
    assert M.cout_par_cycle(s, 100, 10) == pytest.approx(20 / 280)


def test_lecture_des_fichiers_nasa(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "DATA", tmp_path)
    (tmp_path / "x.txt").write_text("1 1 0.1 0.2 100 " + " ".join(["1.0"] * 21) + "  \n1 2 0.1 0.2 100 " + " ".join(["2.0"] * 21) + "  \n")
    df = D.lire("x.txt")
    assert list(df.columns) == D.COLONNES and df.s21.tolist() == [1.0, 2.0]


def test_conforme_couverture_garantie():
    """Sur des erreurs échangeables, la borne basse conforme couvre au moins 1 − α des cas."""
    import conforme
    rng = np.random.default_rng(3)
    vrai = rng.uniform(0, 125, 40000)
    pred = vrai + rng.normal(0, 2 + vrai / 10)  # erreurs plus grandes loin de la panne
    marges = conforme.calibrer(pred[:20000], vrai[:20000], 0.1)
    assert conforme.couverture(pred[20000:], vrai[20000:], marges) >= 0.89
    assert marges[0] < marges[-1]  # bornes plus serrées près de la panne


def test_conforme_quantile_fini():
    import conforme
    assert conforme.quantile_conforme(np.arange(1, 10, dtype=float), 0.1) == 9.0  # rang ceil(10 × 0,9) = 9
    assert conforme.quantile_conforme(np.arange(1, 5, dtype=float), 0.1) == np.inf  # trop peu de points : borne infinie


def test_politique_creneaux():
    import conforme
    # un moteur de 30 cycles, score = vie restante exacte ; créneaux tous les 10 cycles
    cycle = np.arange(1, 31)
    vie = np.full(30, 30)
    r = conforme.politique_creneaux((30 - cycle).astype(float), np.zeros(30), cycle, vie, 10, 10)
    assert r["pannes"] == 0 and r["cycles"] == 20  # au créneau 20, il reste 10 cycles : on entretient
    r = conforme.politique_creneaux((30 - cycle).astype(float), np.zeros(30), cycle, vie, 10, 5)
    assert r["pannes"] == 1  # seuil trop bas : le créneau 30 n'arrive jamais
