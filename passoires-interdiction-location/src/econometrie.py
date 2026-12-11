"""Outils économétriques codés en NumPy : effets fixes absorbés, moindres carrés (pondérés),
erreurs-types robustes groupées (clusters), estimation de bunching.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def absorber(df: pd.DataFrame, cols: list[str], groupe: str) -> pd.DataFrame:
    """Retire la moyenne de chaque groupe (théorème de Frisch-Waugh-Lovell) : équivaut à un effet fixe par groupe."""
    return df[cols] - df.groupby(groupe)[cols].transform("mean")


def mco_cluster(X: np.ndarray, y: np.ndarray, clusters: np.ndarray, w: np.ndarray | None = None,
                ddl_absorbes: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Moindres carrés (pondérés si w) et matrice de variance robuste groupée par cluster (correction CR1).
    ddl_absorbes : nombre d'effets fixes déjà retirés par absorber(), pour la correction de petits échantillons."""
    w = np.ones(len(y)) if w is None else np.asarray(w, float)
    Xw = X * w[:, None]
    xtx_inv = np.linalg.pinv(X.T @ Xw)
    beta = xtx_inv @ (Xw.T @ y)
    e = y - X @ beta
    codes, idx = np.unique(clusters, return_inverse=True)
    scores = np.zeros((len(codes), X.shape[1]))
    np.add.at(scores, idx, Xw * e[:, None])
    g, n, k = len(codes), len(y), X.shape[1] + ddl_absorbes
    correction = g / (g - 1) * (n - 1) / max(n - k, 1)
    vcov = xtx_inv @ (scores.T @ scores) @ xtx_inv * correction
    return beta, vcov


def regression_fe(df: pd.DataFrame, y: str, x: list[str], fe: str, cluster: str) -> pd.DataFrame:
    """Régression avec un effet fixe de grande dimension (absorbé) et erreurs groupées. Retourne coef, se, ic."""
    d = df[[y] + x + [fe, cluster]].dropna()
    d = d[d.groupby(fe)[y].transform("size") > 1]           # les groupes d'une seule observation n'apportent rien
    t = absorber(d, [y] + x, fe)
    x = [c for c in x if t[c].abs().max() > 1e-12]          # variables sans variation (ex. trimestre sans vente G)
    beta, vcov = mco_cluster(t[x].to_numpy(float), t[y].to_numpy(float), d[cluster].to_numpy(), ddl_absorbes=d[fe].nunique())
    se = np.sqrt(np.diag(vcov))
    res = pd.DataFrame({"coef": beta, "se": se}, index=x)
    res["ic_bas"], res["ic_haut"] = res["coef"] - 1.96 * res["se"], res["coef"] + 1.96 * res["se"]
    res.attrs["n"], res.attrs["clusters"], res.attrs["vcov"] = len(d), d[cluster].nunique(), vcov
    return res


def combinaison(res: pd.DataFrame, poids: dict[str, float]) -> tuple[float, float]:
    """Combinaison linéaire de coefficients et son erreur-type (ex. décote G au trimestre q = G + G×q)."""
    if any(c not in res.index for c in poids):
        return float("nan"), float("nan")
    a = np.array([poids.get(c, 0.0) for c in res.index])
    return float(a @ res["coef"].to_numpy()), float(np.sqrt(a @ res.attrs["vcov"] @ a))


def discontinuite(x: np.ndarray, y: np.ndarray, seuil: float, h: float, clusters: np.ndarray, donut: float = 0.0,
                  periode: np.ndarray | None = None) -> dict:
    """Régression locale linéaire de part et d'autre du seuil, noyau triangulaire de largeur h.
    Avec periode (0/1), estime aussi la différence de discontinuités entre les deux périodes."""
    c = x - seuil
    m = (np.abs(c) <= h) & ((c < -donut) | (c >= donut)) if donut else (np.abs(c) <= h)
    c, y, g = c[m], y[m], clusters[m]
    w = 1 - np.abs(c) / h
    d = (c >= 0).astype(float)          # l'étiquette supérieure s'applique dès le seuil atteint
    cols = [np.ones_like(c), d, c, d * c]
    if periode is not None:
        p = periode[m].astype(float)
        cols += [p, p * d, p * c, p * d * c]
    beta, vcov = mco_cluster(np.column_stack(cols), y, g, w)
    out = {"saut": beta[1], "se": float(np.sqrt(vcov[1, 1])), "n": int(m.sum())}
    if periode is not None:
        out.update({"saut_periode_1": beta[1] + beta[5], "diff": beta[5], "se_diff": float(np.sqrt(vcov[5, 5]))})
    return out


def comptages(valeurs: np.ndarray, seuil: float, etendue: float = 60) -> tuple[np.ndarray, np.ndarray]:
    """Bins de 1 unité, fermés à gauche : le bin k contient [k, k+1). L'étiquette bascule dès que la valeur
    atteint le seuil (420,0 kWh/m² est déjà classé G), donc le bin du seuil est le premier « au-dessus »."""
    k = np.arange(int(seuil - etendue), int(seuil + etendue))
    v = valeurs[(valeurs >= k[0]) & (valeurs < k[-1] + 1)]
    return k, np.bincount(np.floor(v).astype(int) - k[0], minlength=len(k))[: len(k)].astype(float)


def bunching(valeurs: np.ndarray, seuil: float, fenetre: int = 8, etendue: float = 60, degre: int = 4) -> dict:
    """Estimation de l'excès de masse sous un seuil (méthode de Chetty et al., 2011) : le contrefactuel est un
    polynôme ajusté sur les bins situés hors de la zone [seuil - fenetre, seuil + fenetre)."""
    k, n = comptages(valeurs, seuil, etendue)
    z = (k - seuil) / etendue
    dessous = (k >= seuil - fenetre) & (k < seuil)
    dessus = (k >= seuil) & (k < seuil + fenetre)
    hors = ~(dessous | dessus)
    coefs = np.polyfit(z[hors], n[hors], degre)
    cf = np.clip(np.polyval(coefs, z), 1e-9, None)
    exces, manque = float((n - cf)[dessous].sum()), float((cf - n)[dessus].sum())
    return {"seuil": seuil, "n_fenetre": int(n[dessous | dessus].sum()), "exces": exces, "manque": manque,
            "exces_relatif": exces / float(cf[dessous].sum()), "manque_relatif": manque / float(cf[dessus].sum()),
            "ratio_dessous_dessus": float(n[dessous].sum() / max(n[dessus].sum(), 1)),
            "bins": k.tolist(), "observe": n.astype(int).tolist(), "contrefactuel": np.round(cf, 1).tolist()}


def saut_densite(k: np.ndarray, n: np.ndarray, seuil: int, h: int = 15) -> float:
    """Discontinuité de densité au seuil (test de McCrary, version sur comptages) : droites ajustées sur les
    h bins de chaque côté, prolongées jusqu'au seuil. Retourne ln(densité juste sous / densité juste au-dessus).
    Sans tri autour du seuil, la densité est continue et la valeur est proche de 0."""
    i = int(np.searchsorted(k, seuil))
    if i - h < 0 or i + h > len(k):
        return float("nan")
    xg, yg = k[i - h:i] - seuil, n[i - h:i]
    xd, yd = k[i:i + h] - seuil, n[i:i + h]
    gauche = np.polyval(np.polyfit(xg + 0.5, yg, 1), 0)     # centre des bins [k, k+1)
    droite = np.polyval(np.polyfit(xd + 0.5, yd, 1), 0)
    return float(np.log(max(gauche, 0.5) / max(droite, 0.5)))
