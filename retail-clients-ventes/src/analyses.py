"""Pilotage clients et ventes d'un distributeur alimentaire : activité, magasins, cohortes, segments RFM, et prévision
client par client des dépenses des quatre semaines suivantes et des fortes baisses d'activité.

Le jeu ne contient que des clients actifs à la fin de la période (tous ont acheté après le 18 février 2019) : il est
sélectionné sur son résultat. La vraie attrition n'y est donc pas mesurable, et la hausse apparente de l'activité
au fil des semaines vient en partie de cette sélection. Le diagnostic est calculé et affiché.

La prévision se place au 18 février 2019 : tout ce qui est connu avant sert à construire les variables, les quatre
semaines suivantes (19 février – 18 mars) servent à juger. Les clients sont partagés en deux moitiés : chaque moitié
est prédite par un modèle appris sur l'autre, ce qui permet d'additionner les prévisions de tous les clients.
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
COUPURE = pd.Timestamp("2019-02-19")          # premier jour de la période à prévoir
HORIZON = 28
DEBUT = pd.Timestamp("2018-11-22")            # premier jour complet
GRAINE = 2026


def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute("SET enable_progress_bar = false")
    for t in ("dim_client", "fait_transactions", "dim_magasin", "fait_ventes_jour"):
        c.execute(f"CREATE VIEW {t} AS SELECT * FROM '{DATA / (t + '.parquet')}'")
    return c


# ---------------------------------------------------------------- activité, magasins, cohortes, segments

def activite(c) -> dict:
    jours = c.execute(f"""SELECT jour, COUNT(*) AS tickets, SUM(montant) AS ca, COUNT(DISTINCT client_id) AS clients
                          FROM fait_transactions WHERE jour >= DATE '{DEBUT.date()}' GROUP BY 1 ORDER BY 1""").df()
    jours["jour"] = pd.to_datetime(jours.jour)
    sem = jours.assign(js=jours.jour.dt.dayofweek).groupby("js")[["tickets", "ca"]].mean()
    tot = c.execute(f"SELECT COUNT(*), SUM(montant), COUNT(DISTINCT client_id) FROM fait_transactions WHERE jour >= DATE '{DEBUT.date()}'").fetchone()
    return {"jours": [{"jour": d.strftime("%Y-%m-%d"), "tickets": int(t), "ca": float(a), "clients": int(k)} for d, t, a, k in jours.itertuples(index=False)],
            "semaine": [{"jour": int(j), "tickets": float(r.tickets), "ca": float(r.ca)} for j, r in sem.iterrows()],
            "total": {"tickets": int(tot[0]), "ca": float(tot[1]), "clients": int(tot[2]), "panier_moyen": float(tot[1] / tot[0]),
                      "tickets_par_client": float(tot[0] / tot[2]), "jours": int(len(jours))},
            "pic": {"jour": jours.loc[jours.ca.idxmax(), "jour"].strftime("%Y-%m-%d"), "ca": float(jours.ca.max()),
                    "rapport_mediane": float(jours.ca.max() / jours.ca.median())}}


def magasins(c) -> dict:
    ca = np.sort(c.execute("SELECT chiffre_affaires FROM dim_magasin").df().chiffre_affaires.to_numpy())[::-1]
    cum = np.cumsum(ca) / ca.sum()
    parts = np.linspace(0, 1, 51)
    clients_magasins = c.execute("""SELECT quantile_cont(n, 0.5), AVG(n) FROM
                                    (SELECT client_id, COUNT(DISTINCT magasin_id) n FROM fait_transactions GROUP BY 1)""").fetchone()
    return {"nombre": int(len(ca)), "pareto": [float(np.interp(p, np.arange(1, len(ca) + 1) / len(ca), cum)) for p in parts],
            "part_ca_10pct": float(cum[int(0.1 * len(ca)) - 1]), "part_ca_20pct": float(cum[int(0.2 * len(ca)) - 1]),
            "magasins_par_client_median": float(clients_magasins[0]), "magasins_par_client_moyen": float(clients_magasins[1])}


def cohortes(c) -> list[dict]:
    """Clients regroupés par trimestre d'obtention de la carte : part active et dépense par client actif, mois par mois."""
    df = c.execute(f"""
        WITH m AS (SELECT client_id, date_trunc('month', jour) AS mois, SUM(montant) AS ca FROM fait_transactions
                   WHERE jour >= DATE '2018-12-01' AND jour < DATE '2019-03-01' GROUP BY 1, 2),
             k AS (SELECT client_id, date_trunc('quarter', date_carte) AS trimestre FROM dim_client WHERE date_carte < DATE '2018-12-01')
        SELECT k.trimestre, m.mois, COUNT(DISTINCT m.client_id) AS actifs, SUM(m.ca) AS ca,
               (SELECT COUNT(*) FROM k k2 WHERE k2.trimestre = k.trimestre) AS taille
        FROM k JOIN m USING (client_id) GROUP BY 1, 2 ORDER BY 1, 2""").df()
    return [{"cohorte": f"{t.year} T{(t.month - 1) // 3 + 1}", "mois": m.strftime("%Y-%m"), "taille": int(n), "part_active": float(a / n),
             "ca_par_actif": float(ca / a)} for t, m, a, ca, n in df.itertuples(index=False)]


SEGMENTS = ["Champions", "Fidèles", "Nouveaux ou réactivés", "À surveiller", "À risque", "Endormis"]


def segmenter(r: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Segments à partir des notes de récence et de fréquence (1 à 5, 5 = meilleur)."""
    seg = np.full(len(r), "À surveiller", dtype=object)
    seg[(r >= 4) & (f >= 4)] = "Champions"
    seg[(r == 3) & (f >= 4)] = "Fidèles"
    seg[(r >= 4) & (f <= 2)] = "Nouveaux ou réactivés"
    seg[(r <= 2) & (f >= 3)] = "À risque"
    seg[(r <= 2) & (f <= 2)] = "Endormis"
    return seg


def notes(x: pd.Series, inverse: bool = False) -> np.ndarray:
    rang = x.rank(method="first", ascending=not inverse)
    return np.ceil(rang / len(x) * 5).clip(1, 5).astype(int).to_numpy()


def rfm(c, fin: pd.Timestamp) -> pd.DataFrame:
    df = c.execute(f"""SELECT client_id, DATE '{fin.date()}' - MAX(jour) AS recence, COUNT(*) AS frequence, SUM(montant) AS montant
                       FROM fait_transactions WHERE jour < DATE '{fin.date()}' GROUP BY 1""").df()
    df["R"], df["F"], df["M"] = notes(df.recence, inverse=True), notes(df.frequence), notes(df.montant)
    df["segment"] = segmenter(df.R.to_numpy(), df.F.to_numpy())
    return df


def resume_segments(df: pd.DataFrame) -> list[dict]:
    tot = df.montant.sum()
    out = []
    for s in SEGMENTS:
        d = df[df.segment == s]
        out.append({"segment": s, "clients": int(len(d)), "part_clients": float(len(d) / len(df)), "part_ca": float(d.montant.sum() / tot),
                    "recence_mediane": float(d.recence.median()), "tickets_moyen": float(d.frequence.mean()), "panier_moyen": float(d.montant.sum() / d.frequence.sum())})
    return out


# ---------------------------------------------------------------- prévision client par client

def variables(c, coupure: pd.Timestamp = COUPURE) -> pd.DataFrame:
    d = coupure.date()
    df = c.execute(f"""
        WITH t AS (SELECT * FROM fait_transactions WHERE jour < DATE '{d}' AND jour >= DATE '{DEBUT.date()}'),
             g AS (SELECT client_id, jour, LAG(jour) OVER (PARTITION BY client_id ORDER BY horodatage) AS prec FROM t)
        SELECT t.client_id,
               DATE '{d}' - MAX(jour)                                            AS recence,
               COUNT(*)                                                           AS tickets,
               COUNT(DISTINCT jour)                                               AS jours_achat,
               SUM(montant)                                                       AS depense,
               AVG(montant)                                                       AS panier_moyen,
               STDDEV_SAMP(montant)                                               AS panier_ecart,
               COUNT(*) FILTER (WHERE jour >= DATE '{d}' - 28)                    AS tickets_28j,
               COUNT(*) FILTER (WHERE jour >= DATE '{d}' - 14)                    AS tickets_14j,
               COALESCE(SUM(montant) FILTER (WHERE jour >= DATE '{d}' - 28), 0)   AS depense_28j,
               COALESCE(SUM(montant) FILTER (WHERE jour < DATE '{d}' - 28 AND jour >= DATE '{d}' - 56), 0) AS depense_28j_avant,
               COUNT(DISTINCT magasin_id)                                         AS magasins,
               AVG(lignes)                                                        AS lignes_par_ticket,
               SUM(points_depenses)                                               AS points_depenses,
               SUM(points_promo)                                                  AS points_promo,
               AVG(CASE WHEN dayofweek(jour) IN (0, 6) THEN 1 ELSE 0 END)         AS part_week_end,
               MIN(jour) - DATE '{DEBUT.date()}'                                  AS premier_achat
        FROM t GROUP BY t.client_id""").df()
    ecarts = c.execute(f"""SELECT client_id, AVG(jour - prec) AS ecart_moyen FROM
                           (SELECT client_id, jour, LAG(jour) OVER (PARTITION BY client_id ORDER BY jour) AS prec
                            FROM (SELECT DISTINCT client_id, jour FROM fait_transactions WHERE jour < DATE '{d}')) WHERE prec IS NOT NULL GROUP BY 1""").df()
    cl = c.execute(f"""SELECT client_id, age, genre, DATE '{d}' - date_carte AS anciennete,
                              DATE '{d}' - date_premiere_utilisation_points AS anciennete_points FROM dim_client""").df()
    cible = c.execute(f"""SELECT client_id, SUM(montant) AS depense_future, COUNT(*) AS tickets_futurs FROM fait_transactions
                          WHERE jour >= DATE '{d}' AND jour < DATE '{d}' + {HORIZON} GROUP BY 1""").df()
    df = df.merge(ecarts, on="client_id", how="left").merge(cl, on="client_id", how="left").merge(cible, on="client_id", how="left")
    df["depense_future"] = df.depense_future.fillna(0.0)
    df["inactif"] = (df.depense_future <= 0).astype(int)
    df["baisse"] = (df.depense_future < 0.5 * df.depense_28j).astype(int)          # dépense divisée au moins par deux
    df["tendance"] = (df.depense_28j + 1) / (df.depense_28j_avant + 1)
    df["genre"] = df.genre.map({"F": 0, "M": 1}).astype(float)
    return df


X_VARS = ["recence", "tickets", "jours_achat", "depense", "panier_moyen", "panier_ecart", "tickets_28j", "tickets_14j", "depense_28j",
          "depense_28j_avant", "tendance", "magasins", "lignes_par_ticket", "points_depenses", "points_promo", "part_week_end",
          "premier_achat", "ecart_moyen", "age", "genre", "anciennete", "anciennete_points"]
LIBELLES = {"recence": "jours depuis le dernier achat", "tickets": "nombre de tickets", "jours_achat": "jours d'achat", "depense": "dépense totale",
            "panier_moyen": "panier moyen", "panier_ecart": "variabilité du panier", "tickets_28j": "tickets des 28 derniers jours",
            "tickets_14j": "tickets des 14 derniers jours", "depense_28j": "dépense des 28 derniers jours", "depense_28j_avant": "dépense des 28 jours précédents",
            "tendance": "tendance de la dépense", "magasins": "magasins fréquentés", "lignes_par_ticket": "articles par ticket",
            "points_depenses": "points de fidélité dépensés", "points_promo": "points promotionnels reçus", "part_week_end": "part des achats le week-end",
            "premier_achat": "date du premier achat observé", "ecart_moyen": "écart moyen entre deux jours d'achat", "age": "âge", "genre": "genre",
            "anciennete": "ancienneté de la carte", "anciennete_points": "ancienneté d'utilisation des points"}


def croiser(df: pd.DataFrame, objectif: str, cible: str, arbres: int = 400) -> tuple[np.ndarray, np.ndarray]:
    pli = np.random.default_rng(GRAINE).integers(0, 2, len(df))
    pred, imp = np.zeros(len(df)), np.zeros(len(X_VARS))
    params = {"objective": objectif, "learning_rate": 0.05, "num_leaves": 63, "min_child_samples": 200, "feature_fraction": 0.8,
              "bagging_fraction": 0.8, "bagging_freq": 1, "verbose": -1, "seed": GRAINE, "num_threads": 0}
    if objectif == "tweedie":
        params["tweedie_variance_power"] = 1.3
    for k in (0, 1):
        m = lgb.train(params, lgb.Dataset(df.loc[pli != k, X_VARS], df.loc[pli != k, cible]), arbres)
        pred[pli == k] = m.predict(df.loc[pli == k, X_VARS])
        imp += m.feature_importance("gain")
    return pred, imp / imp.sum()


def deciles(p: np.ndarray, y: np.ndarray, n: int = 10) -> list[dict]:
    o = np.argsort(-p)
    return [{"decile": i + 1, "prevu": float(p[g].mean()), "observe": float(y[g].mean())} for i, g in enumerate(np.array_split(o, n))]


def selection(c) -> dict:
    """Diagnostic : quand les clients du jeu font-ils leur premier et leur dernier achat observé ?"""
    q = lambda col: c.execute(f"""SELECT date_trunc('week', d) AS semaine, COUNT(*) FROM (SELECT client_id, {col}(jour) AS d FROM fait_transactions
                                  GROUP BY 1) GROUP BY 1 ORDER BY 1""").fetchall()  # noqa: E731
    premier, dernier = q("MIN"), q("MAX")
    n = sum(v for _, v in dernier)
    return {"premier": [{"semaine": str(w.date()), "clients": int(v)} for w, v in premier],
            "dernier": [{"semaine": str(w.date()), "clients": int(v)} for w, v in dernier],
            "part_dernier_achat_apres_coupure": float(sum(v for w, v in dernier if w >= COUPURE - pd.Timedelta(days=1)) / n),
            "part_premier_achat_premiere_semaine": float(premier[0][1] / n)}


def prevoir(c) -> dict:
    df = variables(c)
    actifs = df[df.depense_28j > 0].reset_index(drop=True)
    p_baisse, imp_c = croiser(actifs, "binary", "baisse")
    base = np.zeros(len(actifs))
    pli = np.random.default_rng(GRAINE).integers(0, 2, len(actifs))
    simples = ["recence", "tickets_28j", "tendance"]
    for k in (0, 1):
        lr = LogisticRegression(max_iter=1000).fit(np.log1p(actifs.loc[pli != k, simples]), actifs.baisse[pli != k])
        base[pli == k] = lr.predict_proba(np.log1p(actifs.loc[pli == k, simples]))[:, 1]
    depense, imp_r = croiser(df, "tweedie", "depense_future")
    y, naif = df.depense_future.to_numpy(), df.depense_28j.to_numpy()
    wape = lambda pred: float(np.abs(pred - y).sum() / y.sum())  # noqa: E731
    # dépense en jeu : celle des 10 % de clients que le modèle juge les plus susceptibles de réduire fortement leurs achats
    d28 = actifs.depense_28j.to_numpy()
    top = np.argsort(-p_baisse)[: len(actifs) // 10]
    perte_top = float((d28[top] - actifs.depense_future.to_numpy()[top]).clip(0).sum())
    rfm_c = rfm(c, COUPURE).set_index("client_id").reindex(actifs.client_id)
    par_segment = pd.DataFrame({"segment": rfm_c.segment.to_numpy(), "p": p_baisse, "y": actifs.baisse, "d28": d28}).groupby("segment").agg(
        clients=("p", "size"), baisse_prevue=("p", "mean"), baisse_observee=("y", "mean"), depense_28j=("d28", "sum"))
    return {
        "clients": int(len(df)), "clients_actifs_28j": int(len(actifs)), "taux_baisse": float(actifs.baisse.mean()),
        "taux_inactivite": float(df.inactif.mean()),
        "baisse": {"auc_gbm": float(roc_auc_score(actifs.baisse, p_baisse)), "auc_simple": float(roc_auc_score(actifs.baisse, base)),
                   "deciles": deciles(p_baisse, actifs.baisse.to_numpy()),
                   "top10_taux_observe": float(actifs.baisse.to_numpy()[top].mean()), "top10_depense_28j": float(d28[top].sum()),
                   "top10_part_depense": float(d28[top].sum() / d28.sum()), "top10_perte_observee": perte_top},
        "depense": {"wape_gbm": wape(depense), "wape_naif": wape(naif), "total_observe": float(y.sum()), "total_prevu": float(depense.sum()),
                    "total_naif": float(naif.sum()), "deciles": deciles(depense, y)},
        "segments": [{"segment": s, **{k: float(v) for k, v in r.items()}} for s, r in par_segment.reindex(SEGMENTS).dropna().iterrows()],
        "importance_baisse": sorted(({"variable": LIBELLES[v], "valeur": float(i)} for v, i in zip(X_VARS, imp_c)), key=lambda r: -r["valeur"])[:10],
        "importance_depense": sorted(({"variable": LIBELLES[v], "valeur": float(i)} for v, i in zip(X_VARS, imp_r)), key=lambda r: -r["valeur"])[:10],
    }


def main() -> None:
    c = con()
    qualite = json.loads((DATA / "qualite.json").read_text())
    fin = pd.Timestamp("2019-03-19")
    seg = rfm(c, fin)
    res = {"qualite": qualite, "activite": activite(c), "magasins": magasins(c), "cohortes": cohortes(c),
           "segments": resume_segments(seg), "selection": selection(c), "prevision": prevoir(c), "coupure": str(COUPURE.date()), "horizon_jours": HORIZON}
    OUT.mkdir(exist_ok=True)
    resume = {k: v for k, v in res.items() if k not in ("activite", "cohortes", "selection")}
    resume["selection"] = {k: v for k, v in res["selection"].items() if k.startswith("part")}
    resume["activite"] = {k: v for k, v in res["activite"].items() if k != "jours"}
    (OUT / "resultats.json").write_text(json.dumps(resume, ensure_ascii=False, indent=1))
    DOCS.mkdir(exist_ok=True)
    (DOCS / "donnees.json").write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    p = res["prevision"]
    print(json.dumps({"activite": res["activite"]["total"], "pic": res["activite"]["pic"], "magasins": {k: v for k, v in res["magasins"].items() if k != "pareto"},
                      "segments": res["segments"], "baisse": {k: v for k, v in p["baisse"].items() if k != "deciles"},
                      "depense": {k: v for k, v in p["depense"].items() if k != "deciles"}, "taux": [p["taux_baisse"], p["taux_inactivite"]],
                      "selection": {k: v for k, v in res["selection"].items() if k.startswith("part")}, "cohortes": res["cohortes"][:8]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
