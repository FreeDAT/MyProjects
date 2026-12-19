"""Détection de fraude à la carte : un score, puis une règle de décision réglée sur l'argent et sur l'équipe d'analystes.

Découpage dans le temps, comme en production : apprentissage sur les premières 28 heures, réglage (arrêt précoce,
calibration, choix du seuil) sur les 8 heures suivantes, évaluation sur les 12 dernières heures, jamais vues.
Trois règles d'alerte sont comparées sur la période d'évaluation :
- un seuil de probabilité fixe ;
- un nombre d'alertes par jour égal à la capacité de l'équipe d'analystes ;
- la perte attendue : alerter quand probabilité calibrée × montant dépasse le coût d'examen d'une alerte.
"""
from __future__ import annotations

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
MODELE = OUT / "modele"
V = [f"V{i}" for i in range(1, 29)]
VARIABLES = V + ["montant_log", "heure"]
COUPURES = (28 * 3600, 36 * 3600)        # fin de l'apprentissage, fin du réglage (secondes depuis le début)
COUT_EXAMEN = 5.0                         # € par alerte examinée par un analyste
COUT_GENE = 2.0                           # € de gêne (appel, carte bloquée) pour un client honnête alerté
CAPACITE = 200                            # alertes examinées par jour
GRAINE = 2026


def preparer(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["montant_log"] = np.log1p(df.Amount)
    df["heure"] = (df.Time % 86400) / 3600
    return df


def decouper(df: pd.DataFrame, coupures=COUPURES) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    return df[df.Time < coupures[0]], df[(df.Time >= coupures[0]) & (df.Time < coupures[1])], df[df.Time >= coupures[1]]


def ajuster_lineaire(app: pd.DataFrame):
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000)).fit(app[VARIABLES], app.Class)


def ajuster_gbm(app: pd.DataFrame, val: pd.DataFrame, max_arbres: int = 2000) -> lgb.Booster:
    # arrêt précoce sur la perte logarithmique, plus stable que la précision moyenne avec 44 fraudes de réglage
    params = {"objective": "binary", "learning_rate": 0.05, "num_leaves": 15, "min_child_samples": 40, "feature_fraction": 0.7,
              "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 10.0, "metric": "binary_logloss",
              "verbose": -1, "seed": GRAINE, "num_threads": 0}
    d_app = lgb.Dataset(app[VARIABLES], app.Class)
    d_val = lgb.Dataset(val[VARIABLES], val.Class, reference=d_app)
    return lgb.train(params, d_app, max_arbres, valid_sets=[d_val], callbacks=[lgb.early_stopping(150, verbose=False)])


def calibrer(score_val: np.ndarray, y_val: np.ndarray) -> tuple[float, float]:
    """Calibration de Platt : probabilité = sigmoïde(a × logit(score) + b), apprise sur la période de réglage."""
    z = np.log(np.clip(score_val, 1e-9, 1 - 1e-9) / (1 - np.clip(score_val, 1e-9, 1 - 1e-9)))
    m = LogisticRegression(C=1e6, max_iter=1000).fit(z.reshape(-1, 1), y_val)
    return float(m.coef_[0, 0]), float(m.intercept_[0])


def appliquer_calibration(score: np.ndarray, ab: tuple[float, float]) -> np.ndarray:
    s = np.clip(score, 1e-9, 1 - 1e-9)
    return 1 / (1 + np.exp(-(ab[0] * np.log(s / (1 - s)) + ab[1])))


def bilan(alerte: np.ndarray, y: np.ndarray, montant: np.ndarray, heures: float, examen=COUT_EXAMEN, gene=COUT_GENE) -> dict:
    """Ce que coûte une règle d'alerte sur une période : fraudes manquées, examens, gêne des clients honnêtes."""
    vp, fp = alerte & (y == 1), alerte & (y == 0)
    manque = float(montant[(~alerte) & (y == 1)].sum())
    total = float(montant[y == 1].sum())
    cout = manque + examen * alerte.sum() + gene * fp.sum()
    return {"alertes": int(alerte.sum()), "alertes_par_jour": float(alerte.sum() * 24 / heures), "fraudes_detectees": int(vp.sum()),
            "fraudes": int((y == 1).sum()), "rappel": float(vp.sum() / max((y == 1).sum(), 1)),
            "precision": float(vp.sum() / max(alerte.sum(), 1)), "montant_detecte": float(montant[vp].sum()), "montant_fraude": total,
            "part_montant_detecte": float(montant[vp].sum() / total) if total else None, "fraude_manquee": manque,
            "cout_total": float(cout), "cout_par_jour": float(cout * 24 / heures), "economie_par_jour": float((total - cout) * 24 / heures)}


def regle_seuil(p: np.ndarray, seuil: float) -> np.ndarray:
    return p >= seuil


def regle_capacite(p: np.ndarray, temps: np.ndarray, par_jour: int) -> np.ndarray:
    """Les transactions les plus suspectes de chaque tranche de 24 heures, dans la limite de la capacité."""
    alerte = np.zeros(len(p), bool)
    jour = (temps // 86400).astype(int)
    for j in np.unique(jour):
        i = np.where(jour == j)[0]
        duree = min(86400.0, temps[i].max() - temps[i].min() + 1)
        k = int(round(par_jour * duree / 86400))
        alerte[i[np.argsort(-p[i])[:k]]] = True
    return alerte


def regle_perte(p: np.ndarray, montant: np.ndarray, examen=COUT_EXAMEN, gene=COUT_GENE) -> np.ndarray:
    """Alerter si la perte évitée en moyenne dépasse le coût de l'alerte : p × montant > examen + (1 − p) × gêne."""
    return p * montant > examen + (1 - p) * gene


def bootstrap(y: np.ndarray, temps: np.ndarray, scores: dict, alertes: dict, montant: np.ndarray, heures: float,
              tirages: int = 1000, graine: int = 7) -> dict:
    """Intervalles de confiance à 90 % par bootstrap en blocs d'une heure : les fraudes arrivent par vagues, on tire donc des
    heures entières avec remise plutôt que des paiements isolés. Les modèles et les règles restent ceux réglés avant l'évaluation."""
    rng = np.random.default_rng(graine)
    h = ((temps - temps.min()) // 3600).astype(int)
    blocs = [np.flatnonzero(h == k) for k in np.unique(h)]
    tir = {f"ap_{k}": [] for k in scores} | {f"cout_{k}": [] for k in alertes} | {"ecart_ap": [], "ecart_seuil_perte": []}
    for _ in range(tirages):
        i = np.concatenate([blocs[j] for j in rng.integers(0, len(blocs), len(blocs))])
        if y[i].sum() == 0:
            continue
        ap = {k: average_precision_score(y[i], v[i]) for k, v in scores.items()}
        cout = {k: bilan(a[i], y[i], montant[i], heures)["cout_par_jour"] for k, a in alertes.items()}
        for k in scores:
            tir[f"ap_{k}"].append(ap[k])
        for k in alertes:
            tir[f"cout_{k}"].append(cout[k])
        tir["ecart_ap"].append(ap["gbm"] - ap["lineaire"])
        tir["ecart_seuil_perte"].append(cout["perte_attendue"] - cout["seuil"])
    return {k: {"bas": float(np.quantile(v, 0.05)), "haut": float(np.quantile(v, 0.95))} for k, v in tir.items()} | {
        "part_ecart_ap_positif": float(np.mean(np.array(tir["ecart_ap"]) > 0)),
        "part_seuil_meilleur": float(np.mean(np.array(tir["ecart_seuil_perte"]) > 0)), "tirages": tirages}


def psi(attendu: np.ndarray, observe: np.ndarray, classes: int = 10) -> float:
    """Indice de stabilité de population : dérive d'une distribution entre deux périodes (> 0,25 : forte)."""
    bornes = np.unique(np.quantile(attendu, np.linspace(0, 1, classes + 1)))
    a = np.histogram(np.clip(attendu, bornes[0], bornes[-1]), bornes)[0] / len(attendu)
    o = np.histogram(np.clip(observe, bornes[0], bornes[-1]), bornes)[0] / len(observe)
    a, o = np.clip(a, 1e-4, None), np.clip(o, 1e-4, None)
    return float(((o - a) * np.log(o / a)).sum())


def courbe_pr(y, s, points: int = 150) -> dict:
    p, r, _ = precision_recall_curve(y, s)
    idx = np.unique(np.linspace(0, len(r) - 1, points).astype(int))
    return {"precision": np.round(p[idx], 4).tolist(), "rappel": np.round(r[idx], 4).tolist()}


def main() -> None:
    df = preparer(pd.read_parquet(DATA / "transactions.parquet"))
    controles = json.loads((DATA / "controles.json").read_text())
    app, val, tst = decouper(df)
    lin, gbm = ajuster_lineaire(app), ajuster_gbm(app, val)
    s = {"lineaire": {"val": lin.predict_proba(val[VARIABLES])[:, 1], "tst": lin.predict_proba(tst[VARIABLES])[:, 1]},
         "gbm": {"val": gbm.predict(val[VARIABLES]), "tst": gbm.predict(tst[VARIABLES])}}
    y, mt, tt = tst.Class.to_numpy(), tst.Amount.to_numpy(), tst.Time.to_numpy()
    heures = (tt.max() - tt.min()) / 3600
    perf = {k: {"auc_roc": float(roc_auc_score(y, v["tst"])), "precision_moyenne": float(average_precision_score(y, v["tst"])),
                "precision_moyenne_reglage": float(average_precision_score(val.Class, v["val"]))} for k, v in s.items()}
    ab = calibrer(s["gbm"]["val"], val.Class.to_numpy())
    p_val, p = appliquer_calibration(s["gbm"]["val"], ab), appliquer_calibration(s["gbm"]["tst"], ab)

    # seuil fixe choisi sur la période de réglage : celui qui minimise le coût
    grille = np.unique(np.quantile(p_val, np.linspace(0.95, 1, 400)))
    yv, mv = val.Class.to_numpy(), val.Amount.to_numpy()
    hv = (val.Time.max() - val.Time.min()) / 3600
    seuil = float(min(grille, key=lambda t: bilan(regle_seuil(p_val, t), yv, mv, hv)["cout_total"]))
    regles = {"seuil": bilan(regle_seuil(p, seuil), y, mt, heures), "capacite": bilan(regle_capacite(p, tt, CAPACITE), y, mt, heures),
              "perte_attendue": bilan(regle_perte(p, mt), y, mt, heures), "aucune": bilan(np.zeros(len(y), bool), y, mt, heures)}
    regles["seuil"]["seuil"] = seuil
    incertitude = bootstrap(y, tt, {k: v["tst"] for k, v in s.items()},
                            {"seuil": regle_seuil(p, seuil), "capacite": regle_capacite(p, tt, CAPACITE), "perte_attendue": regle_perte(p, mt)},
                            mt, heures)

    # surveillance : dérive des variables et du score entre l'apprentissage et l'évaluation
    s_app = gbm.predict(app[VARIABLES])
    derive = sorted(({"variable": v, "psi": psi(app[v].to_numpy(), tst[v].to_numpy())} for v in VARIABLES), key=lambda r: -r["psi"])
    derive_score = psi(s_app, s["gbm"]["tst"])

    # suivi heure par heure de la période d'évaluation, règle de la perte attendue
    alerte = regle_perte(p, mt)
    h = ((tt - tt.min()) // 3600).astype(int)
    flux = [{"heure": int(k), "transactions": int((h == k).sum()), "alertes": int(alerte[h == k].sum()),
             "fraudes": int(y[h == k].sum()), "detectees": int((alerte & (y == 1))[h == k].sum()),
             "montant_manque": float(mt[(h == k) & (~alerte) & (y == 1)].sum())} for k in np.unique(h)]

    # explication des alertes : contribution des variables (valeurs de Shapley des arbres)
    phi = gbm.predict(tst[VARIABLES], pred_contrib=True)
    ordre = np.argsort(-(p * mt))[:15]
    exemples = [{"id": int(tst.id.iloc[i]), "heure": float(tst.heure.iloc[i]), "montant": float(mt[i]), "probabilite": float(p[i]),
                 "fraude": int(y[i]), "raisons": [{"variable": VARIABLES[j], "effet": float(phi[i, j])} for j in np.argsort(-phi[i, :-1])[:3]]}
                for i in ordre]

    # échantillon pour le simulateur de la page : toutes les transactions un peu suspectes
    garde = p > 1e-4
    sim = np.column_stack([np.round(tt[garde], 0), np.round(p[garde], 6), np.round(mt[garde], 2), y[garde]]).tolist()

    MODELE.mkdir(parents=True, exist_ok=True)
    gbm.save_model(MODELE / "gbm.txt")
    (MODELE / "calibration.json").write_text(json.dumps({"a": ab[0], "b": ab[1], "variables": VARIABLES, "cout_examen": COUT_EXAMEN,
                                                          "cout_gene": COUT_GENE}))
    periodes = {k: {"transactions": int(len(d)), "fraudes": int(d.Class.sum()), "heures": float((d.Time.max() - d.Time.min()) / 3600)}
                for k, d in (("apprentissage", app), ("reglage", val), ("evaluation", tst))}
    importance = sorted(({"variable": v, "valeur": float(np.abs(phi[:, j]).mean())} for j, v in enumerate(VARIABLES)), key=lambda r: -r["valeur"])[:10]
    from robustesse import equipe, resistance
    dimension = equipe(p, mt, y, tt, heures, COUT_GENE)
    adaptation = resistance(gbm, lin, ab, calibrer, appliquer_calibration, ajuster_gbm, app, val, tst, VARIABLES, importance, seuil)
    resultats = {"controles": controles, "periodes": periodes, "performance": perf, "arbres": gbm.num_trees(), "calibration": ab,
                 "regles": regles, "incertitude": incertitude, "hypotheses": {"cout_examen": COUT_EXAMEN, "cout_gene": COUT_GENE, "capacite": CAPACITE},
                 "derive": derive[:8], "derive_score": derive_score, "importance": importance,
                 "montants": {"fraude_median": float(df.Amount[df.Class == 1].median()), "honnete_median": float(df.Amount[df.Class == 0].median()),
                              "fraude_total": float(df.Amount[df.Class == 1].sum())},
                 "equipe": dimension, "resistance": adaptation}
    OUT.mkdir(exist_ok=True)
    (OUT / "resultats.json").write_text(json.dumps(resultats, ensure_ascii=False, indent=1))
    web = {**resultats, "pr": {k: courbe_pr(y, v["tst"]) for k, v in s.items()}, "flux": flux, "exemples": exemples, "simulation": sim,
           "transactions_evaluation": int(len(y)), "heures_evaluation": heures,
           "fraudes_par_heure": df.groupby(df.heure.astype(int)).Class.agg(["sum", "size"]).reset_index().values.tolist()}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "donnees.json").write_text(json.dumps(web, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({"performance": perf, "incertitude": incertitude, "regles": regles, "periodes": periodes, "derive_score": derive_score}, indent=1))
    for k, v in dimension.items():
        print("équipe", k, [(r["analystes"], round(r["cout_par_jour"]), round(r["part_montant_arrete"], 3)) for r in v["lignes"]], "optimum", v["optimum"]["analystes"])
    print("variables visées", adaptation["variables_visees"])
    for r in adaptation["courbe"]:
        print(r["adaptation"], {k: round(x, 3) for k, x in r["precision_moyenne"].items()}, r["fraudes_arretees"], {k: round(x, 3) for k, x in r["part_montant_arrete"].items()}, r["alertes_honnetes"])


if __name__ == "__main__":
    main()
