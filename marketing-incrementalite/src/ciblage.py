"""Qui cibler, et jusqu'où ? Courbes d'effet cumulé de la publicité selon trois façons de choisir les internautes.

- « uplift » : les internautes dont la publicité change le plus le comportement d'après le DR-learner
  (et, pour comparaison, d'après la simple différence des deux modèles μ1 − μ0) ;
- « propension » : ceux qui ont le plus de chances d'acheter avec publicité, μ1 (ce que font la plupart des ciblages) ;
- « hasard ».
L'effet des internautes retenus est mesuré sur les résultats réels, par pondération inverse de la probabilité
d'appartenir au groupe publicité (estimateur de Horvitz-Thompson), sans utiliser les modèles d'effet eux-mêmes.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
POINTS = np.linspace(0, 1, 101)
GRAINE = 2026


def contributions(y: np.ndarray, t: np.ndarray, e: np.ndarray) -> np.ndarray:
    """Contribution de chaque internaute à l'effet total (Horvitz-Thompson) : sa somme sur un groupe estime
    le nombre de résultats supplémentaires dus à la publicité dans ce groupe."""
    e = np.clip(e, 0.01, 0.99)
    return t * y / e - (1 - t) * y / (1 - e)


def courbe(score: np.ndarray, z: np.ndarray, points=POINTS) -> tuple[np.ndarray, np.ndarray]:
    """Effet cumulé (pour un million d'internautes) en ciblant la part φ des internautes au score le plus élevé."""
    o = np.argsort(-score, kind="stable")
    cum = np.concatenate([[0.0], np.cumsum(z[o])])
    cum2 = np.concatenate([[0.0], np.cumsum(z[o] ** 2)])
    k = np.round(points * len(z)).astype(int)
    n = len(z)
    effet = cum[k] / n * 1e6
    m = np.where(k > 0, cum[k] / np.maximum(k, 1), 0)
    var = np.where(k > 1, (cum2[k] - k * m ** 2), 0)
    return effet, np.sqrt(var) / n * 1e6


def deciles(score: np.ndarray, z: np.ndarray, n: int = 10) -> list[dict]:
    o = np.argsort(-score, kind="stable")
    groupes = np.array_split(o, n)
    return [{"decile": i + 1, "effet_observe": float(z[g].mean()), "effet_prevu": float(score[g].mean()),
             "se": float(z[g].std(ddof=1) / np.sqrt(len(g)))} for i, g in enumerate(groupes)]


def acquis(score: np.ndarray, y: np.ndarray, t: np.ndarray, part: float = 0.1) -> dict:
    """Dans les internautes retenus : taux d'achat avec et sans publicité, part des achats qui auraient eu lieu de toute façon."""
    k = int(part * len(y))
    sel = np.zeros(len(y), bool)
    sel[np.argsort(-score, kind="stable")[:k]] = True
    pt, pc = y[sel & (t == 1)].mean(), y[sel & (t == 0)].mean()
    return {"taux_avec_pub": float(pt), "taux_sans_pub": float(pc), "part_acquise": float(pc / pt) if pt else None}


def main() -> None:
    df = pd.read_parquet(DATA / "criteo.parquet", columns=["treatment", "visit", "conversion"])
    P = pd.read_parquet(DATA / "predictions.parquet")
    t, e = df.treatment.to_numpy(), P.e.to_numpy().astype(np.float64)
    hasard = np.random.default_rng(GRAINE).random(len(t))
    scores = {"uplift_visite": P.tau_visite.to_numpy(), "uplift_achat": P.tau_achat.to_numpy(),
              "deux_modeles_visite": (P.mu1_visite - P.mu0_visite).to_numpy(), "deux_modeles_achat": (P.mu1_achat - P.mu0_achat).to_numpy(),
              "propension_achat": P.mu1_achat.to_numpy(), "propension_visite": P.mu1_visite.to_numpy(), "hasard": hasard}
    res = {"points": POINTS.round(3).tolist(), "resultats": {}}
    for nom, col in (("visite", "visit"), ("achat", "conversion")):
        y = df[col].to_numpy().astype(np.float64)
        z = contributions(y, t, e)
        r = {"total_pour_un_million": float(z.mean() * 1e6), "courbes": {}, "deciles": {}, "acquis_10": {}}
        for s, v in scores.items():
            eff, se = courbe(v, z)
            r["courbes"][s] = {"effet": eff.round(2).tolist(), "se": se.round(2).tolist(),
                               "part_effet_30": float(eff[30] / eff[-1]), "part_effet_10": float(eff[10] / eff[-1]),
                               "gain_aire": float(np.mean(eff - POINTS * eff[-1]) / eff[-1])}
            if s != "hasard" and not s.startswith("deux_modeles"):
                r["deciles"][s] = deciles(v, z)
                r["acquis_10"][s] = acquis(v, y, t)
        res["resultats"][nom] = r
    OUT.mkdir(exist_ok=True)
    (OUT / "ciblage.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    exp = json.loads((OUT / "experience.json").read_text())
    resume = {"experience": exp, "ciblage": res}
    (OUT / "resultats.json").write_text(json.dumps({"experience": exp, "ciblage": {
        k: {"total_pour_un_million": v["total_pour_un_million"], "acquis_10": v["acquis_10"],
            "courbes": {s: {m: c[m] for m in ("part_effet_10", "part_effet_30", "gain_aire")} for s, c in v["courbes"].items()}}
        for k, v in res["resultats"].items()}}, ensure_ascii=False, indent=1))
    DOCS.mkdir(exist_ok=True)
    (DOCS / "donnees.json").write_text(json.dumps(resume, ensure_ascii=False, separators=(",", ":")))
    for k, v in res["resultats"].items():
        print(k, round(v["total_pour_un_million"]), {s: (round(c["part_effet_10"], 3), round(c["part_effet_30"], 3), round(c["gain_aire"], 3)) for s, c in v["courbes"].items()})
        print(" acquis", {s: (round(a["taux_avec_pub"], 4), round(a["taux_sans_pub"], 4), a["part_acquise"] and round(a["part_acquise"], 2)) for s, a in v["acquis_10"].items()})


if __name__ == "__main__":
    main()
