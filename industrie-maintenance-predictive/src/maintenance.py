"""Maintenance prédictive : durée de vie restante de chaque moteur, puis politique de maintenance au moindre coût.

1. Capteurs normalisés par régime de vol (les 6 régimes de FD002 et FD004 décalent tous les capteurs), moyennes
   et pentes glissantes : la dégradation se lit dans la tendance, pas dans une mesure isolée.
2. Durée de vie restante plafonnée à 125 cycles (convention du domaine : en début de vie, rien ne permet de distinguer
   un moteur d'un autre), prévue par LightGBM et par une régression linéaire de référence.
3. Prévisions hors échantillon par validation croisée groupée par moteur, puis simulation de trois politiques sur
   les 709 vies complètes : réparer après la panne, entretenir à intervalle fixe, entretenir quand la durée de vie
   prévue passe sous un seuil.
"""
from __future__ import annotations

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
CAPTEURS = [f"s{i}" for i in range(1, 22)]
PLAFOND = 125
FENETRES = (5, 20)
GRAINE = 2026
COUT_PANNE, COUT_ENTRETIEN = 100_000, 20_000     # € : remplacement en urgence contre entretien programmé (hypothèses par défaut)


def regime(df: pd.DataFrame) -> pd.Series:
    """Régime de vol : les six régimes de C-MAPSS se distinguent par l'altitude (premier réglage : 0, 10, 20, 25, 35, 42)."""
    return df.reglage1.round(0).astype(int).astype(str)


def normaliser(app: pd.DataFrame, *autres: pd.DataFrame) -> tuple[list[pd.DataFrame], list[str]]:
    """Centre-réduit chaque capteur dans son régime de vol (statistiques apprises sur l'apprentissage) et garde ceux qui varient."""
    r = regime(app)
    stats = app.groupby(r)[CAPTEURS].agg(["mean", "std"])
    out = []
    for d in (app, *autres):
        rr = regime(d)
        z = d.copy()
        for c in CAPTEURS:
            m, s = rr.map(stats[(c, "mean")]), rr.map(stats[(c, "std")]).replace(0, np.nan)
            z[c] = ((d[c] - m) / s).fillna(0.0)
        z["regime"] = rr
        out.append(z)
    utiles = [c for c in CAPTEURS if out[0][c].std() > 0.5]
    return out, utiles


def pente(x: np.ndarray) -> float:
    t = np.arange(len(x)) - (len(x) - 1) / 2
    return float((t * (x - x.mean())).sum() / (t ** 2).sum()) if len(x) > 1 else 0.0


def orientations(df: pd.DataFrame, capteurs: list[str]) -> dict[str, float]:
    """Sens de variation de chaque capteur avec l'usure (+1 s'il monte quand la durée de vie restante baisse)."""
    return {c: float(np.sign(np.corrcoef(df[c], -df.rul)[0, 1])) for c in capteurs}


def variables(df: pd.DataFrame, capteurs: list[str], sens: dict[str, float] | None = None) -> pd.DataFrame:
    df = df.sort_values(["jeu", "moteur", "cycle"]).reset_index(drop=True)
    g = df.groupby(["jeu", "moteur"], sort=False)
    X = pd.DataFrame({"cycle": df.cycle, "jeu": df.jeu.map({"FD001": 0, "FD002": 1, "FD003": 2, "FD004": 3})})
    for c in capteurs:
        X[c] = df[c]
        for w in FENETRES:
            X[f"{c}_m{w}"] = g[c].transform(lambda s: s.rolling(w, min_periods=1).mean())
        X[f"{c}_p20"] = g[c].transform(lambda s: s.rolling(20, min_periods=2).apply(pente, raw=True)).fillna(0.0)
    sens = sens or {c: 1.0 for c in capteurs}
    X["indice_sante"] = sum(sens[c] * X[f"{c}_m20"] for c in capteurs) / len(capteurs)     # monte avec l'usure
    return X, df


def ajuster(X: pd.DataFrame, y: np.ndarray, arbres: int = 600) -> lgb.Booster:
    params = {"objective": "regression", "learning_rate": 0.03, "num_leaves": 31, "min_child_samples": 50, "feature_fraction": 0.7,
              "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 2.0, "verbose": -1, "seed": GRAINE, "num_threads": 0}
    return lgb.train(params, lgb.Dataset(X, y, categorical_feature=["jeu"]), arbres)


def score_nasa(erreur: np.ndarray) -> float:
    """Score asymétrique du concours PHM 2008 : prévoir trop tard (erreur > 0) coûte plus cher que trop tôt."""
    return float(np.where(erreur < 0, np.exp(-erreur / 13) - 1, np.exp(erreur / 10) - 1).sum())


def politique_seuil(pred: np.ndarray, moteur: np.ndarray, cycle: np.ndarray, vie: np.ndarray, seuils, debut: int = 1) -> list[dict]:
    """Pour chaque seuil : entretien au premier cycle où la durée de vie prévue passe sous le seuil, panne sinon."""
    df = pd.DataFrame({"m": moteur, "c": cycle, "p": pred, "v": vie})
    vies = df.groupby("m").v.first()
    res = []
    for h in seuils:
        declenche = df[(df.p <= h) & (df.c >= debut)].groupby("m").c.min().reindex(vies.index)
        panne = declenche.isna() | (declenche >= vies)
        cycles = np.where(panne, vies, declenche)
        res.append({"seuil": int(h), "pannes": int(panne.sum()), "entretiens": int((~panne).sum()), "cycles": float(cycles.sum()),
                    "vie_perdue_moyenne": float((vies - cycles)[~panne].mean()) if (~panne).any() else 0.0})
    return res


def politique_intervalle(vies: np.ndarray, intervalles) -> list[dict]:
    res = []
    for T in intervalles:
        panne = vies <= T
        res.append({"intervalle": int(T), "pannes": int(panne.sum()), "entretiens": int((~panne).sum()), "cycles": float(np.minimum(vies, T).sum())})
    return res


def cout_par_cycle(r: dict, panne=COUT_PANNE, entretien=COUT_ENTRETIEN) -> float:
    return (r["pannes"] * panne + r["entretiens"] * entretien) / r["cycles"]


def main() -> None:
    app_brut, test_brut = pd.read_parquet(DATA / "apprentissage.parquet"), pd.read_parquet(DATA / "test.parquet")
    controles = json.loads((DATA / "controles.json").read_text())
    (app_n, test_n), capteurs = normaliser(app_brut, test_brut)
    sens = orientations(app_n, capteurs)
    X, app = variables(app_n, capteurs, sens)
    Xt, test = variables(test_n, capteurs, sens)
    y = np.minimum(app.rul.to_numpy(), PLAFOND)
    groupes = (app.jeu + "_" + app.moteur.astype(str)).to_numpy()

    # prévisions hors échantillon : chaque moteur est prévu par des modèles qui ne l'ont pas vu
    oof, oof_lin = np.zeros(len(X)), np.zeros(len(X))
    lin_cols = [c for c in X.columns if c != "jeu"]
    for a, b in GroupKFold(5).split(X, y, groupes):
        oof[b] = ajuster(X.iloc[a], y[a]).predict(X.iloc[b])
        oof_lin[b] = make_pipeline(StandardScaler(), Ridge(1.0)).fit(X.iloc[a][lin_cols], y[a]).predict(X.iloc[b][lin_cols])
    oof, oof_lin = np.clip(oof, 0, None), np.clip(oof_lin, 0, None)

    # banc d'essai officiel : modèle appris sur tout l'apprentissage, jugé au dernier cycle observé des moteurs de test
    m = ajuster(X, y)
    lin = make_pipeline(StandardScaler(), Ridge(1.0)).fit(X[lin_cols], y)
    dernier = test.groupby(["jeu", "moteur"]).cycle.transform("max") == test.cycle
    pt, pl = np.clip(m.predict(Xt[dernier]), 0, None), np.clip(lin.predict(Xt[dernier][lin_cols]), 0, None)
    vrai = np.minimum(test.rul[dernier].to_numpy(), PLAFOND)
    jeux = test.jeu[dernier].to_numpy()
    banc = []
    for j in ["FD001", "FD002", "FD003", "FD004", "ensemble"]:
        s = np.ones(len(jeux), bool) if j == "ensemble" else jeux == j
        banc.append({"jeu": j, "moteurs": int(s.sum()), "rmse_gbm": float(np.sqrt(np.mean((pt[s] - vrai[s]) ** 2))),
                     "rmse_lineaire": float(np.sqrt(np.mean((pl[s] - vrai[s]) ** 2))), "score_gbm": score_nasa(pt[s] - vrai[s]),
                     "score_lineaire": score_nasa(pl[s] - vrai[s]),
                     "en_retard_20": float(np.mean(pt[s] - vrai[s] > 20))})
    rmse_oof = {"gbm": float(np.sqrt(np.mean((oof - y) ** 2))), "lineaire": float(np.sqrt(np.mean((oof_lin - y) ** 2)))}
    proche = y < 50
    rmse_oof_fin = {"gbm": float(np.sqrt(np.mean((oof - y)[proche] ** 2))), "lineaire": float(np.sqrt(np.mean((oof_lin - y)[proche] ** 2)))}

    # politiques de maintenance sur les 709 vies complètes
    vie = app.groupby(["jeu", "moteur"]).cycle.transform("max").to_numpy()
    seuils = list(range(0, 101, 2))
    pol_seuil = politique_seuil(oof, groupes, app.cycle.to_numpy(), vie, seuils)
    vies = app.groupby(["jeu", "moteur"]).cycle.max().to_numpy()
    intervalles = list(range(100, 401, 5))
    pol_int = politique_intervalle(vies, intervalles)
    meilleur_seuil = min(pol_seuil, key=cout_par_cycle)
    meilleur_int = min(pol_int, key=cout_par_cycle)
    corrective = {"pannes": int(len(vies)), "entretiens": 0, "cycles": float(vies.sum())}
    politiques = {"corrective": {**corrective, "cout_par_cycle": cout_par_cycle(corrective)},
                  "intervalle": {**meilleur_int, "cout_par_cycle": cout_par_cycle(meilleur_int)},
                  "predictive": {**meilleur_seuil, "cout_par_cycle": cout_par_cycle(meilleur_seuil)}}

    # prédiction conforme : borne basse garantie et entretien par créneaux à risque fixé
    from conforme import borne_basse, calibrer, etude
    conformite = etude(oof, y, groupes, app.cycle.to_numpy(), vie, pt, vrai, cout_par_cycle)
    marges_affichage = calibrer(oof, y, 0.10)

    # trajectoires d'exemple pour la page (un moteur de chaque jeu)
    exemples = []
    for j in ["FD001", "FD002", "FD003", "FD004"]:
        mot = app[app.jeu == j].groupby("moteur").cycle.max().sort_values().index[len(app[app.jeu == j].moteur.unique()) // 2]
        s = ((app.jeu == j) & (app.moteur == mot)).to_numpy()
        exemples.append({"jeu": j, "moteur": int(mot), "cycle": app.cycle[s].tolist(), "rul": y[s].tolist(),
                         "prevu": np.round(oof[s], 1).tolist(),
                         "borne_90": np.round(borne_basse(oof[s], marges_affichage), 1).tolist(), "indice_sante": np.round(X.indice_sante[s], 3).tolist()})
    imp = m.feature_importance("gain")
    importance = sorted(({"variable": v, "valeur": float(i / imp.sum())} for v, i in zip(X.columns, imp)), key=lambda r: -r["valeur"])[:12]
    erreur_par_rul = [{"rul": int(k * 10), "erreur_moyenne": float(np.mean((oof - y)[(y >= k * 10) & (y < k * 10 + 10)])),
                       "erreur_absolue": float(np.mean(np.abs(oof - y)[(y >= k * 10) & (y < k * 10 + 10)]))} for k in range(13)]

    resultats = {"controles": controles, "capteurs_utiles": capteurs, "regimes": int(app.regime.nunique()), "banc_essai": banc,
                 "validation_croisee": {"rmse": rmse_oof, "rmse_moins_50_cycles": rmse_oof_fin}, "politiques": politiques,
                 "hypotheses": {"cout_panne": COUT_PANNE, "cout_entretien": COUT_ENTRETIEN, "plafond": PLAFOND},
                 "importance": importance, "erreur_par_rul": erreur_par_rul, "conformite": conformite}
    OUT.mkdir(exist_ok=True)
    (OUT / "resultats.json").write_text(json.dumps(resultats, ensure_ascii=False, indent=1))
    web = {**resultats, "seuils": pol_seuil, "intervalles": pol_int, "exemples": exemples,
           "test": [{"jeu": j, "vrai": float(v), "prevu": round(float(p), 1)} for j, v, p in zip(jeux, vrai, pt)]}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "donnees.json").write_text(json.dumps(web, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({"banc": banc, "oof": rmse_oof, "fin": rmse_oof_fin, "politiques": politiques, "capteurs": capteurs}, indent=1))
    print(json.dumps({"couverture": conformite["couverture"]}, indent=1))
    for c in conformite["creneaux"]:
        print("créneaux", c["S"], [(r["alpha"], r["pannes"], round(r["cout_par_cycle"])) for r in c["conformes"]],
              "réglée", (c["ponctuelle_reglee"]["seuil"], c["ponctuelle_reglee"]["pannes"], round(c["ponctuelle_reglee"]["cout_par_cycle"])), "meilleure a posteriori", min(((r["seuil"], r["pannes"], round(r["cout_par_cycle"])) for r in c["ponctuelles"]), key=lambda x: x[2]))


if __name__ == "__main__":
    main()
