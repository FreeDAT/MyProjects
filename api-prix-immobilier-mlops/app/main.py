"""API de prédiction du prix d'un logement dans les Bouches-du-Rhône.

    uvicorn app.main:app --reload        puis http://localhost:8000/docs
"""
from __future__ import annotations

import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
MODEL = Path(os.environ.get("MODEL_DIR", ROOT / "model"))

_etat: dict = {}


@asynccontextmanager
async def demarrage(_app):
    if (MODEL / "modeles.joblib").exists():
        modeles()                      # chargement au démarrage : la première requête n'attend pas
    yield


app = FastAPI(title="API prix immobilier", version="1.0", lifespan=demarrage,
              description="Estimation du prix au m² d'un logement des Bouches-du-Rhône, avec une fourchette à 80 %.")


def modeles():
    if "modeles" not in _etat:
        if not (MODEL / "modeles.joblib").exists():
            raise HTTPException(503, "Modèle absent : lancez training/train.py")
        _etat["modeles"] = joblib.load(MODEL / "modeles.joblib")
        _etat["meta"] = json.loads((MODEL / "metadata.json").read_text(encoding="utf-8"))
        _etat["requetes"] = 0
    return _etat["modeles"], _etat["meta"]


class Logement(BaseModel):
    type_local: Literal["Appartement", "Maison"]
    code_commune: str = Field(pattern=r"^13\d{3}$", examples=["13208"])
    surface: float = Field(gt=9, le=400, description="Surface habitable (m²)")
    pieces: int = Field(ge=1, le=8)
    longitude: float = Field(ge=4.2, le=6.0)
    latitude: float = Field(ge=43.1, le=43.95)
    terrain: float = Field(0, ge=0, le=20000, description="Surface du terrain (m²), 0 pour un appartement")
    mois: int = Field(6, ge=1, le=12, description="Mois de la vente")


class Estimation(BaseModel):
    prix_m2: float
    prix_m2_bas: float
    prix_m2_haut: float
    prix_total: float
    version_modele: str
    commune_connue: bool
    duree_ms: float


class Lot(BaseModel):
    logements: list[Logement] = Field(min_length=1, max_length=1000)


@app.get("/health")
def sante() -> dict:
    present = (MODEL / "modeles.joblib").exists()
    return {"statut": "ok" if present else "modele_absent"}


@app.get("/model-info")
def info() -> dict:
    _, meta = modeles()
    return {k: meta[k] for k in ("version", "entraine_sur", "teste_sur", "departement", "metriques")} | {"requetes_servies": _etat["requetes"]}


@app.post("/predict", response_model=Estimation)
def predire(l: Logement) -> Estimation:
    t0 = time.perf_counter()
    m, meta = modeles()
    x = pd.DataFrame([{**l.model_dump(), "surface_par_piece": l.surface / l.pieces}])[meta["variables"]]
    bas, med, haut = (float(m[k].predict(x)[0]) for k in ("bas", "median", "haut"))
    bas, haut = min(bas, med), max(haut, med)          # les quantiles sont appris séparément : on garantit l'ordre
    _etat["requetes"] += 1
    return Estimation(prix_m2=round(med), prix_m2_bas=round(bas), prix_m2_haut=round(haut), prix_total=round(med * l.surface, -2),
                      version_modele=meta["version"], commune_connue=l.code_commune in set(meta["communes"]),
                      duree_ms=round((time.perf_counter() - t0) * 1000, 2))


@app.post("/predict/batch", response_model=list[Estimation])
def predire_lot(lot: Lot) -> list[Estimation]:
    """Jusqu'à 1 000 logements en un appel : une seule prédiction vectorisée, bien plus rapide qu'un appel par logement."""
    t0 = time.perf_counter()
    m, meta = modeles()
    x = pd.DataFrame([{**l.model_dump(), "surface_par_piece": l.surface / l.pieces} for l in lot.logements])[meta["variables"]]
    bas, med, haut = (m[k].predict(x) for k in ("bas", "median", "haut"))
    bas, haut = np.minimum(bas, med), np.maximum(haut, med)
    connues = set(meta["communes"])
    _etat["requetes"] += 1
    duree = round((time.perf_counter() - t0) * 1000, 2)
    return [Estimation(prix_m2=round(md), prix_m2_bas=round(b), prix_m2_haut=round(h), prix_total=round(md * l.surface, -2),
                       version_modele=meta["version"], commune_connue=l.code_commune in connues, duree_ms=duree)
            for l, b, md, h in zip(lot.logements, bas, med, haut)]
