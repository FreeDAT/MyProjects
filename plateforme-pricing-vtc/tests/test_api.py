import importlib

import pandas as pd
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    rows = []
    for z in (132, 161):
        for h in range(24):
            for t in ("semaine", "week-end"):
                rows.append({"zone_depart": z, "type_jour": t, "heure": h, "courses": 40, "mois": 3,
                             "prix_mile_median": 3.0 + (h in (8, 18)) + (z == 132), "prix_mile_p90": 6.0,
                             "prix_course_median": 25.0, "distance_mediane": 4.0, "attente_mediane_s": 240.0,
                             "part_chauffeur": .72, "courses_par_jour": 2.0, "indice_prix": 1.3 if h == 18 and z == 161 else 1.0,
                             "indice_demande": 1.1})
    pd.DataFrame(rows).to_parquet(tmp_path / "prix_zone_heure.parquet")
    pd.DataFrame({"zone": [132, 161], "arrondissement": ["Queens", "Manhattan"], "nom": ["JFK Airport", "Midtown Center"]}).to_parquet(tmp_path / "zones.parquet")
    monkeypatch.setenv("SOURCE_GOLD", str(tmp_path))
    import api.main as m
    importlib.reload(m)
    return TestClient(m.app)


def test_sante_et_zones(client):
    assert client.get("/sante").json()["zones"] == 2
    assert {z["nom"] for z in client.get("/zones").json()} == {"JFK Airport", "Midtown Center"}


def test_devis(client):
    r = client.get("/devis", params={"zone": 161, "heure": 18, "distance": 3}).json()
    assert r["tarif_base_estime"] == 12.0 and r["nom"] == "Midtown Center" and r["courses_observees"] == 40


def test_devis_hors_seuil_et_validation(client):
    assert client.get("/devis", params={"zone": 1, "heure": 8, "distance": 3}).status_code == 404
    assert client.get("/devis", params={"zone": 161, "heure": 25, "distance": 3}).status_code == 422
    assert client.get("/devis", params={"zone": 161, "heure": 8, "type_jour": "ferie", "distance": 3}).status_code == 422


def test_tension(client):
    t = client.get("/tension", params={"heure": 18, "limite": 1}).json()
    assert t[0]["zone"] == 161 and t[0]["indice_prix"] == 1.3
