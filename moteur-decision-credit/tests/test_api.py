from conftest import AUD, DEC


def test_sante(client):
    assert client.get("/sante").json()["statut"] == "ok"


def test_droits(client, demande):
    assert client.post("/decisions", json=demande).status_code == 422          # en-tête manquant
    assert client.post("/decisions", json=demande, headers={"X-Cle-API": "mauvaise"}).status_code == 401
    assert client.post("/decisions", json=demande, headers=AUD).status_code == 401  # l'auditeur ne décide pas
    d = client.post("/decisions", json=demande, headers=DEC).json()
    assert client.get(f"/decisions/{d['id']}", headers=DEC).status_code == 401      # le décideur ne lit pas le journal


def test_decision_explicable(client, demande):
    r = client.post("/decisions", json=demande, headers=DEC)
    assert r.status_code == 201
    d = r.json()
    assert d["issue"] in ("accord", "etude", "refus")
    assert abs(d["score"] - sum(c["points"] for c in d["contributions"])) < 0.05
    assert d["grille"]["empreinte"] and d["politique"]["version"] == "politique-v1"
    assert all(m["points_perdus"] > 0 for m in d["motifs"])
    lu = client.get(f"/decisions/{d['id']}", headers=AUD).json()
    assert lu["score"] == d["score"] and lu["motifs"] == d["motifs"]


def test_codes_et_libelles_equivalents(client, demande):
    a = client.post("/decisions", json=demande, headers=DEC).json()
    codes = demande | {"compte": "A14", "historique": "A32", "objet": "A41"}
    b = client.post("/decisions", json=codes, headers=DEC).json()
    assert a["score"] == b["score"]


def test_validation_des_entrees(client, demande):
    assert client.post("/decisions", json=demande | {"compte": "inventé"}, headers=DEC).status_code == 422
    assert client.post("/decisions", json=demande | {"montant": -5}, headers=DEC).status_code == 422
    assert client.post("/decisions", json={k: v for k, v in demande.items() if k != "objet"}, headers=DEC).status_code == 422


def test_regle_de_majorite(client, demande):
    d = client.post("/decisions", json=demande | {"age": 16}, headers=DEC).json()
    assert d["issue"] == "refus" and "MAJORITE" in [r["code"] for r in d["regles"]]


def test_montant_eleve_mis_en_etude(client, demande):
    d = client.post("/decisions", json=demande | {"montant": 18000}, headers=DEC).json()
    assert "MONTANT_ELEVE" in [r["code"] for r in d["regles"]] and d["issue"] in ("etude", "refus")


def test_rejeu_identique(client, demande):
    d = client.post("/decisions", json=demande, headers=DEC).json()
    r = client.post(f"/decisions/{d['id']}/rejeu", headers=AUD).json()
    assert r["identique"] and r["differences"] == [] and r["resultat"]["score"] == d["score"]
    s = client.get("/statistiques", headers=AUD).json()
    assert s["rejeux_identiques"] >= 1 and s["decisions"] >= 1


def test_simulation_politique_candidate(client, demande):
    for m in (2000, 9000, 13000, 20000):
        client.post("/decisions", json=demande | {"montant": m}, headers=DEC)
    s = client.post("/simulations", json={"politique_candidate": "politique-v2"}, headers=AUD).json()
    assert s["decisions"] == 4 and sum(sum(v.values()) for v in s["matrice"].values()) == 4
    assert client.post("/simulations", json={"politique_candidate": "../../etc/passwd"}, headers=AUD).status_code == 404
    assert any(a["version"] == "politique-v2" for a in client.get("/artefacts", headers=AUD).json())


def test_journal_filtrable(client, demande):
    client.post("/decisions", json=demande | {"reference_client": "Z-9"}, headers=DEC)
    l = client.get("/decisions", params={"reference_client": "Z-9"}, headers=AUD).json()
    assert len(l) == 1 and l[0]["reference_client"] == "Z-9"
