"""Test de charge de l'API conteneurisée : latence et débit selon le nombre d'appels simultanés.

Les logements envoyés sont de vraies ventes de 2025, tirées au hasard.
Usage (API lancée sur localhost:8000) : python monitoring/charge.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))
from train import preparer, telecharger  # noqa: E402

URL = "http://localhost:8000"
CHAMPS = ["type_local", "code_commune", "surface", "pieces", "longitude", "latitude", "terrain", "mois"]


def logements(n: int, seed: int = 0) -> list[dict]:
    d = preparer(telecharger(2025))
    d = d[d["surface"].between(10, 400) & d["pieces"].between(1, 8)].sample(n, random_state=seed, replace=True)
    d["pieces"] = d["pieces"].astype(int)
    d["mois"] = d["mois"].astype(int)
    return d[CHAMPS].to_dict("records")


async def tir(client: httpx.AsyncClient, chemin: str, corps: list, concurrence: int) -> dict:
    latences, erreurs, file = [], 0, asyncio.Queue()
    for c in corps:
        file.put_nowait(c)

    async def ouvrier():
        nonlocal erreurs
        while not file.empty():
            c = file.get_nowait()
            t0 = time.perf_counter()
            r = await client.post(chemin, json=c)
            latences.append((time.perf_counter() - t0) * 1000)
            erreurs += r.status_code != 200

    t0 = time.perf_counter()
    await asyncio.gather(*(ouvrier() for _ in range(concurrence)))
    duree = time.perf_counter() - t0
    l = np.array(latences)
    return {"requetes": len(l), "concurrence": concurrence, "erreurs": int(erreurs), "requetes_par_s": round(len(l) / duree, 1),
            "p50_ms": round(float(np.percentile(l, 50)), 1), "p95_ms": round(float(np.percentile(l, 95)), 1),
            "p99_ms": round(float(np.percentile(l, 99)), 1)}


async def principal() -> list[dict]:
    lg = logements(3000)
    res = []
    async with httpx.AsyncClient(base_url=URL, timeout=60, limits=httpx.Limits(max_connections=64)) as client:
        await tir(client, "/predict", lg[:50], 4)                                     # échauffement
        for conc in (1, 8, 32):
            r = await tir(client, "/predict", lg[:600], conc)
            res.append({"scenario": f"1 logement par appel, {conc} appel(s) simultané(s)", "logements_par_s": r["requetes_par_s"]} | r)
        lots = [{"logements": lg[i:i + 100]} for i in range(0, 3000, 100)]
        r = await tir(client, "/predict/batch", lots, 4)
        res.append({"scenario": "lots de 100 logements, 4 appels simultanés", "logements_par_s": round(r["requetes_par_s"] * 100, 1)} | r)
    return res


def main() -> None:
    res = asyncio.run(principal())
    (ROOT / "outputs").mkdir(exist_ok=True)
    (ROOT / "outputs" / "charge.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    for r in res:
        print(r)


if __name__ == "__main__":
    main()
