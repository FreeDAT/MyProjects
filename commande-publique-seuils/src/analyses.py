"""Commande publique : les montants des marchés s'entassent-ils juste sous les seuils réglementaires ?

Sous le seuil européen, un acheteur peut passer une procédure adaptée, plus souple ; au-dessus, la procédure
formalisée (appel d'offres) s'impose. Un excès de marchés juste sous le seuil peut venir d'une estimation
« ajustée », d'un découpage du besoin, ou d'une négociation au plus juste.

Identification par seuil mobile : pour les fournitures et services des collectivités, le seuil change tous les
deux ans (214 000 € en 2020-2021, 215 000 € en 2022-2023, 221 000 € en 2024-2025, 216 000 € en 2026-2027). Les
montants ronds (200 000 €, 220 000 €...) attirent les marchés quelle que soit l'année : en comparant la même
fenêtre de montants entre périodes, l'arrondi s'annule et seul l'effet du seuil en vigueur reste.

Analyses :
1. Excès de marchés dans les 3 000 € sous chaque seuil candidat, pour chaque période (la diagonale doit ressortir)
2. Seuil de publicité de 90 000 € comparé aux montants ronds voisins (80 000 € et 100 000 €)
3. Relèvement du seuil de dispense de 40 000 à 60 000 € (1er avril 2026) : combien de marchés ne sont plus publiés ?
4. Concurrence : nombre d'offres reçues juste sous et juste au-dessus du seuil européen (régression sur discontinuité)
5. Acheteurs : combien présentent un excès statistiquement significatif (tests binomiaux, correction de
   Benjamini-Hochberg) ? Résultat agrégé : un indicateur statistique n'est pas une preuve d'irrégularité.

Usage : python src/analyses.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
PERIODES = {"2020-2021": ("2020-01-01", "2021-12-31", 214_000), "2022-2023": ("2022-01-01", "2023-12-31", 215_000),
            "2024-2025": ("2024-01-01", "2025-12-31", 221_000), "2026": ("2026-01-01", "2027-12-31", 216_000)}
FENETRE = 3_000


def periode(d: pd.Series) -> pd.Series:
    out = pd.Series(None, index=d.index, dtype=object)
    for nom, (debut, fin, _) in PERIODES.items():
        out[(d >= debut) & (d <= fin)] = nom
    return out


def seuil_en_vigueur(d: pd.Series) -> pd.Series:
    return periode(d).map({k: v[2] for k, v in PERIODES.items()})


# ---------- 1. Seuil mobile ----------
def part_fenetre(montants: np.ndarray, c: float, w: float = FENETRE, contexte: float = 40_000) -> float:
    """Part des marchés situés dans [c - w, c) parmi ceux de [c - contexte, c + contexte)."""
    ctx = montants[(montants >= c - contexte) & (montants < c + contexte)]
    return float(((ctx >= c - w) & (ctx < c)).mean()) if len(ctx) else float("nan")


def seuil_mobile(fs: pd.DataFrame) -> pd.DataFrame:
    """Lignes : périodes ; colonnes : seuils candidats. Valeur : excès relatif de la part juste sous le montant c
    par rapport aux périodes dont le seuil en vigueur est éloigné de c (où ce montant n'est pas un seuil)."""
    candidats = sorted({v[2] for v in PERIODES.values()})
    parts = pd.DataFrame({c: {p: part_fenetre(g["montant"].to_numpy(), c) for p, g in fs.groupby("periode")} for c in candidats})
    exces = parts.copy()
    for c in candidats:
        # référence : périodes dont le seuil est loin de c (214, 215 et 216 k€ sont trop proches pour se servir de témoins)
        autres = [q for q in parts.index if abs(PERIODES[q][2] - c) > FENETRE]
        for p in parts.index:
            exces.loc[p, c] = parts.loc[p, c] / parts.loc[[q for q in autres if q != p], c].mean() - 1
    return parts, exces


def bootstrap_seuil_mobile(fs: pd.DataFrame, n: int = 200, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    fs = fs[fs["montant"].between(170_000, 265_000)]          # seuls ces montants entrent dans le calcul
    diag = []
    for _ in range(n):
        e = fs.sample(len(fs), replace=True, random_state=int(rng.integers(1e9)))
        _, ex = seuil_mobile(e)
        diag.append({p: ex.loc[p, PERIODES[p][2]] for p in ex.index})
    return pd.DataFrame(diag).quantile([0.025, 0.975]).T.rename(columns={0.025: "ic_bas", 0.975: "ic_haut"})


# ---------- 2. Seuil de publicité de 90 000 € ----------
def ratio_sous_dessus(montants: np.ndarray, c: float, w: float = FENETRE) -> dict:
    sous, dessus = int(((montants >= c - w) & (montants < c)).sum()), int(((montants >= c) & (montants < c + w)).sum())
    return {"seuil": c, "sous": sous, "dessus": dessus, "ratio": sous / max(dessus, 1)}


# ---------- 3. Relèvement du seuil de dispense ----------
def releve_dispense(fs: pd.DataFrame) -> dict:
    """Marchés publiés par mois, entre 40 et 60 k€ (concernés) et entre 60 et 80 k€ (témoin), avant / après le 1er avril 2026."""
    m = fs[(fs["date"] >= "2025-04-01") & (fs["date"] < "2026-12-01")].copy()
    m["tranche"] = np.select([m["montant"].between(40_000, 59_999.99), m["montant"].between(60_000, 79_999.99)], ["40-60 k€", "60-80 k€"], None)
    m = m.dropna(subset=["tranche"])
    m["mois"] = m["date"].dt.to_period("M").astype(str)
    serie = m.groupby(["mois", "tranche"]).size().unstack(fill_value=0)
    avant, apres = serie.loc[serie.index < "2026-04"], serie.loc[serie.index >= "2026-04"]
    variation = apres.mean() / avant.mean() - 1
    return {"serie": serie.reset_index().to_dict("list"), "variation_40_60": float(variation.get("40-60 k€", np.nan)),
            "variation_60_80_temoin": float(variation.get("60-80 k€", np.nan)),
            "difference_de_differences": float(variation.get("40-60 k€", np.nan) - variation.get("60-80 k€", np.nan)),
            "mois_avant": int(len(avant)), "mois_apres": int(len(apres))}


# ---------- 4. Concurrence de part et d'autre du seuil ----------
def concurrence(fs: pd.DataFrame, h: float = 60_000) -> dict:
    d = fs.dropna(subset=["offres", "seuil"]).copy()
    d = d[d["offres"].between(1, 100)]
    x = (d["montant"] - d["seuil"]).to_numpy()
    m = np.abs(x) <= h
    x, d = x[m], d[m]
    out = {}
    for nom, y in (("offre_unique", (d["offres"] == 1).astype(float).to_numpy()), ("nombre_offres", d["offres"].to_numpy(float))):
        w = 1 - np.abs(x) / h
        D = (x >= 0).astype(float)
        X = np.column_stack([np.ones_like(x), D, x, D * x])
        Xw = X * w[:, None]
        inv = np.linalg.pinv(X.T @ Xw)
        b = inv @ (Xw.T @ y)
        e = y - X @ b
        v = inv @ ((Xw * e[:, None] ** 2).T @ X) @ inv
        out[nom] = {"saut": float(b[1]), "se": float(np.sqrt(v[1, 1])), "sous_le_seuil": float(b[0]), "n": int(len(y))}
    out["par_procedure"] = d.assign(unique=(d["offres"] == 1)).groupby("procedure").agg(marches=("unique", "size"), part_offre_unique=("unique", "mean"),
                                                                                       offres_medianes=("offres", "median")).query("marches >= 200").round(3).reset_index().to_dict("records")
    return out


# ---------- 5. Acheteurs ----------
def acheteurs(fs: pd.DataFrame, min_marches: int = 15, alpha: float = 0.05) -> dict:
    """Pour chaque acheteur : marchés dans la fenêtre de 40 k€ autour du seuil en vigueur ; part juste sous le seuil
    comparée à la part attendue (mêmes fenêtres, périodes où ce n'était pas un seuil). Tests binomiaux, puis
    correction de Benjamini-Hochberg pour les tests multiples."""
    d = fs.dropna(subset=["seuil"]).copy()
    d["ecart"] = d["montant"] - d["seuil"]
    d = d[d["ecart"].between(-40_000, 39_999)]
    d["sous"] = d["ecart"].between(-FENETRE, -0.01)
    parts, _ = seuil_mobile(fs)
    attendu = float(np.mean([parts.loc[[q for q in parts.index if abs(PERIODES[q][2] - c) > FENETRE], c].mean() for c in parts.columns]))
    g = d.groupby("acheteur_id").agg(n=("sous", "size"), k=("sous", "sum"))
    g = g[g["n"] >= min_marches]
    g["p"] = [binomtest(int(k), int(n), attendu, alternative="greater").pvalue for k, n in zip(g["k"], g["n"])]
    p = g["p"].sort_values()
    rang = np.arange(1, len(p) + 1)
    seuil_bh = (p.to_numpy() <= alpha * rang / len(p))
    k_max = rang[seuil_bh].max() if seuil_bh.any() else 0
    signales = set(p.index[:k_max])
    return {"part_attendue_sous_le_seuil": attendu, "acheteurs_testes": int(len(g)), "acheteurs_signales": len(signales),
            "part_marches_des_signales": float(g.loc[list(signales), "n"].sum() / g["n"].sum()) if signales else 0.0,
            "part_moyenne_sous_seuil_signales": float(g.loc[list(signales), "k"].sum() / g.loc[list(signales), "n"].sum()) if signales else None}


def main() -> None:
    OUT.mkdir(exist_ok=True); DOCS.mkdir(exist_ok=True)
    d = pd.read_csv(DATA / "marches.csv.gz", parse_dates=["date"], dtype={"acheteur_id": str, "cpv2": str, "lieuexecution_code": str})
    d["periode"] = periode(d["date"])
    d["seuil"] = seuil_en_vigueur(d["date"])
    fs = d[(d["categorie"] == "fournitures et services") & d["periode"].notna()]
    parts, exces = seuil_mobile(fs)
    ic = bootstrap_seuil_mobile(fs)
    histo = {p: np.histogram(g["montant"], bins=np.arange(180_000, 250_001, 1_000))[0].tolist() for p, g in fs.groupby("periode")}
    res = {"marches": int(len(d)), "fournitures_services": int(len(fs)), "periodes": {k: {"seuil": v[2], "marches": int((fs["periode"] == k).sum())} for k, v in PERIODES.items()},
           "seuil_mobile_parts": parts.round(5).to_dict("index"), "seuil_mobile_exces": exces.round(4).to_dict("index"),
           "seuil_mobile_diagonale": {p: {"exces": float(exces.loc[p, PERIODES[p][2]]), **ic.loc[p].round(4).to_dict()} for p in exces.index},
           "publicite_90k": [ratio_sous_dessus(fs["montant"].to_numpy(), c) for c in (80_000, 90_000, 100_000)],
           "releve_dispense_2026": releve_dispense(fs), "concurrence": concurrence(fs), "acheteurs": acheteurs(fs),
           "histogramme_180_250k": {"bornes": list(range(180_000, 250_000, 1_000)), "periodes": histo}}
    strict = lambda t: re.sub(r"\b(NaN|-?Infinity)\b", "null", t)          # JSON valide pour le navigateur  # noqa: E731
    (OUT / "resultats.json").write_text(strict(json.dumps(res, ensure_ascii=False, indent=2, default=float)))
    (DOCS / "donnees.json").write_text(strict(json.dumps(res, ensure_ascii=False, separators=(",", ":"), default=float)))
    print(exces.round(3).to_string())
    print(json.dumps({k: res[k] for k in ("seuil_mobile_diagonale", "publicite_90k", "acheteurs")}, indent=1, ensure_ascii=False, default=float))
    print({k: v for k, v in res["releve_dispense_2026"].items() if k != "serie"}, res["concurrence"]["offre_unique"], res["concurrence"]["nombre_offres"])


if __name__ == "__main__":
    main()
