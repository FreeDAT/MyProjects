from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAKE = Path(os.environ.get("LAKE", ROOT / "data" / "lake"))
BRUTS = Path(os.environ.get("BRUTS", ROOT / "data" / "bruts"))
BRONZE, SILVER, GOLD = LAKE / "bronze", LAKE / "silver", LAKE / "gold"
URL_TLC = "https://d37ci6vzurychx.cloudfront.net/trip-data/fhvhv_tripdata_{mois}.parquet"
URL_ZONES = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
OPERATEURS = {"HV0002": "Juno", "HV0003": "Uber", "HV0004": "Via", "HV0005": "Lyft"}
K_ANONYMAT = int(os.environ.get("K_ANONYMAT", 10))      # un agrégat publié couvre au moins k courses
