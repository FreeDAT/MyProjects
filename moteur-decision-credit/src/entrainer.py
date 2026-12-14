"""Construction de la grille de score à partir du jeu Statlog German Credit (UCI, 1 000 demandes).

Étapes : découpage apprentissage / test stratifié, classes par variable, poids de l'évidence (WoE),
régression logistique sur les WoE (variables à coefficient négatif retirées, signe d'une colinéarité),
mise à l'échelle en points, mesures de performance et de calibration sur l'échantillon test, suivi
d'équité par âge et par sexe (variables exclues du score).

Usage : python src/entrainer.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold, train_test_split

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from moteur.scorecard import Grille, empreinte  # noqa: E402
from moteur.variables import CATEGORIES, COLONNES_UCI, LIBELLES, NUMERIQUES  # noqa: E402

URL = "https://archive.ics.uci.edu/ml/machine-learning-databases/statlog/german/german.data"
DATA, OUT, ART = ROOT / "data", ROOT / "outputs", ROOT / "artefacts"
GRAINE = 42
BASE_SCORE, COTE_BASE, PDO = 600, 50, 20           # 600 points pour 50 bons pour 1 mauvais ; +20 points double la cote
MIN_CLASSE = 25
COUT_MAUVAIS_ACCEPTE, COUT_BON_REFUSE = 5, 1        # matrice de coûts publiée avec le jeu


def charger() -> pd.DataFrame:
    f = DATA / "german.data"
    if not f.exists():
        DATA.mkdir(exist_ok=True)
        f.write_bytes(requests.get(URL, timeout=60).content)
    d = pd.read_csv(f, sep=" ", header=None, names=COLONNES_UCI)
    d["mauvais"] = (d.pop("cible") == 2).astype(int)
    return d


def woe(bons: float, mauvais: float, tot_b: float, tot_m: float) -> float:
    return math.log(((bons + .5) / (tot_b + .5)) / ((mauvais + .5) / (tot_m + .5)))


def classes_categorie(x: pd.Series, y: pd.Series, var: str) -> list[dict]:
    """Une classe par modalité ; les modalités rares sont regroupées avec la modalité de risque le plus proche."""
    tb, tm = (y == 0).sum(), (y == 1).sum()
    stats = {m: ((x == m) & (y == 0)).sum() for m in CATEGORIES[var]}, {m: ((x == m) & (y == 1)).sum() for m in CATEGORIES[var]}
    groupes = [[m] for m in CATEGORIES[var]]
    taille = lambda g: sum(stats[0][m] + stats[1][m] for m in g)  # noqa: E731
    w = lambda g: woe(sum(stats[0][m] for m in g), sum(stats[1][m] for m in g), tb, tm)  # noqa: E731
    while len(groupes) > 2 and min(taille(g) for g in groupes) < MIN_CLASSE:
        petit = min(groupes, key=taille)
        groupes.remove(petit)
        voisin = min(groupes, key=lambda g: abs(w(g) - w(petit)))
        voisin.extend(petit)
    return [{"libelle": " ou ".join(CATEGORIES[var][m] for m in g), "modalites": sorted(g), "woe": w(g)} for g in groupes]


def classes_numerique(x: pd.Series, y: pd.Series, n: int = 5) -> list[dict]:
    tb, tm = (y == 0).sum(), (y == 1).sum()
    if x.nunique() <= 4:
        bornes = [float(v) for v in sorted(x.unique())[1:]]
    else:
        q = np.unique(np.quantile(x, np.linspace(0, 1, n + 1)[1:-1]))
        bornes = sorted({float(np.round(v, -2 if x.max() > 1000 else 0)) for v in q})
    edges = [None] + list(bornes) + [None]
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        m = (x >= a if a is not None else True) & (x < b if b is not None else True)
        lib = (f"moins de {b:g}" if a is None else f"{a:g} ou plus" if b is None else f"de {a:g} à moins de {b:g}")
        out.append({"libelle": lib, "min": a, "max": b, "woe": woe(((y == 0) & m).sum(), ((y == 1) & m).sum(), tb, tm), "effectif": int(m.sum())})
    return out


def transformer(d: pd.DataFrame, classes: dict) -> pd.DataFrame:
    g = Grille({"version": "tmp", "echelle": {"facteur": 1, "decalage": 0},
                "variables": {v: {"type": "categorie" if v in CATEGORIES else "numerique",
                                  "classes": [c | {"points": 0} for c in cl]} for v, cl in classes.items()}})
    return pd.DataFrame({v: [g.classe(v, x)["woe"] for x in d[v]] for v in classes}, index=d.index)


def ks(y, p) -> float:
    o = np.argsort(-p)
    yb = np.asarray(y)[o]
    return float(np.max(np.abs(np.cumsum(yb) / yb.sum() - np.cumsum(1 - yb) / (1 - yb).sum())))


def main() -> None:
    d = charger()
    app, test = train_test_split(d, test_size=0.3, stratify=d["mauvais"], random_state=GRAINE)
    variables = list(CATEGORIES) + NUMERIQUES
    classes = {v: classes_categorie(app[v], app["mauvais"], v) if v in CATEGORIES else classes_numerique(app[v], app["mauvais"])
               for v in variables}
    Xa, Xt = transformer(app, classes), transformer(test, classes)
    ya, yt = 1 - app["mauvais"], 1 - test["mauvais"]        # modèle de la cote des bons

    retenues, retirees = list(variables), []
    while True:
        m = LogisticRegression(C=1.0, max_iter=2000).fit(Xa[retenues], ya)
        negatifs = [v for v, c in zip(retenues, m.coef_[0]) if c <= 0]
        if not negatifs:
            break
        pire = min(negatifs, key=lambda v: m.coef_[0][retenues.index(v)])
        retenues.remove(pire)
        retirees.append(pire)

    facteur = PDO / math.log(2)
    decalage = BASE_SCORE - facteur * math.log(COTE_BASE)
    n = len(retenues)
    b0 = float(m.intercept_[0])
    grille = {"version": "grille-v1", "echelle": {"facteur": facteur, "decalage": decalage, "base": BASE_SCORE, "cote_base": COTE_BASE, "pdo": PDO},
              "apprentissage": {"source": URL, "graine": GRAINE, "taille": len(app), "variables_retirees": retirees},
              "variables": {}}
    for v, coef in zip(retenues, m.coef_[0]):
        grille["variables"][v] = {"type": "categorie" if v in CATEGORIES else "numerique", "coefficient": round(float(coef), 6),
                                  "classes": [{k: (round(x, 6) if isinstance(x, float) and k == "woe" else x) for k, x in c.items()}
                                              | {"points": round(facteur * (float(coef) * c["woe"] + b0 / n) + decalage / n, 2)} for c in classes[v]]}
    g = Grille(grille)

    def scorer(df):
        return np.array([g.evaluer(r)[1] for r in df.to_dict(orient="records")])   # probabilité de défaut
    pd_t, pd_a = scorer(test), scorer(app)
    auc_t, auc_a = roc_auc_score(test["mauvais"], pd_t), roc_auc_score(app["mauvais"], pd_a)
    cv = []
    for ia, it in StratifiedKFold(5, shuffle=True, random_state=GRAINE).split(app, app["mauvais"]):
        mm = LogisticRegression(C=1.0, max_iter=2000).fit(Xa.iloc[ia][retenues], ya.iloc[ia])
        cv.append(roc_auc_score(app["mauvais"].iloc[it], -mm.decision_function(Xa.iloc[it][retenues])))
    deciles = pd.qcut(pd_t, 5, duplicates="drop")
    calib = (pd.DataFrame({"pd": pd_t, "y": test["mauvais"].values, "q": deciles}).groupby("q", observed=True)
             .agg(pd_moyenne=("pd", "mean"), taux_defaut=("y", "mean"), n=("y", "size")).reset_index(drop=True))

    seuils = np.linspace(.05, .6, 56)
    couts = [((pd_a <= s) & (app["mauvais"] == 1)).sum() * COUT_MAUVAIS_ACCEPTE + ((pd_a > s) & (app["mauvais"] == 0)).sum() * COUT_BON_REFUSE for s in seuils]
    s_opt = float(seuils[int(np.argmin(couts))])

    def equite(groupe: pd.Series) -> list[dict]:
        t = pd.DataFrame({"g": groupe.values, "accord": pd_t <= 1 / 6, "mauvais": test["mauvais"].values})
        return [{"groupe": str(k), "n": int(len(x)), "taux_accord": float(x["accord"].mean()), "taux_defaut_observe": float(x["mauvais"].mean())}
                for k, x in t.groupby("g", observed=True)]
    age = pd.cut(test["age"], [0, 25, 35, 50, 120], right=False, labels=["moins de 25 ans", "25 à 34 ans", "35 à 49 ans", "50 ans et plus"])
    sexe = test["situation_sexe"].map(lambda c: "femmes" if c in ("A92", "A95") else "hommes")

    carte = {
        "grille": {"version": g.version, "empreinte": g.empreinte, "variables": len(retenues), "variables_retirees": retirees},
        "donnees": {"demandes": len(d), "taux_defaut": float(d["mauvais"].mean()), "apprentissage": len(app), "test": len(test)},
        "performance": {"auc_test": auc_t, "gini_test": 2 * auc_t - 1, "ks_test": ks(test["mauvais"].values, pd_t), "auc_apprentissage": auc_a,
                        "auc_validation_croisee": float(np.mean(cv)), "auc_validation_croisee_ecart_type": float(np.std(cv)),
                        "brier_test": brier_score_loss(test["mauvais"], pd_t)},
        "calibration": calib.to_dict(orient="records"),
        "seuil_cout_minimal_apprentissage": s_opt,
        "equite": {"age": equite(age), "sexe": equite(sexe)},
        "contributions_moyennes": sorted([{"variable": v, "libelle": LIBELLES[v], "amplitude_points":
                                           max(c["points"] for c in grille["variables"][v]["classes"]) - min(c["points"] for c in grille["variables"][v]["classes"])}
                                          for v in retenues], key=lambda x: -x["amplitude_points"]),
    }
    ART.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    (ART / "grille-v1.json").write_text(json.dumps(grille, ensure_ascii=False, indent=1))
    (OUT / "carte_modele.json").write_text(json.dumps(carte, ensure_ascii=False, indent=1, default=float))
    test.to_csv(DATA / "test.csv", index=False)
    print(f"Grille {g.empreinte[:12]} : {len(retenues)} variables (retirées : {retirees})")
    print(f"AUC test {auc_t:.3f} (Gini {2 * auc_t - 1:.3f}, KS {carte['performance']['ks_test']:.3f}) ; validation croisée {np.mean(cv):.3f} ± {np.std(cv):.3f}")
    print(f"Seuil de coût minimal (apprentissage) : PD ≤ {s_opt:.2f}")


if __name__ == "__main__":
    main()
