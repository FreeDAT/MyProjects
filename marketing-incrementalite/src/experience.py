"""Lecture du test A/B : ce que la publicité a réellement changé.

1. Contrôles de validité : répartition des groupes conforme au plan (test du khi-deux), équilibre des variables
   mesurées avant le test (différences standardisées).
2. Effet moyen de la publicité sur la visite et l'achat (« intention de traiter »), avec intervalle de confiance.
3. Ajustement sur les variables d'avant test : réduction de variance (CUPED avec une prévision par gradient boosting
   en validation croisée, dite CUPAC) et estimateur doublement robuste (AIPW), qui corrige aussi un éventuel
   déséquilibre entre les groupes.
4. Effet sur les internautes réellement exposés : seuls 3,6 % du groupe publicité ont vu une annonce ; l'effet sur eux
   s'obtient en divisant l'effet moyen par ce taux (variable instrumentale), et non en comparant exposés et non exposés.
5. Puissance : taille d'échantillon nécessaire pour détecter un effet donné.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "outputs"
VARIABLES = [f"f{i}" for i in range(12)]
PART_PREVUE = 0.85          # part du groupe publicité prévue par le plan du test
GRAINE = 2026
Z95 = stats.norm.ppf(0.975)


def charger(colonnes=None) -> pd.DataFrame:
    return pd.read_parquet(DATA / "criteo.parquet", columns=colonnes)


def srm(n_traite: int, n_total: int, part: float = PART_PREVUE) -> dict:
    """Écart de répartition entre groupes (sample ratio mismatch) : khi-deux à un degré de liberté."""
    attendu = np.array([n_total * part, n_total * (1 - part)])
    obs = np.array([n_traite, n_total - n_traite])
    chi2 = float(((obs - attendu) ** 2 / attendu).sum())
    return {"part_observee": n_traite / n_total, "part_prevue": part, "chi2": chi2, "p_valeur": float(stats.chi2.sf(chi2, 1))}


def equilibre(X: np.ndarray, t: np.ndarray) -> list[float]:
    """Différence standardisée des moyennes de chaque variable entre les deux groupes."""
    a, b = X[t == 1], X[t == 0]
    return [float((a[:, j].mean() - b[:, j].mean()) / np.sqrt((a[:, j].var() + b[:, j].var()) / 2)) for j in range(X.shape[1])]


def effet(y: np.ndarray, t: np.ndarray) -> dict:
    """Différence de taux entre groupes, intervalle de Wald, effet relatif (intervalle par la méthode delta)."""
    y1, y0 = y[t == 1], y[t == 0]
    p1, p0 = y1.mean(), y0.mean()
    se = np.sqrt(y1.var(ddof=1) / len(y1) + y0.var(ddof=1) / len(y0))
    d = p1 - p0
    se_rel = np.sqrt((y1.var(ddof=1) / len(y1)) / p0 ** 2 + (p1 ** 2 / p0 ** 4) * (y0.var(ddof=1) / len(y0)))
    return {"taux_publicite": float(p1), "taux_temoin": float(p0), "ecart": float(d), "ic": [float(d - Z95 * se), float(d + Z95 * se)],
            "se": float(se), "relatif": float(d / p0), "ic_relatif": [float(d / p0 - Z95 * se_rel), float(d / p0 + Z95 * se_rel)],
            "p_valeur": float(2 * stats.norm.sf(abs(d / se)))}


def aipw(y: np.ndarray, t: np.ndarray, mu1: np.ndarray, mu0: np.ndarray, e: np.ndarray) -> dict:
    """Estimateur doublement robuste de l'effet moyen : correct si le modèle de résultat OU celui de propension l'est."""
    e = np.clip(e, 0.01, 0.99)
    psi = mu1 - mu0 + t * (y - mu1) / e - (1 - t) * (y - mu0) / (1 - e)
    d, se = psi.mean(), psi.std(ddof=1) / np.sqrt(len(y))
    base = float(np.mean(mu0 + (1 - t) * (y - mu0) / (1 - e)))
    return {"ecart": float(d), "ic": [float(d - Z95 * se), float(d + Z95 * se)], "se": float(se), "taux_temoin_ajuste": base,
            "relatif": float(d / base), "p_valeur": float(2 * stats.norm.sf(abs(d / se)))}


def cupac(y: np.ndarray, t: np.ndarray, pred: np.ndarray) -> dict:
    """CUPED avec une covariable prévue : y_ajusté = y − θ (ŷ − moyenne de ŷ), θ = cov(y, ŷ) / var(ŷ)."""
    theta = np.cov(y, pred)[0, 1] / pred.var(ddof=1)
    adj = y - theta * (pred - pred.mean())
    e = effet(adj, t)
    brut = effet(y, t)
    e.update({"theta": float(theta), "reduction_variance": float(1 - e["se"] ** 2 / brut["se"] ** 2),
              "largeur_ic_brute": brut["ic"][1] - brut["ic"][0], "largeur_ic_ajustee": e["ic"][1] - e["ic"][0]})
    e["taux_temoin"], e["relatif"] = brut["taux_temoin"], e["ecart"] / brut["taux_temoin"]
    return e


def effet_exposes(y: np.ndarray, t: np.ndarray, expo: np.ndarray) -> dict:
    """Effet sur les exposés (estimateur de Wald) contre la comparaison naïve exposés / témoins."""
    itt = effet(y, t)
    taux_expo = expo[t == 1].mean()
    cace = itt["ecart"] / taux_expo
    se = itt["se"] / taux_expo              # le taux d'exposition est estimé sur 11,9 millions de lignes : incertitude négligeable
    exposes = y[(t == 1) & (expo == 1)].mean()
    return {"taux_exposition": float(taux_expo), "effet_sur_exposes": float(cace), "ic": [float(cace - Z95 * se), float(cace + Z95 * se)],
            "taux_exposes": float(exposes), "taux_exposes_sans_pub": float(exposes - cace),
            "ecart_naif": float(exposes - y[t == 0].mean()), "surestimation_naive": float((exposes - y[t == 0].mean()) / cace)}


def taille_echantillon(p0: float, hausse_relative: float, part_traite: float = 0.5, alpha: float = 0.05, puissance: float = 0.8) -> float:
    """Nombre total d'internautes pour détecter une hausse relative du taux, test bilatéral (approximation normale)."""
    p1 = p0 * (1 + hausse_relative)
    z = stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(puissance)
    return float(z ** 2 * (p0 * (1 - p0) / (1 - part_traite) + p1 * (1 - p1) / part_traite) / (p1 - p0) ** 2)


def effet_detectable(p0: float, n: float, part_traite: float, alpha: float = 0.05, puissance: float = 0.8) -> float:
    """Plus petite hausse relative détectable avec n internautes (résolution par dichotomie)."""
    bas, haut = 1e-5, 10.0
    for _ in range(80):
        m = (bas + haut) / 2
        bas, haut = (m, haut) if taille_echantillon(p0, m, part_traite, alpha, puissance) > n else (bas, m)
    return haut


def main() -> None:
    from sklearn.metrics import roc_auc_score
    df = charger()
    P = pd.read_parquet(DATA / "predictions.parquet")
    X, t = df[VARIABLES].to_numpy(np.float32), df.treatment.to_numpy()
    e = P.e.to_numpy().astype(np.float64)
    smd = equilibre(X, t)
    res = {"internautes": int(len(df)), "groupe_publicite": int(t.sum()), "groupe_temoin": int((t == 0).sum()),
           "srm": srm(int(t.sum()), len(df)), "equilibre": dict(zip(VARIABLES, smd)),
           "erreur_type_smd": float(np.sqrt(1 / t.sum() + 1 / (t == 0).sum())),
           "propension": {"auc": float(roc_auc_score(t, e)), "quantiles": {str(q): float(np.quantile(e, q)) for q in (0.01, 0.1, 0.5, 0.9, 0.99)}}}
    for y_nom, cle in (("visit", "visite"), ("conversion", "achat")):
        y = df[y_nom].to_numpy().astype(np.float64)
        mu1, mu0 = P[f"mu1_{cle}"].to_numpy().astype(np.float64), P[f"mu0_{cle}"].to_numpy().astype(np.float64)
        prevu = PART_PREVUE * mu1 + (1 - PART_PREVUE) * mu0           # prévision à partir des seules variables d'avant test
        brut, dr = effet(y, t), aipw(y, t, mu1, mu0, e)
        expo = effet_exposes(y, t, df.exposure.to_numpy())
        expo["effet_sur_exposes_ajuste"] = dr["ecart"] / expo["taux_exposition"]
        res[y_nom] = {"effet": brut, "cupac": cupac(y, t, prevu), "aipw": dr, "exposes": expo,
                      "effet_detectable": effet_detectable(y[t == 0].mean(), len(df), t.mean()),
                      "pour_un_million": {"brut": brut["ecart"] * 1e6, "ajuste": dr["ecart"] * 1e6}}
    res["achat_par_visite"] = {"publicite": float(df.conversion[t == 1].sum() / df.visit[t == 1].sum()),
                               "temoin": float(df.conversion[t == 0].sum() / df.visit[t == 0].sum())}
    OUT.mkdir(exist_ok=True)
    (OUT / "experience.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
