import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import analyses as A  # noqa: E402
import donnees as D   # noqa: E402


def lignes_brutes():
    l = pd.DataFrame({
        "client_id": ["a", "a", "a", "b", "c", "d"], "transaction_id": ["t1", "t1", "t2", "t3", "t4", "t4"],
        "transaction_datetime": pd.to_datetime(["2019-01-02 10:00"] * 2 + ["2019-01-05 12:00", "2019-01-06 09:00", "2019-01-07 08:00", "2019-01-07 08:00"]),
        "regular_points_received": [1.0, 1.0, 2.0, 0.0, 0.0, 0.0], "express_points_received": [0.0] * 6,
        "regular_points_spent": [0.0, 0.0, -5.0, 0.0, 0.0, 0.0], "express_points_spent": [0.0] * 6,
        "purchase_sum": [300.0, 300.0, 120.0, -10.0, 50.0, 70.0], "store_id": ["s1", "s1", "s2", "s1", "s3", "s3"],
        "product_id": ["p1", "p2", "p1", "p3", "p1", "p2"], "product_quantity": [1.0, 2.0, 1.0, 1.0, 1.0, 1.0],
        "trn_sum_from_iss": [100.0, 200.0, 120.0, -10.0, 50.0, 70.0], "trn_sum_from_red": [None] * 6})
    c = pd.DataFrame({"client_id": list("abcd"), "first_issue_date": pd.to_datetime(["2017-05-01"] * 4),
                      "first_redeem_date": pd.to_datetime(["2017-06-01", None, None, None]), "age": [35, 150, 40, 22], "gender": ["F", "M", "U", "F"]})
    return l, c


def test_entrepot_et_controles():
    l, c = lignes_brutes()
    con = duckdb.connect()
    con.register("l", l); con.register("c", c)
    con.execute("CREATE TABLE raw_lignes AS SELECT * FROM l; CREATE TABLE raw_clients AS SELECT * FROM c")
    ctrl = {r["controle"]: r["anomalies"] for r in D.construire(con)}
    t = con.execute("SELECT * FROM fait_transactions ORDER BY transaction_id").df()
    assert list(t.transaction_id) == ["t1", "t2", "t3"]                    # t4 partagé par deux clients : écarté
    assert t.set_index("transaction_id").loc["t1", ["montant", "lignes", "montant_lignes"]].tolist() == [300, 2, 300]
    assert ctrl["tickets rattachés à plusieurs clients ou magasins (écartés)"] == 1 and ctrl["montants de ticket négatifs ou nuls"] == 1
    assert ctrl["âges hors de 14 à 100 ans (mis à vide)"] == 1
    assert con.execute("SELECT age FROM dim_client WHERE client_id = 'b'").fetchone()[0] is None


def test_notes_et_segments():
    x = pd.Series(np.arange(100))
    assert np.bincount(A.notes(x))[1:].tolist() == [20] * 5
    assert A.notes(pd.Series([1, 50]), inverse=True).tolist() == [5, 3]  # une récence courte est une bonne note
    seg = A.segmenter(np.array([5, 3, 5, 1, 1, 3]), np.array([5, 5, 1, 4, 1, 3]))
    assert seg.tolist() == ["Champions", "Fidèles", "Nouveaux ou réactivés", "À risque", "Endormis", "À surveiller"]


def test_variables_et_cible(tmp_path, monkeypatch):
    jours = pd.to_datetime(["2019-01-10", "2019-02-01", "2019-02-10", "2019-02-25", "2019-02-12", "2019-03-01", "2019-03-02"])
    t = pd.DataFrame({"transaction_id": [f"t{i}" for i in range(7)], "client_id": ["a"] * 4 + ["b"] * 3, "magasin_id": ["s1", "s1", "s2", "s1", "s3", "s3", "s3"],
                      "horodatage": jours, "jour": jours.date, "montant": [100.0, 200, 300, 50, 400, 50, 60], "lignes": [1] * 7, "produits": [1] * 7,
                      "montant_lignes": [0.0] * 7, "points_gagnes": [0.0] * 7, "points_depenses": [0.0, 0, 10, 0, 0, 0, 0], "points_promo": [0.0] * 7})
    t.to_parquet(tmp_path / "fait_transactions.parquet")
    pd.DataFrame({"client_id": ["a", "b"], "age": [30, 40], "genre": ["F", "M"], "date_carte": pd.to_datetime(["2018-01-01", "2018-06-01"]).date,
                  "date_premiere_utilisation_points": [None, None]}).to_parquet(tmp_path / "dim_client.parquet")
    for n in ("dim_magasin", "fait_ventes_jour"):
        pd.DataFrame({"x": [1]}).to_parquet(tmp_path / f"{n}.parquet")
    monkeypatch.setattr(A, "DATA", tmp_path)
    v = A.variables(A.con()).set_index("client_id")
    assert v.loc["a", "recence"] == 9 and v.loc["a", "tickets"] == 3 and v.loc["a", "depense_28j"] == 500
    assert v.loc["a", "depense_future"] == 50 and v.loc["a", "baisse"] == 1            # 500 → 50 : forte baisse
    assert v.loc["b", "depense_future"] == 110 and v.loc["b", "baisse"] == 1 and v.loc["b", "magasins"] == 1


def test_deciles():
    p = np.linspace(0, 1, 100)
    d = A.deciles(p, (p > 0.5).astype(float))
    assert d[0]["observe"] == 1 and d[-1]["observe"] == 0 and len(d) == 10
