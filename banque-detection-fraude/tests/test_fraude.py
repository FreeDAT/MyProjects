import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import faux              # noqa: E402
import fraude as F       # noqa: E402


@pytest.fixture(scope="module")
def jeu():
    df = F.preparer(faux.transactions())
    app, val, tst = F.decouper(df)
    return df, app, val, tst


def test_decoupage_dans_le_temps(jeu):
    df, app, val, tst = jeu
    assert app.Time.max() < val.Time.min() and val.Time.max() < tst.Time.min()
    assert len(app) + len(val) + len(tst) == len(df)


def test_le_modele_detecte_et_se_calibre(jeu):
    _, app, val, tst = jeu
    m = F.ajuster_gbm(app, val, max_arbres=300)
    s = m.predict(tst[F.VARIABLES])
    assert F.roc_auc_score(tst.Class, s) > 0.9
    ab = F.calibrer(m.predict(val[F.VARIABLES]), val.Class.to_numpy())
    p = F.appliquer_calibration(s, ab)
    assert p.mean() == pytest.approx(tst.Class.mean(), rel=0.5)


def test_bilan_d_une_regle():
    y = np.array([1, 1, 0, 0, 0])
    mt = np.array([100.0, 50.0, 10.0, 10.0, 10.0])
    b = F.bilan(np.array([True, False, True, False, False]), y, mt, 24, examen=5, gene=2)
    assert b["fraude_manquee"] == 50 and b["alertes"] == 2 and b["cout_total"] == 50 + 2 * 5 + 2
    assert b["precision"] == 0.5 and b["rappel"] == 0.5


def test_regles_capacite_et_perte_attendue():
    p = np.array([0.9, 0.5, 0.2, 0.1, 0.05, 0.01])
    t = np.array([0, 40_000, 86_000, 86_401, 120_000, 172_000.0])
    a = F.regle_capacite(p, t, 1)
    assert a.tolist() == [True, False, False, True, False, False]
    mt = np.array([1, 1000, 40, 5, 2000, 10.0])
    assert F.regle_perte(p, mt, examen=5, gene=2).tolist() == [False, True, True, False, True, False]


def test_indice_de_derive():
    r = np.random.default_rng(1)
    a = r.normal(size=50_000)
    assert F.psi(a, r.normal(size=50_000)) < 0.01 and F.psi(a, r.normal(1, 1, 50_000)) > 0.25


def test_api_de_score(jeu, tmp_path, monkeypatch):
    _, app, val, _ = jeu
    m = F.ajuster_gbm(app, val, max_arbres=100)
    m.save_model(tmp_path / "gbm.txt")
    ab = F.calibrer(m.predict(val[F.VARIABLES]), val.Class.to_numpy())
    (tmp_path / "calibration.json").write_text(json.dumps({"a": ab[0], "b": ab[1], "variables": F.VARIABLES, "cout_examen": 5, "cout_gene": 2}))
    import api
    from fastapi.testclient import TestClient
    monkeypatch.setattr(api, "MODELE", tmp_path)
    api.charger.cache_clear()
    c = TestClient(api.app)
    normale = c.post("/score", json={"Amount": 20, "Time": 3600}).json()
    suspecte = c.post("/score", json={"Amount": 900, "Time": 3600, "V14": -6, "V12": -4, "V10": -3, "V4": 4, "V17": -3}).json()
    assert suspecte["probabilite"] > normale["probabilite"] and suspecte["alerte"] and not normale["alerte"]
    assert len(suspecte["raisons"]) == 3 and suspecte["duree_ms"] < 200
    api.charger.cache_clear()


def test_equipe_et_file():
    import robustesse as R
    rng = np.random.default_rng(0)
    n = 5000
    y = (rng.random(n) < 0.02).astype(int)
    p = np.clip(0.02 + 0.9 * y * rng.random(n), 0, 1)
    montant = rng.lognormal(3, 1, n)
    temps = np.sort(rng.uniform(0, 43200, n))
    q = R.equipe(p, montant, y, temps, 12.0, 2.0, analystes=range(0, 6))
    lignes = q["perte_attendue"]["lignes"]
    assert lignes[0]["part_montant_arrete"] == 0.0
    assert all(a["part_montant_arrete"] <= b["part_montant_arrete"] + 1e-12 for a, b in zip(lignes, lignes[1:]))
    assert R.file_alertes(p, temps, 0).sum() == 0


def test_adaptation_rapproche_des_honnetes():
    import robustesse as R
    rng = np.random.default_rng(1)
    X = pd.DataFrame({"V1": [10.0, 10.0, 0.0], "V2": [5.0, 5.0, 0.0]})
    fraude = np.array([True, True, False])
    honnetes = pd.DataFrame({"V1": [0.0, 0.0], "V2": [0.0, 0.0]})
    assert R.adapter(X, fraude, ["V1"], honnetes, 0.0, rng).equals(X)
    Y = R.adapter(X, fraude, ["V1"], honnetes, 1.0, rng)
    assert (Y.V1 == 0).all() and (Y.V2 == X.V2).all()
