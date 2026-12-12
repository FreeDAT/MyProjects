import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import donnees as D   # noqa: E402
import tri as T       # noqa: E402

MESSAGES = {
    "card_arrival": ["my card has not arrived yet", "still waiting for my new card", "when will my card arrive", "card not delivered"],
    "lost_or_stolen_card": ["i lost my card", "my card was stolen", "someone stole my card", "i can't find my card anywhere"],
    "exchange_rate": ["what is the exchange rate", "which rate do you use for currency exchange", "exchange rate for euros", "how are rates calculated"],
    "cancel_transfer": ["cancel my transfer", "i want to stop a transfer", "please cancel the payment i sent", "undo transfer"],
}


def jeu(n=6):
    lignes = [(t, k) for k, ts in MESSAGES.items() for t in ts * n]
    return pd.DataFrame(lignes, columns=["text", "category"])


def test_chaque_motif_a_une_equipe():
    assert len(D.EQUIPE_DE) == 77 and len(D.EQUIPES) == 8
    assert D.EQUIPE_DE["lost_or_stolen_card"] == "Sécurité et fraude"


def test_tfidf_apprend_les_motifs():
    m = T.Tfidf().fit(jeu().text, jeu().category)
    p = m.predict_proba(["my card never arrived", "my wallet and card were stolen"])
    assert list(m.classes_[p.argmax(axis=1)]) == ["card_arrival", "lost_or_stolen_card"]


def test_couverture_et_exactitude():
    proba = np.array([[0.9, 0.1], [0.6, 0.4], [0.55, 0.45], [0.95, 0.05]])
    juste = np.array([True, False, True, True])
    c = {r["seuil"]: r for r in T.couverture(proba, juste)}
    assert c[0.0]["couverture"] == 1 and c[0.0]["exactitude"] == 0.75
    assert c[0.9]["couverture"] == 0.5 and c[0.9]["exactitude"] == 1


def test_modele_allege_identique_au_calcul_de_reference():
    d = jeu()
    export, vec, lr = T.modele_navigateur(d, max_mots=500, seuil=0.0)
    textes = ["cancel the transfer please", "stolen card", "rate for dollars"]
    ref = lr.predict(vec.transform(textes))
    assert list(np.array(export["classes"])[T.predire_navigateur(export, textes)]) == list(ref)


def test_api(tmp_path, monkeypatch):
    export, _, _ = T.modele_navigateur(jeu(), max_mots=500, seuil=0.0)
    (tmp_path / "navigateur.json").write_text(json.dumps(export))
    import api
    from fastapi.testclient import TestClient
    monkeypatch.setattr(api, "MODELE", tmp_path)
    api.modele.cache_clear()
    r = TestClient(api.app).post("/trier", json={"texte": "Someone stole my card yesterday"}).json()
    assert r["motif"] == "lost_or_stolen_card" and r["equipe"] == "Sécurité et fraude" and 0 < r["confiance"] <= 1
    assert len(r["alternatives"]) == 3
    api.modele.cache_clear()
