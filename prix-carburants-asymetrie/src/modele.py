"""Transmission asymétrique des coûts aux prix (« rockets and feathers », Bacon 1991 ; Borenstein et al. 1997).

Modèle à retards échelonnés sur données journalières :
    Δp_t = a + Σ_{i=0..K} (β⁺_i Δc⁺_{t-i} + β⁻_i Δc⁻_{t-i}) + ε_t
où Δc⁺ = max(Δc, 0) et Δc⁻ = min(Δc, 0). La transmission cumulée d'une hausse au bout de h jours vaut
CPF⁺(h) = Σ_{i≤h} β⁺_i (idem pour une baisse). Il y a asymétrie si CPF⁺(h) > CPF⁻(h).
Erreurs-types de Newey-West (autocorrélation et hétéroscédasticité).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TVA = 1.20


def hors_tva(prix_ttc_euros: pd.Series) -> pd.Series:
    """Les taxes fixes par litre (TICPE) disparaissent dans les variations ; seule la TVA (20 %) les multiplie."""
    return prix_ttc_euros / TVA * 100


def matrice_retards(dc: np.ndarray, k: int) -> np.ndarray:
    plus, moins = np.maximum(dc, 0), np.minimum(dc, 0)
    n = len(dc)
    cols = [np.ones(n)]
    for serie in (plus, moins):
        for i in range(k + 1):
            cols.append(np.r_[np.full(i, np.nan), serie[: n - i]])
    return np.column_stack(cols)


def newey_west(X: np.ndarray, e: np.ndarray, lags: int) -> np.ndarray:
    n, _ = X.shape
    xtx_inv = np.linalg.inv(X.T @ X)
    u = X * e[:, None]
    s = u.T @ u
    for l in range(1, lags + 1):
        w = 1 - l / (lags + 1)
        g = u[l:].T @ u[:-l]
        s += w * (g + g.T)
    return xtx_inv @ s @ xtx_inv


def transmission(prix: pd.Series, cout: pd.Series, k: int = 42, lags_nw: int = 14) -> dict:
    """prix et cout en c€/L hors TVA, indexés par jour. Retourne les CPF et leur différence avec IC à 95 %."""
    d = pd.concat({"p": prix, "c": cout}, axis=1).dropna()
    dp, dc = d["p"].diff().to_numpy(), d["c"].diff().to_numpy()
    X = matrice_retards(dc, k)
    ok = ~np.isnan(X).any(axis=1) & ~np.isnan(dp)
    X, y = X[ok], dp[ok]
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ beta
    v = newey_west(X, e, lags_nw)
    lignes = []
    for h in range(k + 1):
        a_plus = np.zeros(len(beta)); a_plus[1:h + 2] = 1
        a_moins = np.zeros(len(beta)); a_moins[k + 2:k + 3 + h] = 1
        diff = a_plus - a_moins
        lignes.append({"jour": h, "hausse": a_plus @ beta, "se_hausse": float(np.sqrt(a_plus @ v @ a_plus)),
                       "baisse": a_moins @ beta, "se_baisse": float(np.sqrt(a_moins @ v @ a_moins)),
                       "ecart": diff @ beta, "se_ecart": float(np.sqrt(diff @ v @ diff))})
    cpf = pd.DataFrame(lignes)
    for c in ("hausse", "baisse", "ecart"):
        cpf[f"{c}_bas"], cpf[f"{c}_haut"] = cpf[c] - 1.96 * cpf[f"se_{c}"], cpf[c] + 1.96 * cpf[f"se_{c}"]
    r2 = 1 - e.var() / y.var()
    return {"cpf": cpf, "beta": beta, "r2": float(r2), "n": int(len(y)), "k": k}


def demi_vie(cpf: pd.Series, total: float | None = None) -> int | None:
    """Premier jour où la moitié de la transmission finale est atteinte."""
    total = cpf.iloc[-1] if total is None else total
    atteint = np.nonzero(np.abs(cpf.to_numpy()) >= abs(total) / 2)[0]
    return int(atteint[0]) if len(atteint) else None


def surcout_asymetrie(prix: pd.Series, cout: pd.Series, res: dict) -> pd.Series:
    """Écart de prix dû à la lenteur des baisses : on rejoue les baisses de coût avec la réponse estimée, puis avec
    le profil temporel des hausses (même transmission finale, seul le rythme change). La différence cumulée,
    en c€/L, est le supplément payé pendant que les baisses tardent à arriver à la pompe."""
    d = pd.concat({"p": prix, "c": cout}, axis=1).dropna()
    dc = d["c"].diff().fillna(0).to_numpy()
    k, b = res["k"], res["beta"]
    X = np.nan_to_num(matrice_retards(dc, k))
    reel = X[:, k + 2:] @ b[k + 2:]                     # contribution des baisses, réponse estimée
    profil = b[1:k + 2] * (b[k + 2:].sum() / b[1:k + 2].sum())
    symetrique = X[:, k + 2:] @ profil                  # mêmes baisses, au rythme des hausses
    return pd.Series(np.cumsum(reel - symetrique), index=d.index)
