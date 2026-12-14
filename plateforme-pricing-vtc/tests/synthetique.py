"""Courses au format exact des fichiers TLC « High Volume FHV », avec des anomalies connues."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd


def courses(n: int = 4000, mois: str = "2026-07", seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    debut = pd.Timestamp(f"{mois}-01")
    pickup = debut + pd.to_timedelta(rng.integers(0, 28 * 24 * 3600, n), unit="s")
    miles = np.round(rng.lognormal(1.2, 0.6, n), 2)
    secondes = (miles / rng.uniform(8, 20, n) * 3600).astype(int) + 120
    heure = pickup.hour.to_numpy()
    pointe = np.isin(heure, [7, 8, 17, 18, 19])
    fare = np.round(2.5 + miles * np.where(pointe, 3.4, 2.6) + secondes / 60 * 0.4, 2)
    d = pd.DataFrame({
        "hvfhs_license_num": rng.choice(["HV0003", "HV0005"], n, p=[.75, .25]),
        "dispatching_base_num": rng.choice(["B03404", "B03406"], n), "originating_base_num": "B03404",
        "request_datetime": pickup - pd.to_timedelta(rng.integers(60, 600, n), unit="s"),
        "on_scene_datetime": pickup - pd.to_timedelta(30, unit="s"),
        "pickup_datetime": pickup, "dropoff_datetime": pickup + pd.to_timedelta(secondes, unit="s"),
        "PULocationID": rng.integers(1, 264, n).astype("int32"), "DOLocationID": rng.integers(1, 264, n).astype("int32"),
        "trip_miles": miles, "trip_time": secondes.astype("int64"), "base_passenger_fare": fare,
        "tolls": 0.0, "bcf": np.round(fare * .0275, 2), "sales_tax": np.round(fare * .08875, 2),
        "congestion_surcharge": np.where(rng.random(n) < .4, 2.75, 0.0), "airport_fee": np.where(rng.random(n) < .05, 2.5, 0.0),
        "tips": np.where(rng.random(n) < .2, 3.0, 0.0), "driver_pay": np.round(fare * .72, 2),
        "shared_request_flag": "N", "shared_match_flag": np.where(rng.random(n) < .02, "Y", "N"),
        "access_a_ride_flag": " ", "wav_request_flag": "N", "wav_match_flag": "N",
        "cbd_congestion_fee": np.where(rng.random(n) < .3, 1.5, 0.0),
    })
    # anomalies : distance nulle, prix négatif, durée trop courte, zone inconnue
    d.loc[0, "trip_miles"] = 0
    d.loc[1, "base_passenger_fare"] = -5
    d.loc[2, "trip_time"] = 10
    d.loc[3, "PULocationID"] = 999
    d.loc[4, "driver_pay"] = -12.0
    return d
