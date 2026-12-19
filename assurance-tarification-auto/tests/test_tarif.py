import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import donnees as D  # noqa: E402
import tarif as T    # noqa: E402

REGIONS = ["Rhone-Alpes", "Bretagne", "Centre"]


def portefeuille(n=20_000, graine=1):
    """Faux portefeuille au format de la table de tarification, avec des effets connus."""
    r = np.random.default_rng(graine)
    df = pd.DataFrame({
        "exposition": r.uniform(0.1, 1, n), "puissance": r.integers(4, 12, n), "age_vehicule": r.integers(0, 20, n),
        "age_conducteur": r.integers(18, 85, n), "bonus_malus": r.choice([50, 50, 50, 60, 80, 100, 130], n),
        "marque": r.choice(["B1", "B2", "B12"], n), "carburant": r.choice(["Regular", "Diesel"], n),
        "zone": r.choice(list("ABCDEF"), n), "densite": r.integers(10, 20000, n), "region": r.choice(REGIONS, n)})
    lam = 0.08 * np.where(df.age_conducteur < 26, 2.0, 1.0) * np.where(df.bonus_malus > 90, 1.8, 1.0)
    df["nb_modele"] = r.poisson(lam * df.exposition)
    df["nb_sinistres"] = df.nb_modele
    df["cout_ecrete"] = np.where(df.nb_modele > 0, r.gamma(2, 900, n) * df.nb_modele, 0.0)
    df["cout_brut"] = df.cout_ecrete
    return df


def test_preparation_sql_et_controles():
    contrats = pd.DataFrame({"IDpol": [1, 2, 3], "ClaimNb": [0, 1, 2], "Exposure": [0.5, 1.4, 1.0], "VehPower": [5, 6, 7],
                             "VehAge": [0, 3, 10], "DrivAge": [30, 45, 19], "BonusMalus": [50, 60, 100], "VehBrand": ["B1"] * 3,
                             "VehGas": ["Diesel"] * 3, "Area": ["A", "B", "C"], "Density": [100, 200, 300], "Region": ["Centre"] * 3})
    sinistres = pd.DataFrame({"IDpol": [2, 3, 3, 9], "ClaimAmount": [1000.0, 80_000.0, 500.0, 300.0]})
    mart, controles = D.construire(contrats, sinistres, seuil=50_000)
    c = {r["controle"]: r["anomalies"] for r in controles}
    assert mart.exposition.max() == 1.0                       # exposition plafonnée à un an
    m3 = mart.set_index("id_contrat").loc[3]
    assert m3.cout_brut == 80_500 and m3.cout_ecrete == 50_500 and m3.nb_sinistres == 2
    assert c["sinistres rattachés à un contrat"] == 1          # le sinistre du contrat 9 est orphelin
    assert c["identifiant de contrat unique"] == 0 and c["nombre de sinistres déclaré = sinistres chiffrés"] == 0


def test_classes_tarifaires():
    x = pd.Series([18, 20, 21, 25, 26, 70, 71, 99])
    assert T.bander(x, T.BANDES["age_conducteur"]).tolist() == ["18-20", "18-20", "21-25", "21-25", "26-30", "61-70", "71+", "71+"]
    assert T.bander(pd.Series([50, 51, 126, 230]), T.BANDES["bonus_malus"]).tolist()[::3] == ["50 (bonus max.)", "126 et +"]


def test_glm_retrouve_les_effets():
    df = portefeuille(60_000)
    g = T.glm(df, ["age_conducteur", "bonus_malus"], "nb_modele", T.sm.families.Poisson(), offset=np.log(df.exposition.to_numpy()))
    jeunes = np.mean([np.exp(g["coef"][f"age_conducteur={k}"]) for k in ("18-20", "21-25")])
    assert jeunes == pytest.approx(2.0, rel=0.15)
    assert np.exp(g["coef"]["bonus_malus=91-100"]) == pytest.approx(1.8, rel=0.15)


def test_lorenz_et_gini():
    r = np.random.default_rng(3)
    cout, expo = r.gamma(0.3, 1000, 50_000), np.ones(50_000)
    _, _, g_oracle = T.lorenz(cout, cout, expo)
    _, _, g_hasard = T.lorenz(r.random(50_000), cout, expo)
    _, _, g_bruit = T.lorenz(cout * r.lognormal(0, 1, 50_000), cout, expo)
    assert g_oracle > g_bruit > abs(g_hasard) and abs(g_hasard) < 0.03


def test_arbres_exportes_identiques_au_modele():
    df = portefeuille(8_000)
    cats = T.codes_categories(df)
    f, c = T.ajuster_gbm(df, cats, max_arbres=60)
    X = T.matrice_gbm(df.head(300), cats)
    for m in (f, c):
        assert np.allclose(T.evaluer_arbres(T.exporter_arbres(m, 10), X.to_numpy()), m.predict(X, raw_score=True), atol=1e-6)


def test_simulation_de_marche():
    r = np.random.default_rng(4)
    n = 40_000
    risque = r.lognormal(0, 0.6, n) * 100
    cout = r.poisson(risque / 100) * 100.0
    expo = np.ones(n)
    meme = T.simuler_marche(risque, risque, cout, expo)
    assert meme["A_glm"]["part_marche"] == pytest.approx(0.5) and meme["A_glm"]["s_sur_p"] == pytest.approx(meme["B_gbm"]["s_sur_p"])
    flou = risque.mean() * (risque / risque.mean()) ** 0.3      # A distingue mal les risques
    m = T.simuler_marche(flou, risque, cout, expo)
    assert m["A_glm"]["s_sur_p"] > m["depart"]["A_glm"]["s_sur_p"] and m["A_glm"]["s_sur_p"] > m["B_gbm"]["s_sur_p"]


def test_api_de_cotation(tmp_path, monkeypatch):
    df = portefeuille(15_000)
    f_glm, c_glm, _ = T.ajuster_glm(df)
    cats = T.codes_categories(df)
    f, c = T.ajuster_gbm(df, cats, max_arbres=40)
    f.save_model(tmp_path / "gbm_frequence.txt")
    c.save_model(tmp_path / "gbm_cout.txt")
    (tmp_path / "tarif.json").write_text(json.dumps({"glm_frequence": f_glm, "glm_cout": c_glm, "bandes": T.BANDES, "categories": cats,
                                                     "variables_gbm": T.GBM_VARS, "charge_grave": 10.0, "chargement": 0.25}))
    import api
    from fastapi.testclient import TestClient
    monkeypatch.setattr(api, "MODELE", tmp_path)
    api.charger.cache_clear()
    client = TestClient(api.app)
    risque = {"age_conducteur": 19, "age_vehicule": 2, "puissance": 6, "bonus_malus": 100, "densite": 500, "zone": "B",
              "marque": "B12", "carburant": "Diesel", "region": "Centre"}
    jeune = client.post("/devis", json=risque).json()
    mur = client.post("/devis", json={**risque, "age_conducteur": 45, "bonus_malus": 50}).json()
    assert jeune["glm"]["prime_pure"] > mur["glm"]["prime_pure"] > 10
    assert jeune["glm"]["prime_commerciale"] == pytest.approx(jeune["glm"]["prime_pure"] * 1.25)
    assert len(jeune["gbm"]["contributions"]) == len(T.GBM_VARS)
    assert client.post("/devis", json={**risque, "region": "Atlantide"}).status_code == 422
    api.charger.cache_clear()


def test_spirale_antiselection():
    """Un tarif qui ignore un facteur de risque perd des parts de marché année après année."""
    rng = np.random.default_rng(0)
    risque = rng.choice([50.0, 150.0], 20000)         # deux classes de risque réelles
    expo = np.ones(20000)
    cout = risque
    precis, grossier = risque.copy(), np.full(20000, 100.0)
    t = T.spirale(grossier, precis, cout, expo, annees=5)
    parts = [r["part_a"] for r in t]
    assert parts[0] == 0.5 and max(parts[1:]) < 0.5 and parts[-1] < 0.40
    assert t[-1]["niveau_a"] > 1.0                    # l'assureur imprécis a dû augmenter ses prix


def test_equite_tarif_juste():
    """Un tarif égal au coût réel donne 100 % dans chaque groupe."""
    rng = np.random.default_rng(1)
    n = 6000
    df = pd.DataFrame({"age_conducteur": rng.integers(18, 80, n), "age_vehicule": rng.integers(0, 20, n),
                       "puissance": rng.integers(4, 12, n), "bonus_malus": rng.integers(50, 120, n), "densite": 100,
                       "zone": rng.choice(list("ABC"), n), "marque": "B1", "carburant": "Diesel", "region": rng.choice(["R1", "R2"], n)})
    cout = rng.gamma(2.0, 50.0, n)
    expo = np.full(n, 1.0)
    a = T.equite(df, {"glm": cout.copy(), "gbm": cout.copy()}, cout, expo, variables=("zone",))
    assert all(abs(g["glm"] - 1) < 1e-9 for g in a["zone"]["groupes"])
