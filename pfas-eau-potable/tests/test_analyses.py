import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import analyses  # noqa: E402


def test_limite_de_quantification():
    t = pd.Series(["<0,0015", "<SEUIL", "0,045", "< 0.002"])
    lq = analyses.limite_quantification(t)
    assert lq.iloc[0] == pytest.approx(0.0015) and np.isnan(lq.iloc[1]) and np.isnan(lq.iloc[2]) and lq.iloc[3] == pytest.approx(0.002)


def test_bornes_des_valeurs():
    r = analyses.preparer(pd.DataFrame({"date_prelevement": ["2025-03-01T10:00:00Z"] * 2, "resultat_numerique": [0, 0.045],
                                        "resultat_alphanumerique": ["<0,0015", "0,045"]}))
    assert r["valeur_basse"].tolist() == [0, 0.045] and r["valeur_haute"].tolist() == pytest.approx([0.0015, 0.045])
    assert r["quantifie"].tolist() == [False, True]


def reseaux_test():
    r = pd.DataFrame({"reseau": ["A", "A", "B", "C"], "parametre": "somme_20", "valeur_basse": [0.05, 0.2, 0.03, 0.15],
                      "date": pd.to_datetime(["2025-02-01", "2025-06-01", "2025-03-01", "2026-01-10"]), "nom_reseau": ["a", "a", "b", "c"],
                      "nom_distributeur": "x", "code_commune": ["1", "1", "2", "3"]})
    return analyses.par_reseau(r)


def test_par_reseau_et_fourchette_de_population():
    res = reseaux_test()
    assert res.set_index("reseau").loc["A", "maximum"] == 0.2 and res.set_index("reseau").loc["A", "derniere"] == 0.2
    cu = pd.DataFrame({"code_commune": ["01001", "01001", "01002", "01003"], "reseau": ["A", "B", "B", "C"]})
    com = pd.DataFrame({"code_commune": ["01001", "01002", "01003"], "population": [1000, 500, 300]})
    expo, par_commune = analyses.exposition(res, cu, com)
    e = expo["somme_20 > 0,1 µg/L (France, UE)"]
    assert e["reseaux_en_depassement"] == 2 and e["habitants_borne_haute"] == 1300 and e["habitants_borne_basse"] == 300


def test_signatures_separent_deux_profils():
    rng = np.random.default_rng(0)
    lignes = []
    for i in range(200):
        courte = i % 2 == 0
        base = {"PFBA": 0.03, "PFPeA": 0.02, "PFHxA": 0.04} if courte else {"PFOS": 0.05, "PFHxS": 0.03}
        for mol in analyses.MOLECULES:
            v = base.get(mol, 0.0005) * rng.uniform(0.7, 1.3)
            lignes.append({"code_prelevement": f"P{i}", "parametre": mol, "valeur_basse": v})
    h, profil = analyses.signatures(pd.DataFrame(lignes), k=2)
    assert set(" ".join(h.index).replace("+", "").split()) >= {"PFHxA", "PFOS"}
    assert profil.groupby(profil["code_prelevement"].str[1:].astype(int) % 2)["signature"].nunique().max() == 1


def test_foyers_regroupe_les_communes_proches():
    pc = pd.DataFrame({"code_commune": list("abcdef"), "au_moins_un": True, "maximum": 0.2, "population": 100})
    com = pd.DataFrame({"code_commune": list("abcdef"), "nom": list("ABCDEF"), "dep": "08",
                        "lon": [4.70, 4.72, 4.74, 6.0, 6.02, 7.5], "lat": [49.7, 49.71, 49.72, 45.0, 45.01, 43.0]})
    f = analyses.foyers(pc, com, eps_km=10, min_communes=2)
    assert len(f) == 2 and f.iloc[0]["communes"] == 3
