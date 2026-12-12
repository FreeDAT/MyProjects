"""API de tri des messages : motif, équipe, confiance et décision (automatique ou conseiller).

    uvicorn src.api:app          # http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import json
import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import FastAPI
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent))
import donnees as D          # noqa: E402
from tri import predire_navigateur  # noqa: E402

MODELE = Path(os.environ.get("TRI_MODELE", Path(__file__).resolve().parents[1] / "outputs" / "modele"))
SEUIL = float(os.environ.get("TRI_SEUIL", 0.5))


class Message(BaseModel):
    texte: str = Field(..., min_length=2, max_length=2000, examples=["My card still hasn't arrived after two weeks"])


@lru_cache
def modele() -> dict:
    return json.loads((MODELE / "navigateur.json").read_text())


def trier(texte: str) -> dict:
    m = modele()
    s = np.array(m["intercept"], dtype=float)
    k = int(predire_navigateur(m, [texte])[0])
    import re
    mots = re.findall(r"\w+", texte.lower())
    termes = mots + [f"{a} {b}" for a, b in zip(mots, mots[1:])]
    x = {}
    for t in termes:
        if t in m["idf"]:
            x[t] = x.get(t, 0) + 1
    x = {t: (1 + np.log(c)) * m["idf"][t] for t, c in x.items()}
    norme = np.sqrt(sum(v * v for v in x.values())) or 1.0
    for t, v in x.items():
        for j, w in m["poids"][t]:
            s[j] += w * v / norme
    p = np.exp(s - s.max())
    p /= p.sum()
    motif = m["classes"][k]
    ordre = np.argsort(-p)[:3]
    return {"motif": motif, "equipe": D.EQUIPE_DE[motif], "confiance": float(p[k]), "automatique": bool(p[k] >= SEUIL),
            "alternatives": [{"motif": m["classes"][j], "probabilite": float(p[j])} for j in ordre]}


app = FastAPI(title="Tri des messages clients", version="1.0", description="Motif de contact, équipe destinataire et niveau de confiance.")


@app.get("/sante")
def sante() -> dict:
    return {"statut": "ok", "motifs": len(modele()["classes"]), "seuil": SEUIL}


@app.post("/trier")
def route(m: Message) -> dict:
    return trier(m.texte)
