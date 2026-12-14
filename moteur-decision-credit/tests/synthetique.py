"""Demandes au format exact de german.data (UCI), avec un risque qui dépend de quelques variables."""
from __future__ import annotations

import numpy as np

from moteur.variables import CATEGORIES


def lignes(n: int = 1000, seed: int = 0) -> str:
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        r = {v: rng.choice(list(m)) for v, m in CATEGORIES.items()}
        duree = int(rng.choice([6, 12, 18, 24, 36, 48, 60]))
        montant = int(rng.lognormal(8, .7))
        effort = int(rng.integers(1, 5))
        logit = -1.0 + {"A11": 1.2, "A12": .6, "A13": 0, "A14": -1.0}[r["compte"]] + .02 * (duree - 24) + .3 * (effort - 2.5) \
            + {"A61": .5, "A62": .2, "A63": 0, "A64": -.5, "A65": -.3}[r["epargne"]] + (.6 if r["historique"] in ("A30", "A31") else 0)
        mauvais = rng.random() < 1 / (1 + np.exp(-logit))
        champs = [r["compte"], duree, r["historique"], r["objet"], montant, r["epargne"], r["anciennete_emploi"], effort,
                  rng.choice(["A91", "A92", "A93", "A94"]), r["autres_debiteurs"], int(rng.integers(1, 5)), r["patrimoine"],
                  int(rng.integers(19, 75)), r["autres_credits"], r["logement"], int(rng.integers(1, 4)), r["emploi"],
                  int(rng.integers(1, 3)), rng.choice(["A191", "A192"]), rng.choice(["A201", "A202"]), 2 if mauvais else 1]
        out.append(" ".join(str(c) for c in champs))
    return "\n".join(out) + "\n"
