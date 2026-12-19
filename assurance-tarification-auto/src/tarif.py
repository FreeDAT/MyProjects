"""Moteur de tarification : prime pure = fréquence des sinistres × coût moyen d'un sinistre.

Deux tarifs sont construits sur les mêmes 80 % de contrats et comparés sur les 20 % restants :
- le tarif « actuariel » classique : modèles linéaires généralisés (Poisson pour la fréquence, Gamma pour le coût),
  dont les coefficients donnent directement une grille de coefficients multiplicateurs ;
- un tarif par gradient boosting (LightGBM), avec une contrainte de monotonie sur le bonus-malus.
Le résultat alimente le tableau de bord (docs/), l'API de cotation (src/api.py) et la simulation de marché.
"""
from __future__ import annotations

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import statsmodels.api as sm
from sklearn.metrics import mean_gamma_deviance, mean_poisson_deviance

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
MODELE = OUT / "modele"
GRAINE = 2026
CHARGEMENT = 0.25          # frais de gestion, commissions et marge, en proportion de la prime pure

# Classes tarifaires du modèle linéaire : (borne basse incluse, libellé)
BANDES = {
    "age_conducteur": [(18, "18-20"), (21, "21-25"), (26, "26-30"), (31, "31-40"), (41, "41-50"), (51, "51-60"), (61, "61-70"), (71, "71+")],
    "age_vehicule": [(0, "neuf"), (1, "1-2 ans"), (3, "3-5 ans"), (6, "6-10 ans"), (11, "11-15 ans"), (16, "16 ans et +")],
    "puissance": [(4, "4"), (5, "5"), (6, "6"), (7, "7"), (8, "8"), (9, "9"), (10, "10 et +")],
    "bonus_malus": [(50, "50 (bonus max.)"), (51, "51-60"), (61, "61-75"), (76, "76-90"), (91, "91-100"), (101, "101-125"), (126, "126 et +")],
}
CATEGORIELLES = ["zone", "marque", "carburant", "region"]
VARIABLES_FREQ = list(BANDES) + CATEGORIELLES
LIBELLES = {"age_conducteur": "Âge du conducteur", "age_vehicule": "Âge du véhicule", "puissance": "Puissance fiscale",
            "bonus_malus": "Bonus-malus", "zone": "Zone (densité)", "marque": "Marque", "carburant": "Carburant", "region": "Région",
            "densite": "Densité (hab./km²)"}
# Variables brutes du gradient boosting
NUMERIQUES_GBM = ["age_conducteur", "age_vehicule", "puissance", "bonus_malus", "densite"]
GBM_VARS = NUMERIQUES_GBM + CATEGORIELLES


# ---------------------------------------------------------------- préparation

def bander(x: pd.Series, bandes: list[tuple[int, str]]) -> pd.Series:
    bornes = [b for b, _ in bandes][1:]
    return pd.Series(np.array([l for _, l in bandes])[np.searchsorted(bornes, x.to_numpy(), side="right")], index=x.index)


def classes(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for v, b in BANDES.items():
        out[v] = bander(df[v], b)
    for v in CATEGORIELLES:
        out[v] = df[v].astype(str)
    return out


def references(cl: pd.DataFrame, poids: pd.Series) -> dict[str, str]:
    """Niveau de référence de chaque variable : le plus exposé."""
    return {v: str(poids.groupby(cl[v]).sum().idxmax()) for v in cl.columns}


def matrice(cl: pd.DataFrame, variables: list[str], niveaux: dict[str, list[str]], ref: dict[str, str]) -> pd.DataFrame:
    cols = {}
    for v in variables:
        for niv in niveaux[v]:
            if niv != ref[v]:
                cols[f"{v}={niv}"] = (cl[v] == niv).astype(np.float64)
    X = pd.DataFrame(cols, index=cl.index)
    X.insert(0, "const", 1.0)
    return X


def separer(n: int, part_test: float = 0.2, graine: int = GRAINE) -> np.ndarray:
    return np.random.default_rng(graine).random(n) < part_test


# ---------------------------------------------------------------- modèles linéaires généralisés

def glm(df: pd.DataFrame, variables: list[str], cible: str, famille, poids=None, offset=None):
    cl = classes(df)
    ref = references(cl, df["exposition"])
    niveaux = {v: sorted(cl[v].unique(), key=lambda s: ([l for _, l in BANDES[v]].index(s) if v in BANDES else s)) for v in variables}
    X = matrice(cl, variables, niveaux, ref)
    m = sm.GLM(df[cible].to_numpy(), X, family=famille, var_weights=poids, offset=offset).fit()
    return {"intercept": float(m.params["const"]), "ref": {v: ref[v] for v in variables}, "niveaux": niveaux,
            "coef": {k: float(b) for k, b in m.params.items() if k != "const"},
            "se": {k: float(s) for k, s in m.bse.items() if k != "const"}, "aic": float(m.aic)}


def predire_glm(g: dict, df: pd.DataFrame) -> np.ndarray:
    cl = classes(df)
    eta = np.full(len(df), g["intercept"])
    for k, b in g["coef"].items():
        v, niv = k.split("=", 1)
        eta += b * (cl[v] == niv).to_numpy()
    return np.exp(eta)


GAMMA = sm.families.Gamma(sm.families.links.Log())


def selection_cout(s: pd.DataFrame, candidats: list[str] = VARIABLES_FREQ, plis: int = 5) -> tuple[list[str], list[dict]]:
    """Sélection pas à pas des variables du coût moyen par validation croisée en 5 plis sur les sinistres d'apprentissage,
    avec la règle d'un écart-type : on garde le modèle le plus simple dont la déviance moyenne reste à moins d'une erreur
    type du meilleur. Le coût d'un sinistre est très bruité ; sans cette règle, la sélection suit le hasard des plis."""
    pli = np.random.default_rng(GRAINE + 3).integers(0, plis, len(s))

    def deviance(variables):
        d = []
        for k in range(plis):
            a, v = s[pli != k], s[pli == k]
            if variables:
                g = glm(a, variables, "cout_moyen", GAMMA, poids=a.nb_sinistres.to_numpy())
                pred = predire_glm(g, v)
            else:
                pred = np.full(len(v), np.average(a.cout_moyen, weights=a.nb_sinistres))
            d.append(mean_gamma_deviance(v.cout_moyen, pred, sample_weight=v.nb_sinistres))
        return float(np.mean(d)), float(np.std(d, ddof=1) / np.sqrt(plis))

    retenues, (meilleure, et) = [], deviance([])
    etapes = [{"variables": [], "deviance": meilleure, "erreur_type": et}]
    while True:
        essais = {c: deviance(retenues + [c]) for c in candidats if c not in retenues}
        if not essais:
            break
        c, (d, e) = min(essais.items(), key=lambda kv: kv[1][0])
        etapes.append({"variables": retenues + [c], "deviance": d, "erreur_type": e})
        if d >= meilleure - 1e-4:
            break
        retenues, meilleure = retenues + [c], d
    # règle d'un écart-type : le modèle le plus simple à moins d'une erreur type du meilleur
    meilleur = min(etapes, key=lambda e: e["deviance"])
    choisi = next(e for e in etapes if e["deviance"] <= meilleur["deviance"] + meilleur["erreur_type"])
    for e in etapes:
        e["retenue"] = e is choisi
    return list(choisi["variables"]), etapes


def ajuster_glm(app: pd.DataFrame) -> tuple[dict, dict, list[dict]]:
    freq = glm(app, VARIABLES_FREQ, "nb_modele", sm.families.Poisson(), offset=np.log(app["exposition"].to_numpy()))
    s = app[app.nb_modele > 0].copy()
    s["cout_moyen"] = s.cout_ecrete / s.nb_sinistres
    variables, etapes = selection_cout(s)
    cout = glm(s, variables, "cout_moyen", GAMMA, poids=s.nb_sinistres.to_numpy()) if variables else \
        {"intercept": float(np.log(np.average(s.cout_moyen, weights=s.nb_sinistres))), "ref": {}, "niveaux": {}, "coef": {}, "se": {}, "aic": None}
    return freq, cout, etapes


def grille(freq: dict, cout: dict) -> list[dict]:
    """Grille tarifaire : coefficient multiplicateur de chaque modalité (fréquence × coût), référence = 1."""
    lignes = []
    for v in VARIABLES_FREQ:
        for niv in freq["niveaux"][v]:
            k = f"{v}={niv}"
            bf, bc = freq["coef"].get(k, 0.0), cout["coef"].get(k, 0.0)
            se = np.hypot(freq["se"].get(k, 0.0), cout["se"].get(k, 0.0))
            lignes.append({"variable": v, "modalite": niv, "reference": niv == freq["ref"][v], "frequence": float(np.exp(bf)),
                           "cout": float(np.exp(bc)), "coefficient": float(np.exp(bf + bc)),
                           "bas": float(np.exp(bf + bc - 1.96 * se)), "haut": float(np.exp(bf + bc + 1.96 * se))})
    return lignes


# ---------------------------------------------------------------- gradient boosting

def codes_categories(df: pd.DataFrame) -> dict[str, list[str]]:
    return {v: sorted(df[v].astype(str).unique()) for v in CATEGORIELLES}


def matrice_gbm(df: pd.DataFrame, cats: dict[str, list[str]]) -> pd.DataFrame:
    X = df[NUMERIQUES_GBM].astype(float).copy()
    for v in CATEGORIELLES:
        X[v] = pd.Categorical(df[v].astype(str), categories=cats[v]).codes.astype(float)
    return X[GBM_VARS]


PARAMS = {"learning_rate": 0.05, "num_leaves": 31, "min_child_samples": 300, "feature_fraction": 0.85, "bagging_fraction": 0.85,
          "bagging_freq": 1, "lambda_l2": 5.0, "cat_smooth": 20, "max_bin": 255, "verbose": -1, "seed": GRAINE, "num_threads": 0}
MONOTONE = [1 if v == "bonus_malus" else 0 for v in GBM_VARS]


def ajuster_gbm(app: pd.DataFrame, cats: dict, max_arbres: int = 2000) -> tuple[lgb.Booster, lgb.Booster]:
    val = separer(len(app), 0.1, GRAINE + 1)
    X = matrice_gbm(app, cats)
    init = np.log(app.exposition.to_numpy())
    y = app.nb_modele.to_numpy()
    d_app = lgb.Dataset(X[~val], y[~val], init_score=init[~val], categorical_feature=CATEGORIELLES, free_raw_data=False)
    d_val = lgb.Dataset(X[val], y[val], init_score=init[val], categorical_feature=CATEGORIELLES, reference=d_app)
    freq = lgb.train({**PARAMS, "objective": "poisson", "monotone_constraints": MONOTONE}, d_app, max_arbres, valid_sets=[d_val],
                     callbacks=[lgb.early_stopping(100, verbose=False)])
    s = app[app.nb_modele > 0]
    vs = val[app.nb_modele.to_numpy() > 0]
    Xs, ys, ws = matrice_gbm(s, cats), (s.cout_ecrete / s.nb_sinistres).to_numpy(), s.nb_sinistres.to_numpy().astype(float)
    p = {**PARAMS, "objective": "gamma", "num_leaves": 7, "min_child_samples": 400, "learning_rate": 0.03}
    d_app = lgb.Dataset(Xs[~vs], ys[~vs], weight=ws[~vs], categorical_feature=CATEGORIELLES, free_raw_data=False)
    d_val = lgb.Dataset(Xs[vs], ys[vs], weight=ws[vs], categorical_feature=CATEGORIELLES, reference=d_app)
    cout = lgb.train(p, d_app, max_arbres, valid_sets=[d_val], callbacks=[lgb.early_stopping(100, verbose=False)])
    return freq, cout


def exporter_arbres(booster: lgb.Booster, decimales: int = 6) -> dict:
    """Arbres compacts pour le navigateur : une feuille est un nombre, un nœud [variable, seuil, gauche, droite],
    le seuil étant un nombre (aller à gauche si x <= seuil) ou une liste de modalités (aller à gauche si x en fait partie)."""
    modele = booster.dump_model()

    def noeud(n):
        if "leaf_value" in n:
            return round(float(n["leaf_value"]), decimales)
        if n["decision_type"] == "==":
            seuil = sorted(int(c) for c in str(n["threshold"]).split("||"))
        else:
            seuil = round(float(n["threshold"]), decimales)
        return [int(n["split_feature"]), seuil, noeud(n["left_child"]), noeud(n["right_child"])]

    return {"variables": modele["feature_names"], "arbres": [noeud(t["tree_structure"]) for t in modele["tree_info"]]}


def evaluer_arbres(export: dict, X: np.ndarray) -> np.ndarray:
    """Même calcul que la page web : somme des feuilles atteintes (score brut, sans l'exposition)."""
    def feuille(n, x):
        while isinstance(n, list):
            f, s, g, d = n
            n = g if ((x[f] in s) if isinstance(s, list) else (x[f] <= s)) else d
        return n
    return np.array([sum(feuille(a, x) for a in export["arbres"]) for x in X])


def frequence_gbm(m: lgb.Booster, X: pd.DataFrame) -> np.ndarray:
    return np.exp(m.predict(X, raw_score=True))      # par année d'assurance (le modèle a appris log(exposition) à part)


# ---------------------------------------------------------------- évaluation

def lorenz(prime: np.ndarray, cout: np.ndarray, expo: np.ndarray, points: int = 101) -> tuple[np.ndarray, np.ndarray, float]:
    """Courbe de Lorenz ordonnée (contrats triés du moins cher au plus cher) et indice de Gini."""
    o = np.argsort(prime, kind="stable")
    x = np.concatenate([[0], np.cumsum(expo[o])]) / expo.sum()
    y = np.concatenate([[0], np.cumsum(cout[o])]) / cout.sum()
    gini = 1 - 2 * np.trapezoid(y, x)
    grille_x = np.linspace(0, 1, points)
    return grille_x, np.interp(grille_x, x, y), float(gini)


def double_lift(glm_pp, gbm_pp, cout, expo, n: int = 10) -> list[dict]:
    """Contrats classés par rapport tarif GBM / tarif GLM : là où les deux tarifs divergent, lequel a raison ?"""
    r = gbm_pp / glm_pp
    o = np.argsort(r)
    cum = np.cumsum(expo[o]) / expo.sum()
    groupe = np.minimum((cum * n).astype(int), n - 1)
    moyenne = cout.sum() / expo.sum()
    lignes = []
    for k in range(n):
        i = o[groupe == k]
        e = expo[i].sum()
        lignes.append({"groupe": k + 1, "rapport_median": float(np.median(r[i])), "observe": float(cout[i].sum() / e / moyenne),
                       "glm": float((glm_pp[i] * expo[i]).sum() / e / moyenne), "gbm": float((gbm_pp[i] * expo[i]).sum() / e / moyenne),
                       "exposition": float(e)})
    return lignes


def simuler_marche(pa, pb, cout, expo, chargement=CHARGEMENT, fidelite=0.9, sensibilite=8.0, tours=1) -> dict:
    """Deux assureurs se partagent le marché au départ (moitié chacun au hasard). A tarifie avec le modèle linéaire,
    B avec le gradient boosting. À chaque renouvellement, un assuré reste avec probabilité logistique :
    logit = log(fidelite / (1 - fidelite)) - sensibilite × log(prix actuel / prix concurrent)."""
    Pa, Pb = pa * (1 + chargement) * expo, pb * (1 + chargement) * expo
    chez_a = np.full(len(pa), 0.5)
    a0 = np.log(fidelite / (1 - fidelite))
    for _ in range(tours):
        reste_a = 1 / (1 + np.exp(-(a0 - sensibilite * np.log(Pa / Pb))))
        reste_b = 1 / (1 + np.exp(-(a0 - sensibilite * np.log(Pb / Pa))))
        chez_a = chez_a * reste_a + (1 - chez_a) * (1 - reste_b)

    def bilan(w, P):
        prime, sin = float((w * P).sum()), float((w * cout).sum())
        return {"part_marche": float((w * expo).sum() / expo.sum()), "primes": prime, "sinistres": sin, "s_sur_p": sin / prime,
                "resultat_technique": prime - sin}
    return {"A_glm": bilan(chez_a, Pa), "B_gbm": bilan(1 - chez_a, Pb),
            "depart": {"A_glm": bilan(np.full(len(pa), 0.5), Pa), "B_gbm": bilan(np.full(len(pa), 0.5), Pb)}}


def spirale(pa, pb, cout, expo, annees=8, chargement=CHARGEMENT, fidelite=0.9, sensibilite=8.0, plafond=0.15) -> list[dict]:
    """Antisélection sur plusieurs années. Chaque année : renouvellement aux prix du moment, puis chaque assureur
    constate le rapport sinistres / primes de son portefeuille et corrige son niveau de prix pour revenir à la cible
    1 / (1 + chargement), avec une hausse ou une baisse plafonnée à 15 % par an (lissage commercial). Les clients
    choisissent sur le prix seulement : le coût observé de chaque contrat sert de risque réel, sans fuite."""
    cible = 1 / (1 + chargement)
    a0 = np.log(fidelite / (1 - fidelite))
    ka = kb = 1.0
    chez_a = np.full(len(pa), 0.5)
    trajet = []
    for an in range(annees + 1):
        Pa, Pb = pa * (1 + chargement) * expo * ka, pb * (1 + chargement) * expo * kb
        if an > 0:
            reste_a = 1 / (1 + np.exp(-(a0 - sensibilite * np.log(Pa / Pb))))
            reste_b = 1 / (1 + np.exp(-(a0 - sensibilite * np.log(Pb / Pa))))
            chez_a = chez_a * reste_a + (1 - chez_a) * (1 - reste_b)
        sa, sb = float((chez_a * cout).sum() / (chez_a * Pa).sum()), float(((1 - chez_a) * cout).sum() / ((1 - chez_a) * Pb).sum())
        trajet.append({"annee": an, "part_a": float((chez_a * expo).sum() / expo.sum()), "s_sur_p_a": sa, "s_sur_p_b": sb,
                       "niveau_a": ka, "niveau_b": kb,
                       "resultat_a": float((chez_a * (Pa - cout)).sum()), "resultat_b": float(((1 - chez_a) * (Pb - cout)).sum()),
                       "prime_moyenne_a": float((chez_a * Pa).sum() / (chez_a * expo).sum()),
                       "prime_moyenne_b": float(((1 - chez_a) * Pb).sum() / ((1 - chez_a) * expo).sum())})
        ka *= float(np.clip(sa / cible, 1 - plafond, 1 + plafond))
        kb *= float(np.clip(sb / cible, 1 - plafond, 1 + plafond))
    return trajet


def equite(tst: pd.DataFrame, pp: dict, cout, expo, variables=("age_conducteur", "zone", "region", "bonus_malus", "puissance")) -> dict:
    """Équité actuarielle : pour chaque groupe d'assurés, primes pures prévues / coût réel. 100 % = chacun paie son
    risque ; au-dessus, le groupe subventionne les autres. On mesure aussi l'écart moyen pondéré à 100 %."""
    cl = classes(tst)
    rng = np.random.default_rng(GRAINE)
    out = {}
    for v in variables:
        lignes = []
        for m, idx in cl.groupby(v).groups.items():
            i = np.asarray(idx)
            c, e = float(cout[i].sum()), float(expo[i].sum())
            if e < 2000 or c <= 0:
                continue
            # intervalle à 95 % par bootstrap de Poisson : un groupe dont l'intervalle contient 100 % ne s'écarte
            # pas de son risque au-delà du hasard des sinistres
            w = rng.poisson(1.0, size=(200, len(i)))
            ic = {}
            for k in ("glm", "gbm"):
                r = (w @ (pp[k][i] * expo[i])) / np.maximum(w @ cout[i], 1e-9)
                ic[k] = [float(np.quantile(r, 0.025)), float(np.quantile(r, 0.975))]
            lignes.append({"groupe": str(m), "exposition": e, "cout_par_an": c / e,
                           "glm": float((pp["glm"][i] * expo[i]).sum() / c), "gbm": float((pp["gbm"][i] * expo[i]).sum() / c),
                           "ic_glm": ic["glm"], "ic_gbm": ic["gbm"],
                           "significatif_glm": not (ic["glm"][0] <= 1 <= ic["glm"][1]),
                           "significatif_gbm": not (ic["gbm"][0] <= 1 <= ic["gbm"][1])})
        ordre = [l for _, l in BANDES[v]] if v in BANDES else sorted(r["groupe"] for r in lignes)
        lignes.sort(key=lambda r: ordre.index(r["groupe"]) if r["groupe"] in ordre else 99)
        w = np.array([r["exposition"] for r in lignes])
        ecart = {k: float(np.average([abs(r[k] - 1) for r in lignes], weights=w)) for k in ("glm", "gbm")}
        out[v] = {"groupes": lignes, "ecart_moyen": ecart}
    return out


def contributions(m: lgb.Booster, X: pd.DataFrame) -> np.ndarray:
    return m.predict(X, pred_contrib=True)        # valeurs de Shapley exactes des arbres (échelle log)


# ---------------------------------------------------------------- programme principal

def main() -> None:
    df = pd.read_parquet(DATA / "contrats.parquet")
    qualite = json.loads((DATA / "qualite.json").read_text())
    test = separer(len(df))
    app, tst = df[~test].reset_index(drop=True), df[test].reset_index(drop=True)
    # sinistres graves : la part au-delà du seuil est répartie sur toutes les années d'assurance
    charge_grave = float((app.cout_brut - app.cout_ecrete).sum() / app.exposition.sum())

    f_glm, c_glm, selection = ajuster_glm(app)
    cats = codes_categories(df)
    f_gbm, c_gbm = ajuster_gbm(app, cats)

    Xt = matrice_gbm(tst, cats)
    freq = {"glm": predire_glm(f_glm, tst), "gbm": frequence_gbm(f_gbm, Xt)}
    cout_m = {"glm": predire_glm(c_glm, tst), "gbm": c_gbm.predict(Xt)}
    pp = {k: freq[k] * cout_m[k] + charge_grave for k in freq}
    expo = tst.exposition.to_numpy()
    observe = tst.cout_ecrete.to_numpy() + charge_grave * expo           # coût attendu des graves inclus
    freq_obs = (tst.nb_modele / tst.exposition).to_numpy()
    moyenne_app = app.nb_modele.sum() / app.exposition.sum()

    sin = tst.nb_modele.to_numpy() > 0
    cm_obs = (tst.cout_ecrete / tst.nb_sinistres.where(tst.nb_sinistres > 0)).to_numpy()[sin]
    w_cm = tst.nb_sinistres.to_numpy()[sin].astype(float)
    cm_app = float((app.cout_ecrete.sum()) / app.nb_sinistres.sum())

    metriques = {
        "deviance_frequence": {"constante": float(mean_poisson_deviance(freq_obs, np.full(len(tst), moyenne_app), sample_weight=expo)),
                                "glm": float(mean_poisson_deviance(freq_obs, freq["glm"], sample_weight=expo)),
                                "gbm": float(mean_poisson_deviance(freq_obs, freq["gbm"], sample_weight=expo))},
        "deviance_cout": {"constante": float(mean_gamma_deviance(cm_obs, np.full(sin.sum(), cm_app), sample_weight=w_cm)),
                           "glm": float(mean_gamma_deviance(cm_obs, cout_m["glm"][sin], sample_weight=w_cm)),
                           "gbm": float(mean_gamma_deviance(cm_obs, cout_m["gbm"][sin], sample_weight=w_cm))},
        "calibration": {"observe": float(observe.sum()), "glm": float((pp["glm"] * expo).sum()), "gbm": float((pp["gbm"] * expo).sum())},
        "arbres": {"frequence": f_gbm.num_trees(), "cout": c_gbm.num_trees()},
        "selection_cout": selection,
    }
    courbes = {}
    sinistres_obs = tst.cout_ecrete.to_numpy()          # classement jugé sur les sinistres réels (hors charge forfaitaire des graves)
    for k in ("glm", "gbm"):
        x, y, g = lorenz(pp[k], sinistres_obs, expo)
        courbes[k] = {"y": np.round(y, 5).tolist(), "gini": g}
    x, y, g = lorenz(sinistres_obs / expo, sinistres_obs, expo)
    courbes["oracle"] = {"y": np.round(y, 5).tolist(), "gini": g}
    courbes["x"] = np.round(x, 3).tolist()
    for k in ("glm", "gbm"):
        metriques[f"gini_{k}"] = courbes[k]["gini"]

    lift = double_lift(pp["glm"], pp["gbm"], observe, expo)
    rapport = pp["gbm"] / pp["glm"]
    bornes = [0, 0.7, 0.8, 0.9, 0.95, 1.05, 1.1, 1.2, 1.3, np.inf]
    impact = [{"de": bornes[i], "a": None if np.isinf(bornes[i + 1]) else bornes[i + 1],
               "part": float(expo[(rapport >= bornes[i]) & (rapport < bornes[i + 1])].sum() / expo.sum())} for i in range(len(bornes) - 1)]
    marche = simuler_marche(pp["glm"], pp["gbm"], observe, expo)
    trajet = spirale(pp["glm"], pp["gbm"], observe, expo)
    audit = equite(tst, pp, observe, expo)

    # importance des variables (valeurs de Shapley moyennes en valeur absolue, échelle log de la prime)
    ech = np.random.default_rng(GRAINE).choice(len(tst), 20_000, replace=False)
    phi = np.abs(contributions(f_gbm, Xt.iloc[ech])[:, :-1]) + np.abs(contributions(c_gbm, Xt.iloc[ech])[:, :-1])
    importance = sorted(({"variable": v, "libelle": LIBELLES[v], "valeur": float(phi[:, j].mean())} for j, v in enumerate(GBM_VARS)),
                        key=lambda r: -r["valeur"])

    # portefeuille : fréquence et coût observés par classe, pour les graphiques
    cl = classes(df)
    profils = {}
    for v in VARIABLES_FREQ:
        g = df.groupby(cl[v]).agg(expo=("exposition", "sum"), nb=("nb_modele", "sum"), cout=("cout_ecrete", "sum"), sin=("nb_sinistres", "sum"))
        ordre = f_glm["niveaux"][v]
        g = g.reindex(ordre)
        profils[v] = [{"modalite": m, "exposition": float(r.expo), "frequence": float(r.nb / r.expo),
                       "cout_moyen": float(r.cout / r.sin) if r.sin else None} for m, r in g.iterrows()]

    MODELE.mkdir(parents=True, exist_ok=True)
    f_gbm.save_model(MODELE / "gbm_frequence.txt")
    c_gbm.save_model(MODELE / "gbm_cout.txt")
    tarif = {"glm_frequence": f_glm, "glm_cout": c_glm, "bandes": BANDES, "categories": cats, "variables_gbm": GBM_VARS,
             "charge_grave": charge_grave, "chargement": CHARGEMENT, "libelles": LIBELLES}
    (MODELE / "tarif.json").write_text(json.dumps(tarif, ensure_ascii=False))

    portefeuille = {"contrats": int(len(df)), "exposition": float(df.exposition.sum()), "sinistres": int(df.nb_sinistres.sum()),
                    "frequence": float(df.nb_modele.sum() / df.exposition.sum()), "cout_moyen": float(df.cout_ecrete.sum() / df.nb_sinistres.sum()),
                    "cout_moyen_brut": float(df.cout_brut.sum() / df.nb_sinistres.sum()),
                    "prime_pure_moyenne": float((df.cout_ecrete.sum() + charge_grave * df.exposition.sum()) / df.exposition.sum()),
                    "contrats_test": int(len(tst)), "charge_grave": charge_grave}
    resultats = {"portefeuille": portefeuille, "qualite": qualite, "metriques": metriques, "double_lift": lift, "impact": impact,
                 "marche_defaut": marche, "importance": importance, "chargement": CHARGEMENT,
                 "spirale": trajet, "equite": audit}
    OUT.mkdir(exist_ok=True)
    (OUT / "resultats.json").write_text(json.dumps(resultats, ensure_ascii=False, indent=1))

    # page web : grille, arbres compacts, échantillon de contrats de test pour la simulation de marché
    ech = np.random.default_rng(GRAINE + 2).choice(len(tst), 25_000, replace=False)
    echantillon = np.column_stack([np.round(expo[ech], 4), np.round(pp["glm"][ech], 2), np.round(pp["gbm"][ech], 2), np.round(observe[ech], 2)])
    web = {**resultats, "grille": grille(f_glm, c_glm), "profils": profils, "lorenz": courbes, "libelles": LIBELLES,
           "echantillon": echantillon.tolist()}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "donnees.json").write_text(json.dumps(web, ensure_ascii=False, separators=(",", ":")))
    (DOCS / "modele.json").write_text(json.dumps({"tarif": tarif, "frequence": exporter_arbres(f_gbm), "cout": exporter_arbres(c_gbm)},
                                                 ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({k: metriques[k] for k in metriques}, indent=1), json.dumps(marche, indent=1), sep="\n")
    for r in trajet:
        print(r["annee"], f"part A {r['part_a']:.3f}  S/P A {r['s_sur_p_a']:.3f} B {r['s_sur_p_b']:.3f}  niveau A {r['niveau_a']:.3f} B {r['niveau_b']:.3f}  résultat A {r['resultat_a']/1e6:.2f} M€ B {r['resultat_b']/1e6:.2f} M€")
    for v, a in audit.items():
        print(v, {k: round(x, 3) for k, x in a["ecart_moyen"].items()}, [(g["groupe"], round(g["glm"], 2), round(g["gbm"], 2), [round(x, 2) for x in g["ic_gbm"]], g["significatif_glm"], g["significatif_gbm"]) for g in a["groupes"]])


if __name__ == "__main__":
    main()
