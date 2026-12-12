"""Faux jeu de transactions au format du vrai (pour les tests et le développement hors ligne)."""
import numpy as np
import pandas as pd


def transactions(n=60_000, taux=0.004, graine=1):
    r = np.random.default_rng(graine)
    y = (r.random(n) < taux).astype(int)
    df = pd.DataFrame({f"V{i}": r.normal(size=n) for i in range(1, 29)})
    for i, d in ((14, -2.5), (12, -1.5), (10, -1.2), (4, 1.4), (17, -1.0)):
        df[f"V{i}"] += d * y * r.uniform(0.3, 1.5, n)
    df.insert(0, "Time", np.sort(r.uniform(0, 172_000, n)))
    df["Amount"] = np.round(np.where(y == 1, r.lognormal(4, 1.5, n), r.lognormal(3, 1.2, n)), 2)
    df["Class"] = y
    df.insert(0, "id", np.arange(n))
    return df
