"""API de prix : sert les marts gold (agrégés, k-anonymes) aux équipes pricing et aux applications.

Les données viennent d'un dossier local (développement, image Docker) ou du bucket gold S3 (production,
rôle IAM en lecture seule sur le gold). Aucune donnée de course individuelle n'est exposée.

Lancement : uvicorn api.main:app
"""
from __future__ import annotations

import io
import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query

SOURCE = os.environ.get("SOURCE_GOLD", str(Path(__file__).resolve().parents[1] / "data" / "exports"))

app = FastAPI(title="API de prix VTC", version="1.0",
              description="Prix médians, tension de l'offre et estimation de course par zone, heure et type de jour (New York).")


def lire(nom: str) -> pd.DataFrame:
    if SOURCE.startswith("s3://"):
        import boto3
        bucket, _, prefixe = SOURCE[5:].partition("/")
        s3 = boto3.client("s3", endpoint_url=os.environ.get("AWS_ENDPOINT_URL"))
        corps = s3.get_object(Bucket=bucket, Key=f"{prefixe.rstrip('/')}/{nom}.parquet")["Body"].read()
        return pd.read_parquet(io.BytesIO(corps))
    return pd.read_parquet(Path(SOURCE) / f"{nom}.parquet")


@lru_cache(maxsize=1)
def donnees() -> dict[str, pd.DataFrame]:
    return {"prix": lire("prix_zone_heure"), "zones": lire("zones").set_index("zone")}


@app.get("/sante")
def sante():
    d = donnees()
    return {"statut": "ok", "cellules": int(len(d["prix"])), "zones": int(d["prix"]["zone_depart"].nunique())}


@app.get("/zones")
def zones():
    d = donnees()
    couvertes = set(d["prix"]["zone_depart"])
    return [{"zone": int(z), **r} for z, r in d["zones"].to_dict(orient="index").items() if z in couvertes]


@app.get("/devis")
def devis(zone: int = Query(ge=1, le=263), heure: int = Query(ge=0, le=23),
          type_jour: str = Query("semaine", pattern="^(semaine|week-end)$"), distance: float = Query(gt=0, le=100)):
    """Estimation du tarif de base d'une course : prix médian au mile observé pour ce départ, cette heure et ce type de jour."""
    p = donnees()["prix"]
    c = p[(p["zone_depart"] == zone) & (p["heure"] == heure) & (p["type_jour"] == type_jour)]
    if c.empty:
        raise HTTPException(404, "Pas assez de courses pour publier un prix sur cette combinaison (seuil de k-anonymat)")
    r = c.iloc[0]
    z = donnees()["zones"].loc[zone].to_dict() if zone in donnees()["zones"].index else {}
    return {"zone": zone, **z, "heure": heure, "type_jour": type_jour, "distance_miles": distance,
            "tarif_base_estime": round(float(r["prix_mile_median"]) * distance, 2),
            "fourchette_haute": round(float(r["prix_mile_p90"]) * distance, 2),
            "prix_mile_median": round(float(r["prix_mile_median"]), 3), "indice_prix": round(float(r["indice_prix"]), 3),
            "indice_demande": round(float(r["indice_demande"]), 3), "attente_mediane_s": float(r["attente_mediane_s"]),
            "courses_observees": int(r["courses"])}


@app.get("/tension")
def tension(heure: int = Query(ge=0, le=23), type_jour: str = Query("semaine", pattern="^(semaine|week-end)$"),
            limite: int = Query(10, ge=1, le=100)):
    """Zones où le prix au mile dépasse le plus sa médiane habituelle à cette heure."""
    p = donnees()["prix"]
    c = p[(p["heure"] == heure) & (p["type_jour"] == type_jour)].nlargest(limite, "indice_prix")
    z = donnees()["zones"]
    return [{"zone": int(r.zone_depart), "nom": z.loc[r.zone_depart, "nom"] if r.zone_depart in z.index else None,
             "indice_prix": round(float(r.indice_prix), 3), "indice_demande": round(float(r.indice_demande), 3),
             "prix_mile_median": round(float(r.prix_mile_median), 3)} for r in c.itertuples()]
