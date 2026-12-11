import importlib

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

LOGEMENT = {"type_local": "Appartement", "code_commune": "13208", "surface": 65, "pieces": 3,
            "longitude": 5.38, "latitude": 43.25, "terrain": 0, "mois": 6}


@pytest.fixture()
def client(dossier_modele, monkeypatch):
    monkeypatch.setenv("MODEL_DIR", str(dossier_modele))
    import app.main as main
    importlib.reload(main)
    return TestClient(main.app)


def test_sante(client):
    assert client.get("/health").json() == {"statut": "ok"}


def test_prediction(client):
    r = client.post("/predict", json=LOGEMENT)
    assert r.status_code == 200
    e = r.json()
    assert e["prix_m2_bas"] <= e["prix_m2"] <= e["prix_m2_haut"]
    assert e["prix_total"] == pytest.approx(e["prix_m2"] * 65, rel=0.01)
    assert e["commune_connue"] and e["version_modele"] == "test"


def test_commune_inconnue_signalee(client):
    assert client.post("/predict", json=LOGEMENT | {"code_commune": "13099"}).json()["commune_connue"] is False


@pytest.mark.parametrize("champ,valeur", [("surface", 2), ("code_commune", "75056"), ("type_local", "Parking"), ("pieces", 0)])
def test_validation_des_entrees(client, champ, valeur):
    assert client.post("/predict", json=LOGEMENT | {champ: valeur}).status_code == 422


def test_model_info_compte_les_requetes(client):
    client.post("/predict", json=LOGEMENT)
    info = client.get("/model-info").json()
    assert info["requetes_servies"] >= 1 and info["departement"] == "13"


def test_prediction_par_lot(client):
    r = client.post("/predict/batch", json={"logements": [LOGEMENT, LOGEMENT | {"surface": 120, "pieces": 5}]})
    assert r.status_code == 200 and len(r.json()) == 2
    a, b = r.json()
    assert a["prix_m2_bas"] <= a["prix_m2"] <= a["prix_m2_haut"] and b["prix_total"] > a["prix_total"]


def test_lot_vide_refuse(client):
    assert client.post("/predict/batch", json={"logements": []}).status_code == 422
