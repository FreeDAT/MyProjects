"""Au-delà du score : dimensionner l'équipe d'analystes, et tester la résistance du modèle à des fraudeurs qui s'adaptent.

1. Équipe. Un analyste coûte une journée de salaire, qu'il ait des alertes ou non, et traite un nombre limité
   d'alertes par jour. Pour chaque taille d'équipe, on simule la file des alertes : chaque jour, les analystes
   traitent les transactions les plus prioritaires. Deux ordres de priorité sont comparés : la probabilité de
   fraude, et la perte attendue (probabilité × montant). On en déduit la taille d'équipe la moins coûteuse.

2. Résistance. Un fraudeur qui sait ce que le modèle regarde peut faire ressembler ses paiements à des paiements
   honnêtes sur ces variables. On simule cette adaptation : sur les k variables les plus importantes du modèle,
   chaque fraude de la période d'évaluation est rapprochée d'un paiement honnête tiré au hasard, d'une fraction
   t allant de 0 (aucune adaptation) à 1 (copie exacte de ces variables). Viser un vrai paiement honnête, et non
   une moyenne, évite de créer une signature artificielle que le modèle apprendrait. On mesure ce que le modèle
   arrête encore, puis on teste une parade : réapprendre en ajoutant des fraudes « adaptées » à l'apprentissage.
"""
from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

COUT_ANALYSTE = 300.0        # € par analyste et par jour, charges comprises (hypothèse)
ALERTES_PAR_ANALYSTE = 60    # alertes traitées par analyste et par jour (hypothèse)
NIVEAUX = [0.0, 0.25, 0.5, 0.75, 1.0]


def file_alertes(priorite: np.ndarray, temps: np.ndarray, par_jour: int) -> np.ndarray:
    alerte = np.zeros(len(priorite), bool)
    if par_jour <= 0:
        return alerte
    jour = (temps // 86400).astype(int)
    for j in np.unique(jour):
        i = np.where(jour == j)[0]
        duree = min(86400.0, temps[i].max() - temps[i].min() + 1)
        k = int(round(par_jour * duree / 86400))
        alerte[i[np.argsort(-priorite[i])[:k]]] = True
    return alerte


def equipe(p, montant, y, temps, heures, gene, analystes=range(0, 13), cout_analyste=COUT_ANALYSTE,
           par_analyste=ALERTES_PAR_ANALYSTE) -> dict:
    priorites = {"probabilite": p, "perte_attendue": p * montant}
    total = float(montant[y == 1].sum())
    sortie = {}
    for nom, prio in priorites.items():
        lignes = []
        for n in analystes:
            a = file_alertes(prio, temps, n * par_analyste)
            manque = float(montant[(~a) & (y == 1)].sum())
            fp = int((a & (y == 0)).sum())
            par_jour = 24 / heures
            lignes.append({"analystes": int(n), "alertes_par_jour": float(a.sum() * par_jour),
                           "fraudes_arretees": int((a & (y == 1)).sum()),
                           "part_montant_arrete": float(1 - manque / total) if total else None,
                           "cout_par_jour": float(n * cout_analyste + (manque + gene * fp) * par_jour)})
        sortie[nom] = {"lignes": lignes, "optimum": min(lignes, key=lambda r: r["cout_par_jour"])}
    return sortie


def adapter(X: pd.DataFrame, fraude: np.ndarray, variables: list[str], honnetes: pd.DataFrame, t, rng) -> pd.DataFrame:
    """Rapproche chaque fraude d'un paiement honnête tiré au hasard, sur les variables visées, d'une fraction t
    (un nombre, ou un tableau d'une fraction par ligne)."""
    X = X.copy()
    t = np.broadcast_to(np.asarray(t, float), (len(X),))[fraude]
    modele = honnetes[variables].to_numpy()[rng.integers(0, len(honnetes), int(fraude.sum()))]
    for j, v in enumerate(variables):
        x = X.loc[fraude, v].to_numpy()
        X.loc[fraude, v] = x + t * (modele[:, j] - x)
    return X


def resistance(gbm, lin, ab, calibrer, appliquer, ajuster_gbm, app, val, tst, variables_modele, importance, seuil,
               k=3, graine=2026) -> dict:
    """Courbe de résistance du modèle actuel, de la régression logistique et d'un modèle réappris avec des fraudes adaptées."""
    rng = np.random.default_rng(graine)
    visees = [r["variable"] for r in importance if r["variable"] not in ("montant_log", "heure")][:k]
    honnetes = app.loc[app.Class == 0, visees]
    y, mt = tst.Class.to_numpy(), tst.Amount.to_numpy()
    fraude = y == 1

    # parade : fraudes de l'apprentissage dupliquées, adaptées d'une fraction tirée au hasard entre 0 et 1
    f_app = app[app.Class == 1]
    copies = pd.concat([f_app] * 5, ignore_index=True)
    copies = adapter(copies, np.ones(len(copies), bool), visees, honnetes, rng.uniform(0, 1, len(copies)), rng)
    app_aug = pd.concat([app, copies], ignore_index=True)
    robuste = ajuster_gbm(app_aug, val)
    ab_r = calibrer(robuste.predict(val[variables_modele]), val.Class.to_numpy())
    # seuil du modèle réappris : même nombre d'alertes que le modèle actuel sur la période de réglage
    p_val = appliquer(gbm.predict(val[variables_modele]), ab)
    part_alertes = float((p_val >= seuil).mean())
    p_val_r = appliquer(robuste.predict(val[variables_modele]), ab_r)
    seuil_r = float(np.quantile(p_val_r, 1 - part_alertes)) if part_alertes > 0 else 1.0

    courbe = []
    for t in NIVEAUX:
        Xt = adapter(tst[variables_modele], fraude, visees, honnetes, t, np.random.default_rng(graine + 1))
        p = appliquer(gbm.predict(Xt), ab)
        pr = appliquer(robuste.predict(Xt), ab_r)
        pl = lin.predict_proba(Xt)[:, 1]
        arrete = lambda prob, s: float(mt[(prob >= s) & fraude].sum() / mt[fraude].sum())
        courbe.append({"adaptation": t,
                       "precision_moyenne": {"gbm": float(average_precision_score(y, p)),
                                             "lineaire": float(average_precision_score(y, pl)),
                                             "gbm_reappris": float(average_precision_score(y, pr))},
                       "fraudes_arretees": {"gbm": int(((p >= seuil) & fraude).sum()), "gbm_reappris": int(((pr >= seuil_r) & fraude).sum())},
                       "part_montant_arrete": {"gbm": arrete(p, seuil), "gbm_reappris": arrete(pr, seuil_r)},
                       "alertes_honnetes": {"gbm": int(((p >= seuil) & ~fraude).sum()), "gbm_reappris": int(((pr >= seuil_r) & ~fraude).sum())}})
    return {"variables_visees": visees, "fraudes": int(fraude.sum()), "courbe": courbe, "seuil_reappris": seuil_r}
