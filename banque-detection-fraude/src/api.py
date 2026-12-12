"""API de score en temps réel : une transaction en entrée, une probabilité de fraude, une décision et ses raisons.

    uvicorn src.api:app          # http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import json
import os
import time
from functools import lru_cache
from pathlib import Path

import lightgbm as lgb
import numpy as np
from fastapi import FastAPI
from pydantic import BaseModel, Field, create_model

MODELE = Path(os.environ.get("FRAUDE_MODELE", Path(__file__).resolve().parents[1] / "outputs" / "modele"))
V = [f"V{i}" for i in range(1, 29)]
Transaction = create_model("Transaction", **{v: (float, 0.0) for v in V},
                           Amount=(float, Field(..., ge=0, description="montant en euros")),
                           Time=(float, Field(..., ge=0, description="secondes depuis le début de la période")))


@lru_cache
def charger() -> tuple[lgb.Booster, dict]:
    return lgb.Booster(model_file=str(MODELE / "gbm.txt")), json.loads((MODELE / "calibration.json").read_text())


def scorer(t: BaseModel) -> dict:
    debut = time.perf_counter()
    m, c = charger()
    x = np.array([[getattr(t, v) for v in V] + [np.log1p(t.Amount), (t.Time % 86400) / 3600]])
    s = float(np.clip(m.predict(x)[0], 1e-9, 1 - 1e-9))
    p = float(1 / (1 + np.exp(-(c["a"] * np.log(s / (1 - s)) + c["b"]))))
    phi = m.predict(x, pred_contrib=True)[0][:-1]
    alerte = p * t.Amount > c["cout_examen"] + (1 - p) * c["cout_gene"]
    return {"probabilite": p, "perte_attendue": p * t.Amount, "alerte": bool(alerte),
            "raisons": [{"variable": c["variables"][j], "effet": float(phi[j])} for j in np.argsort(-phi)[:3]],
            "duree_ms": (time.perf_counter() - debut) * 1000}


app = FastAPI(title="Score de fraude", version="1.0",
              description="Probabilité calibrée de fraude, décision par la perte attendue et principales raisons du score.")


@app.get("/sante")
def sante() -> dict:
    return {"statut": "ok", "variables": charger()[1]["variables"]}


@app.post("/score")
def score(t: Transaction) -> dict:
    return scorer(t)
