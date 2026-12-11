"""Îlots de chaleur et inégalités : les habitants les plus modestes vivent-ils dans les quartiers les plus chauds ?

1. Gradient : écart de température de surface selon le décile de niveau de vie des habitants
2. Exposition : température moyenne vécue par les 20 % les plus modestes, les 20 % les plus aisés,
   les 65 ans ou plus et les enfants de moins de 4 ans
3. Explication : l'écart lié au revenu disparaît-il une fois pris en compte la végétation, le bâti,
   le relief et la distance à la mer ? (moindres carrés pondérés par la population, erreurs groupées par
   carreau de 1 km, autocorrélation spatiale des résidus mesurée par l'indice de Moran)
4. Priorités : carreaux à la fois parmi les plus chauds et les plus pauvres, et effet associé à plus de végétation

Usage : python src/inegalites.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
POP_MIN = 20                        # carreaux d'au moins 20 habitants


# ---------- Préparation ----------
def preparer(d: pd.DataFrame, eau_xy: np.ndarray | None = None) -> pd.DataFrame:
    d = d[(d["ind"] >= POP_MIN) & d["ecart_temperature"].notna() & d["ndvi"].notna()].copy()
    d["pop"] = d["ind"]
    d["niveau_vie"] = d["ind_snv"] / d["ind"]
    d["part_pauvres"] = (d["men_pauv"] / d["men"]).clip(0, 1)
    d["part_65p"] = ((d["ind_65_79"] + d["ind_80p"]) / d["ind"]).clip(0, 1)
    d["part_0_3"] = (d["ind_0_3"] / d["ind"]).clip(0, 1)
    logements = d[[c for c in d.columns if c.startswith("log_") and c != "log_soc"]].sum(axis=1)
    d["part_logement_social"] = (d["log_soc"] / logements.where(logements > 0)).clip(0, 1)
    d["commune"] = d["lcog_geo"].astype(str).str[:5]
    d["x"], d["y"] = d["x3035"] + 100, d["y3035"] + 100          # centre du carreau
    if eau_xy is not None and len(eau_xy):
        d["distance_eau_km"] = cKDTree(eau_xy).query(np.c_[d["x"], d["y"]])[0] / 1000
    return d.reset_index(drop=True)


def quantiles_ponderes(v: pd.Series, w: pd.Series, q: int) -> pd.Series:
    """Rang en quantiles d'individus (et non de carreaux) : chaque carreau pèse son nombre d'habitants."""
    o = v.sort_values()
    cum = w.loc[o.index].cumsum() / w.sum()
    return pd.Series(np.minimum((cum * q).apply(np.ceil), q).astype(int), index=o.index).reindex(v.index)


# ---------- 1-2. Gradient et exposition ----------
def gradient(d: pd.DataFrame, bootstrap: int = 300, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    d = d.assign(decile=quantiles_ponderes(d["niveau_vie"], d["pop"], 10))
    point = d.groupby("decile").apply(lambda g: np.average(g["ecart_temperature"], weights=g["pop"]), include_groups=False)
    blocs = d["idcar_1km"].unique()
    sims = []
    par_bloc = {b: g for b, g in d.groupby("idcar_1km")}
    for _ in range(bootstrap):          # bootstrap par blocs de 1 km, pour respecter la dépendance spatiale
        e = pd.concat([par_bloc[b] for b in rng.choice(blocs, len(blocs))])
        sims.append(e.groupby("decile").apply(lambda g: np.average(g["ecart_temperature"], weights=g["pop"]), include_groups=False))
    s = pd.DataFrame(sims)
    out = pd.DataFrame({"ecart_moyen": point, "ic_bas": s.quantile(0.025), "ic_haut": s.quantile(0.975)})
    out["niveau_vie_median"] = d.groupby("decile").apply(lambda g: g["niveau_vie"].median(), include_groups=False)
    out["habitants"] = d.groupby("decile")["pop"].sum()
    return out.reset_index()


def expositions(d: pd.DataFrame) -> dict:
    q = quantiles_ponderes(d["niveau_vie"], d["pop"], 5)
    moy = lambda m, w: float(np.average(d.loc[m, "ecart_temperature"], weights=w[m]))   # noqa: E731
    tous = d["pop"] > 0
    return {"ensemble": moy(tous, d["pop"]),
            "20_pct_plus_modestes": moy(q == 1, d["pop"]), "20_pct_plus_aises": moy(q == 5, d["pop"]),
            "65_ans_et_plus": float(np.average(d["ecart_temperature"], weights=d["pop"] * d["part_65p"])),
            "moins_de_4_ans": float(np.average(d["ecart_temperature"], weights=d["pop"] * d["part_0_3"]))}


# ---------- 3. Régressions ----------
def mcp_cluster(X: np.ndarray, y: np.ndarray, w: np.ndarray, g: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Moindres carrés pondérés, erreurs robustes groupées (CR1). Retourne coefficients, erreurs-types, résidus."""
    Xw = X * w[:, None]
    inv = np.linalg.pinv(X.T @ Xw)
    b = inv @ (Xw.T @ y)
    e = y - X @ b
    codes, idx = np.unique(g, return_inverse=True)
    s = np.zeros((len(codes), X.shape[1]))
    np.add.at(s, idx, Xw * e[:, None])
    n, k, G = len(y), X.shape[1], len(codes)
    v = inv @ (s.T @ s) @ inv * G / (G - 1) * (n - 1) / (n - k)
    return b, np.sqrt(np.diag(v)), e


def moran(valeurs: np.ndarray, xy: np.ndarray, k: int = 8) -> float:
    """Indice de Moran avec les k plus proches voisins (poids normalisés en ligne)."""
    _, idx = cKDTree(xy).query(xy, k + 1)
    z = valeurs - valeurs.mean()
    retard = z[idx[:, 1:]].mean(axis=1)
    return float((z * retard).sum() / (z ** 2).sum())


def regressions(d: pd.DataFrame) -> dict:
    d = d.dropna(subset=["altitude", "ndbi", "distance_eau_km"]).copy()
    d["log_nv"] = np.log(d["niveau_vie"])
    sd = d["log_nv"].std()
    d["revenu_z"] = (d["log_nv"] - d["log_nv"].mean()) / sd
    d["log_densite"] = np.log(d["pop"])
    modeles = {"revenu seul": ["revenu_z"],
               "+ végétation et bâti": ["revenu_z", "ndvi", "ndbi"],
               "+ relief, mer, densité": ["revenu_z", "ndvi", "ndbi", "altitude", "distance_eau_km", "log_densite"]}
    res, y, w, g = {}, d["ecart_temperature"].to_numpy(), d["pop"].to_numpy(float), d["idcar_1km"].to_numpy()
    xy = np.c_[d["x"], d["y"]]
    for nom, cols in modeles.items():
        X = np.column_stack([np.ones(len(d))] + [d[c].to_numpy(float) for c in cols])
        b, se, e = mcp_cluster(X, y, w, g)
        res[nom] = {"coefficients": {c: {"coef": float(b[i + 1]), "se": float(se[i + 1])} for i, c in enumerate(cols)},
                    "r2": float(1 - np.average(e ** 2, weights=w) / np.average((y - np.average(y, weights=w)) ** 2, weights=w)),
                    "moran_residus": moran(e, xy)}
    # Comparaison à l'intérieur d'une même commune (ou d'un même arrondissement de Marseille) : effets fixes
    # absorbés par moyennes pondérées, erreurs groupées par commune
    cols = modeles["+ relief, mer, densité"]
    m = d[["ecart_temperature"] + cols + ["commune", "pop"]].copy()
    for c in ["ecart_temperature"] + cols:
        m[c] = m[c] - (m[c] * m["pop"]).groupby(m["commune"]).transform("sum") / m["pop"].groupby(m["commune"]).transform("sum")
    b, se, e = mcp_cluster(m[cols].to_numpy(float), m["ecart_temperature"].to_numpy(), w, d["commune"].to_numpy())
    res["+ comparaison dans la même commune"] = {"coefficients": {c: {"coef": float(b[i]), "se": float(se[i])} for i, c in enumerate(cols)},
                                                "r2_intra": float(1 - np.average(e ** 2, weights=w) / np.average(m["ecart_temperature"] ** 2, weights=w)),
                                                "moran_residus": moran(e, xy), "communes": int(d["commune"].nunique())}
    res["moran_temperature"] = moran(y, xy)
    res["n_carreaux"] = int(len(d))
    res["note"] = "revenu_z : +1 écart-type de log(niveau de vie) ; ndvi : +1 point d'indice (0 à 1)"
    return res


# ---------- 4. Priorités ----------
def priorites(d: pd.DataFrame, coef_ndvi: float, se_ndvi: float, communes: dict) -> dict:
    chaud = quantiles_ponderes(d["ecart_temperature"], d["pop"], 5) == 5
    pauvre = quantiles_ponderes(d["niveau_vie"], d["pop"], 5) == 1
    p = d[chaud & pauvre].copy()
    p["nom_commune"] = p["commune"].map(communes).fillna(p["commune"])
    gain = -coef_ndvi * 0.1
    zones = (p.groupby("nom_commune").agg(carreaux=("pop", "size"), habitants=("pop", "sum"),
                                           ecart_moyen=("ecart_temperature", "mean"), ndvi_moyen=("ndvi", "mean"))
             .sort_values("habitants", ascending=False).round(3).reset_index())
    return {"carreaux": int(len(p)), "habitants": int(p["pop"].sum()),
            "habitants_65_ans_et_plus": int((p["pop"] * p["part_65p"]).sum()),
            "enfants_moins_de_4_ans": int((p["pop"] * p["part_0_3"]).sum()),
            "part_population_zone": float(p["pop"].sum() / d["pop"].sum()),
            "ndvi_moyen_priorites": float(np.average(p["ndvi"], weights=p["pop"])),
            "ndvi_moyen_ensemble": float(np.average(d["ndvi"], weights=d["pop"])),
            "refroidissement_associe_ndvi_plus_0_1": {"degres": float(gain), "ic_bas": float(-(coef_ndvi + 1.96 * se_ndvi) * 0.1),
                                                     "ic_haut": float(-(coef_ndvi - 1.96 * se_ndvi) * 0.1)},
            "par_commune": zones.head(15).to_dict("records"), "ids": p["idcar_200m"].tolist()}


def main() -> None:
    OUT.mkdir(exist_ok=True); DOCS.mkdir(exist_ok=True)
    brut = pd.read_csv(DATA / "carreaux.csv.gz", dtype={"lcog_geo": str})
    r = np.load(DATA / "rasters.npz")
    eau = r["eau"]
    a, _, c, _, e, f = r["transform"]
    lig, col = np.nonzero(eau)
    from pyproj import Transformer
    ux, uy = c + (col + 0.5) * a, f + (lig + 0.5) * e
    ex, ey = Transformer.from_crs("EPSG:32631", "EPSG:3035", always_xy=True).transform(ux, uy)
    d = preparer(brut, np.c_[ex, ey])
    communes = pd.read_csv(ROOT / "ref" / "communes_13.csv", dtype=str).set_index("code_commune")["nom"].to_dict()
    gr = gradient(d)
    reg = regressions(d)
    complet = reg["+ relief, mer, densité"]["coefficients"]
    res = {"carreaux": int(len(d)), "habitants": int(d["pop"].sum()),
           "scenes": json.loads((DATA / "scenes.json").read_text())["dates"],
           "gradient": gr.round(3).to_dict("records"), "expositions": expositions(d), "regressions": reg,
           "priorites": priorites(d, complet["ndvi"]["coef"], complet["ndvi"]["se"], communes)}
    res["ecart_decile_1_vs_10"] = float(gr.iloc[0]["ecart_moyen"] - gr.iloc[-1]["ecart_moyen"])
    ids = set(res["priorites"].pop("ids"))
    (OUT / "resultats.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    carte = d.assign(prioritaire=d["idcar_200m"].isin(ids))
    cols = ["x", "y", "pop", "ecart_temperature", "niveau_vie", "ndvi", "part_65p", "prioritaire", "commune"]
    carte[cols].round({"ecart_temperature": 2, "niveau_vie": 0, "ndvi": 3, "part_65p": 3}).to_csv(OUT / "carreaux.csv.gz", index=False)
    (DOCS / "donnees.json").write_text(json.dumps({"resultats": res, "communes": communes,
                                                   "carreaux": carte[cols].round({"ecart_temperature": 2, "niveau_vie": 0, "ndvi": 3, "part_65p": 3})
                                                   .assign(prioritaire=lambda x: x["prioritaire"].astype(int)).values.tolist()},
                                                  ensure_ascii=False, separators=(",", ":"), default=float))
    print(json.dumps({k: res[k] for k in ("carreaux", "habitants", "expositions", "ecart_decile_1_vs_10")}, indent=1, ensure_ascii=False))
    print(json.dumps(reg, indent=1, ensure_ascii=False)[:2500])


if __name__ == "__main__":
    main()
