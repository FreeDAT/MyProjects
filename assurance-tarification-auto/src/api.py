"""API de cotation : le tarif servi comme le ferait un système de souscription.

    uvicorn src.api:app --reload          # puis http://127.0.0.1:8000/docs

POST /devis renvoie la prime pure et la prime commerciale des deux tarifs, la grille appliquée (modèle linéaire)
et la contribution de chaque variable à la prime du gradient boosting (valeurs de Shapley des arbres).
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import lightgbm as lgb
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tarif import BANDES, GBM_VARS, bander  # noqa: E402

MODELE = Path(os.environ.get("TARIF_MODELE", Path(__file__).resolve().parents[1] / "outputs" / "modele"))


class Risque(BaseModel):
    age_conducteur: int = Field(..., ge=18, le=100, examples=[35])
    age_vehicule: int = Field(..., ge=0, le=100, examples=[4])
    puissance: int = Field(..., ge=4, le=15, examples=[6])
    bonus_malus: int = Field(..., ge=50, le=230, examples=[50])
    densite: int = Field(..., ge=1, le=30000, examples=[1200])
    zone: Literal["A", "B", "C", "D", "E", "F"] = "C"
    marque: str = Field("B12", examples=["B12"])
    carburant: Literal["Regular", "Diesel"] = "Regular"
    region: str = Field("Rhone-Alpes", examples=["Rhone-Alpes"])
    exposition: float = Field(1.0, gt=0, le=1, description="durée couverte, en années")


@lru_cache
def charger() -> dict:
    tarif = json.loads((MODELE / "tarif.json").read_text())
    return {"tarif": tarif, "freq": lgb.Booster(model_file=str(MODELE / "gbm_frequence.txt")),
            "cout": lgb.Booster(model_file=str(MODELE / "gbm_cout.txt"))}


def classe(variable: str, valeur) -> str:
    return bander(pd.Series([valeur]), [tuple(b) for b in charger()["tarif"]["bandes"][variable]]).iloc[0] if variable in BANDES else str(valeur)


def facteurs(g: dict, r: Risque) -> tuple[float, list[dict]]:
    eta, lignes = g["intercept"], []
    for v in g["ref"]:
        niv = classe(v, getattr(r, v))
        b = g["coef"].get(f"{v}={niv}", 0.0)
        eta += b
        lignes.append({"variable": v, "classe": niv, "coefficient": float(np.exp(b))})
    return float(np.exp(eta)), lignes


def coter(r: Risque) -> dict:
    m = charger()
    t = m["tarif"]
    for v in ("zone", "marque", "carburant", "region"):
        if str(getattr(r, v)) not in t["categories"][v]:
            raise HTTPException(422, f"{v} inconnu : {getattr(r, v)} (valeurs possibles : {', '.join(t['categories'][v])})")
    freq_glm, f_lignes = facteurs(t["glm_frequence"], r)
    cout_glm, c_lignes = facteurs(t["glm_cout"], r)
    ligne = {v: float(getattr(r, v)) for v in GBM_VARS[:5]}
    ligne.update({v: float(t["categories"][v].index(str(getattr(r, v)))) for v in GBM_VARS[5:]})
    X = pd.DataFrame([ligne])[GBM_VARS]
    phi_f, phi_c = m["freq"].predict(X, pred_contrib=True)[0], m["cout"].predict(X, pred_contrib=True)[0]
    freq_gbm, cout_gbm = float(np.exp(phi_f.sum())), float(np.exp(phi_c.sum()))
    graves, charge = t["charge_grave"], 1 + t["chargement"]
    pp_glm, pp_gbm = freq_glm * cout_glm + graves, freq_gbm * cout_gbm + graves
    grille = {d["variable"]: d for d in f_lignes}
    for d in c_lignes:
        grille.setdefault(d["variable"], {"variable": d["variable"], "classe": d["classe"], "coefficient": 1.0})
        grille[d["variable"]] = {**grille[d["variable"]], "coefficient": grille[d["variable"]]["coefficient"] * d["coefficient"]}
    return {
        "glm": {"frequence": freq_glm, "cout_moyen": cout_glm, "prime_pure": pp_glm, "prime_commerciale": pp_glm * charge * r.exposition,
                "grille": list(grille.values())},
        "gbm": {"frequence": freq_gbm, "cout_moyen": cout_gbm, "prime_pure": pp_gbm, "prime_commerciale": pp_gbm * charge * r.exposition,
                "contributions": [{"variable": v, "effet": float(np.exp(phi_f[j] + phi_c[j]))} for j, v in enumerate(GBM_VARS)]},
        "charge_graves": graves, "chargement": t["chargement"],
    }


app = FastAPI(title="Tarification automobile", version="1.0",
              description="Prime pure (fréquence × coût moyen) et prime commerciale de deux tarifs : modèle linéaire généralisé et gradient boosting.")


@app.get("/sante")
def sante() -> dict:
    t = charger()["tarif"]
    return {"statut": "ok", "variables": GBM_VARS, "chargement": t["chargement"]}


@app.post("/devis")
def devis(r: Risque) -> dict:
    return coter(r)
