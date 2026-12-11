"""Tests du chargement, du contrôle qualité, des requêtes SQL et du modèle, sur des fichiers BAAC simulés."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pipeline  # noqa: E402


@pytest.fixture
def base(tmp_path, monkeypatch):
    rng = np.random.default_rng(0)
    n = 400
    ids = [f"2024{i:08d}" for i in range(n)]
    agg = rng.choice(["1", "2"], n)
    pd.DataFrame({"Accident_Id": ids, "jour": "15", "mois": rng.integers(1, 13, n).astype(str), "an": "2024",
                  "hrmn": [f"{h:02d}:30" for h in rng.integers(0, 24, n)], "lum": rng.choice(["1", "3", "5"], n),
                  "dep": rng.choice(["13", "75"], n), "com": rng.choice(["13055", "75056"], n), "agg": agg,
                  "int": "1", "atm": rng.choice(["1", "-1"], n), "col": rng.choice(["1", "3", "6"], n), "adr": "x",
                  "lat": "43,3", "long": "5,4"}).to_csv(tmp_path / "caract-2024.csv", sep=";", index=False)
    pd.DataFrame({"Num_Acc": ids, "catr": rng.choice(["3", "4"], n), "vma": rng.choice(["50", "80"], n), "surf": "1",
                  "infra": "0", "situ": "1", "circ": "2", "nbv": "2", "prof": "1", "plan": "1"}).to_csv(tmp_path / "lieux-2024.csv", sep=";", index=False)
    pd.DataFrame({"Num_Acc": ids, "id_vehicule": ids, "num_veh": "A01", "catv": rng.choice(["7", "2"], n)}).to_csv(tmp_path / "vehicules-2024.csv", sep=";", index=False)
    grav = np.where((agg == "1") & (rng.random(n) < 0.7), "3", rng.choice(["1", "4"], n))
    pd.DataFrame({"Num_Acc": ids, "id_vehicule": ids, "num_veh": "A01", "catu": "1", "grav": grav,
                  "an_nais": "1980"}).to_csv(tmp_path / "usagers-2024.csv", sep=";", index=False)
    monkeypatch.setattr(pipeline, "DB", tmp_path / "test.sqlite")
    monkeypatch.setattr(pipeline, "OUT", tmp_path)
    return pipeline.charger(tmp_path, [2024])


def test_chargement_et_renommage(base):
    n = base.execute("SELECT COUNT(*) FROM accidents").fetchone()[0]
    assert n == 400
    colonnes = [r[1] for r in base.execute("PRAGMA table_info(accidents)")]
    assert "num_acc" in colonnes          # Accident_Id renommé


def test_rapport_qualite(base):
    rapport = pipeline.rapport_qualite(base)
    assert "Doublons exacts : 0" in rapport
    assert "`atm`" in rapport             # la météo contient des codes -1
    assert "sans accident correspondant : 0" in rapport


def test_requetes_sql(base):
    for f in sorted(pipeline.SQL.glob("*.sql")):
        res = pd.read_sql(f.read_text(), base)
        assert len(res) > 0, f.name


def test_table_modele(base):
    df = pipeline.table_modele(base)
    assert len(df) == 400
    assert df["grave"].isin([True, False]).all()
    assert df["heure"].between(0, 23).all()


def test_modele_apprend_le_signal(base):
    res = pipeline.modele(pipeline.table_modele(base))
    assert res["roc_auc"] > 0.6           # la gravité dépend de l'agglomération dans les données simulées
