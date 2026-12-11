"""Pipeline de données sur les accidents de la route en France (fichiers BAAC, ONISR).

1. Extraction : téléchargement des 4 fichiers annuels depuis data.gouv.fr
2. Chargement : base SQLite normalisée (accidents, lieux, vehicules, usagers)
3. Qualité : rapport de complétude, codes invalides, doublons, intégrité référentielle
4. Analyses SQL : requêtes du dossier sql/, résultats en CSV
5. Machine learning : probabilité qu'un accident soit grave (tué ou blessé hospitalisé)

Usage :
    python src/pipeline.py --annees 2022 2023
    python src/pipeline.py --annees 2023 --dossier data/raw   # fichiers déjà téléchargés
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, classification_report, roc_auc_score, RocCurveDisplay
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT, SQL = ROOT / "data" / "raw", ROOT / "outputs", ROOT / "sql"
DB = ROOT / "data" / "accidents.sqlite"
API = "https://www.data.gouv.fr/api/1/datasets/"
TABLES = {  # motif du nom de fichier -> table
    "accidents": r"^car",  # caracteristiques, carcteristiques (2022), caract (2023)
    "lieux": r"lieux",
    "vehicules": r"v[ée]hicules",
    "usagers": r"usagers",
}


# ---------- 1. Extraction ----------
def telecharger(annees: list[int]) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    rep = requests.get(API, params={"q": "bases de données annuelles des accidents corporels de la circulation routière",
                                    "page_size": 5}, timeout=60).json()
    jeu = next(d for d in rep["data"] if "accidents corporels" in d["title"].lower())
    print("Jeu de données :", jeu["title"])
    for res in jeu["resources"]:
        nom = (res.get("title") or res["url"].rsplit("/", 1)[-1]).lower()
        for annee in annees:
            if str(annee) in nom and nom.endswith(".csv") and any(re.search(m, nom.rsplit("/", 1)[-1]) for m in TABLES.values()):
                cible = RAW / nom
                if not cible.exists():
                    print("  ↓", nom)
                    cible.write_bytes(requests.get(res["url"], timeout=120).content)


def lire_csv(chemin: Path) -> pd.DataFrame:
    for enc in ("utf-8", "latin-1"):
        try:
            return pd.read_csv(chemin, sep=";", dtype=str, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(chemin)


# ---------- 2. Chargement ----------
def charger(dossier: Path, annees: list[int]) -> sqlite3.Connection:
    DB.parent.mkdir(exist_ok=True)
    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    for table, motif in TABLES.items():
        frames = []
        for f in sorted(dossier.glob("*.csv")):
            if re.search(motif, f.name.lower()) and any(str(a) in f.name for a in annees):
                df = lire_csv(f)
                df.columns = [c.strip().strip('"').lower() for c in df.columns]
                df = df.rename(columns={"accident_id": "num_acc"})
                frames.append(df)
        if not frames:
            raise SystemExit(f"Aucun fichier '{table}' pour {annees} dans {dossier}")
        df = pd.concat(frames, ignore_index=True)
        df.to_sql(table, con, index=False)
        print(f"{table:10s} {len(df):>8,} lignes")
    con.execute("CREATE INDEX i_acc ON accidents(num_acc)")
    for t in ("lieux", "vehicules", "usagers"):
        con.execute(f"CREATE INDEX i_{t} ON {t}(num_acc)")
    return con


# ---------- 3. Qualité ----------
def rapport_qualite(con: sqlite3.Connection) -> str:
    lignes = ["# Rapport de qualité des données", ""]
    for table in TABLES:
        df = pd.read_sql(f"SELECT * FROM {table}", con)
        manquants = (df.isna() | df.isin(["", " ", "-1", " -1"])).mean().sort_values(ascending=False)
        lignes += [f"## {table} ({len(df):,} lignes)", "",
                   f"- Doublons exacts : {df.duplicated().sum():,}",
                   "- Colonnes les moins renseignées (valeur vide ou code -1) :", ""]
        lignes += [f"  - `{c}` : {p:.1%}" for c, p in manquants.head(5).items() if p > 0] or ["  - aucune"]
        lignes.append("")
    orphelins = {t: con.execute(f"SELECT COUNT(*) FROM {t} WHERE num_acc NOT IN (SELECT num_acc FROM accidents)").fetchone()[0]
                 for t in ("lieux", "vehicules", "usagers")}
    lignes += ["## Intégrité référentielle", ""] + [f"- {t} sans accident correspondant : {n:,}" for t, n in orphelins.items()]
    acc = pd.read_sql("SELECT lat, long FROM accidents", con)
    lat = pd.to_numeric(acc["lat"].str.replace(",", "."), errors="coerce")
    lon = pd.to_numeric(acc["long"].str.replace(",", "."), errors="coerce")
    hors = ~(lat.between(41, 51.5) & lon.between(-5.5, 10)) & ~(lat.isna())
    lignes += ["", "## Géolocalisation", "",
               f"- Coordonnées manquantes : {lat.isna().mean():.1%}",
               f"- Coordonnées hors métropole (outre-mer ou erreurs) : {hors.mean():.1%}"]
    return "\n".join(lignes) + "\n"


# ---------- 4. Analyses SQL ----------
def analyses_sql(con: sqlite3.Connection) -> None:
    for f in sorted(SQL.glob("*.sql")):
        res = pd.read_sql(f.read_text(), con)
        res.to_csv(OUT / f"{f.stem}.csv", index=False)
        print(f"SQL {f.stem}: {len(res)} lignes")


# ---------- 5. Machine learning ----------
DEUX_ROUES = {"1", "2", "30", "31", "32", "33", "34", "41", "42", "43", "50", "60", "80"}
POIDS_LOURDS = {"13", "14", "15", "16", "17", "20", "21", "37", "38", "39", "40"}


def table_modele(con: sqlite3.Connection) -> pd.DataFrame:
    acc = pd.read_sql("SELECT num_acc, mois, jour, an, hrmn, lum, agg, int, atm, col, dep FROM accidents", con)
    lieux = pd.read_sql("SELECT num_acc, catr, vma, surf, infra, situ, circ, nbv, prof, plan FROM lieux", con).drop_duplicates("num_acc")
    veh = pd.read_sql("SELECT num_acc, catv FROM vehicules", con)
    usa = pd.read_sql("SELECT num_acc, catu, grav FROM usagers", con)

    v = veh.assign(deux_roues=veh["catv"].str.strip().isin(DEUX_ROUES), poids_lourd=veh["catv"].str.strip().isin(POIDS_LOURDS))
    v = v.groupby("num_acc").agg(nb_vehicules=("catv", "size"), deux_roues=("deux_roues", "max"), poids_lourd=("poids_lourd", "max"))
    u = usa.assign(pieton=usa["catu"].str.strip() == "3", grave=usa["grav"].str.strip().isin(["2", "3"]))
    u = u.groupby("num_acc").agg(nb_usagers=("grav", "size"), pieton=("pieton", "max"), grave=("grave", "max"))

    df = acc.merge(lieux, on="num_acc", how="left").merge(v, on="num_acc", how="left").merge(u, on="num_acc", how="inner")
    heure = df["hrmn"].str.extract(r"(\d{1,2})")[0].astype(float)
    date = pd.to_datetime(dict(year=df["an"].astype(int), month=df["mois"].astype(int), day=df["jour"].astype(int)), errors="coerce")
    df["heure"], df["jour_semaine"] = heure, date.dt.dayofweek
    df["vma"] = pd.to_numeric(df["vma"], errors="coerce").where(lambda s: s.between(10, 130))
    for c in ("nbv",):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


CAT = ["lum", "agg", "int", "atm", "col", "catr", "surf", "infra", "situ", "circ", "prof", "plan"]
NUM = ["heure", "jour_semaine", "mois", "vma", "nbv", "nb_vehicules", "nb_usagers", "deux_roues", "poids_lourd", "pieton"]


def modele(df: pd.DataFrame) -> dict:
    X = df[CAT + NUM].copy()
    for c in CAT:
        X[c] = X[c].str.strip().replace({"-1": np.nan, "": np.nan}).astype("category")
    for c in NUM:
        X[c] = pd.to_numeric(X[c], errors="coerce").astype(float)
    y = df["grave"].astype(int)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
    clf = HistGradientBoostingClassifier(categorical_features="from_dtype", class_weight="balanced",
                                         max_iter=400, learning_rate=0.05, random_state=42)
    clf.fit(X_tr, y_tr)
    proba = clf.predict_proba(X_te)[:, 1]
    res = {"accidents": int(len(df)), "part_graves": round(float(y.mean()), 3),
           "roc_auc": round(float(roc_auc_score(y_te, proba)), 3),
           "pr_auc": round(float(average_precision_score(y_te, proba)), 3),
           "pr_auc_hasard": round(float(y_te.mean()), 3),
           "rapport": classification_report(y_te, (proba >= 0.5).astype(int), output_dict=True, zero_division=0)}
    imp = permutation_importance(clf, X_te, y_te, scoring="roc_auc", n_repeats=5, random_state=42)
    imp = pd.Series(imp.importances_mean, index=X_te.columns).sort_values()
    res["importances"] = imp.sort_values(ascending=False).round(4).to_dict()

    fig, ax = plt.subplots(1, 2, figsize=(13, 5))
    RocCurveDisplay.from_predictions(y_te, proba, ax=ax[0], name="Gradient Boosting")
    ax[0].plot([0, 1], [0, 1], "k--", lw=0.8)
    ax[0].set(title="Courbe ROC — accident grave", xlabel="Taux de faux positifs", ylabel="Taux de vrais positifs")
    libelles = {"vma": "Vitesse max autorisée", "deux_roues": "Deux-roues impliqué", "col": "Type de collision",
                "circ": "Régime de circulation", "catr": "Catégorie de route", "agg": "En / hors agglomération",
                "pieton": "Piéton impliqué", "situ": "Situation (chaussée, accotement…)", "nbv": "Nombre de voies",
                "poids_lourd": "Poids lourd impliqué", "atm": "Météo", "nb_usagers": "Nombre d'usagers",
                "lum": "Luminosité", "heure": "Heure", "int": "Type d'intersection", "surf": "État de la surface",
                "nb_vehicules": "Nombre de véhicules", "infra": "Infrastructure", "prof": "Profil de la route",
                "plan": "Tracé en plan", "jour_semaine": "Jour de la semaine", "mois": "Mois"}
    imp.tail(12).rename(index=libelles).plot.barh(ax=ax[1], color="#243B6B")
    ax[1].set(title="Facteurs les plus prédictifs (permutation)", xlabel="Baisse de l'AUC")
    fig.tight_layout(); fig.savefig(OUT / "modele_gravite.png", dpi=150)
    return res


def graphique_heures(con: sqlite3.Connection) -> None:
    df = pd.read_csv(OUT / "01_accidents_par_heure.csv") if (OUT / "01_accidents_par_heure.csv").exists() else None
    if df is None or df.empty:
        return
    fig, ax1 = plt.subplots(figsize=(10, 4.5))
    ax1.bar(df["heure"], df["accidents"], color="#9CA3AF", label="Accidents")
    ax2 = ax1.twinx()
    ax2.plot(df["heure"], df["part_graves"] * 100, color="#B91C1C", marker="o", label="% graves")
    ax1.set(xlabel="Heure", ylabel="Accidents", title="Accidents et gravité selon l'heure"); ax2.set_ylabel("% d'accidents graves")
    fig.tight_layout(); fig.savefig(OUT / "accidents_par_heure.png", dpi=150)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--annees", nargs="+", type=int, default=[2024])
    p.add_argument("--dossier", type=Path, help="dossier contenant des fichiers BAAC déjà téléchargés")
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.dossier is None:
        telecharger(args.annees)
    con = charger(args.dossier or RAW, args.annees)
    (OUT / "rapport_qualite.md").write_text(rapport_qualite(con))
    analyses_sql(con)
    graphique_heures(con)
    res = modele(table_modele(con))
    (OUT / "resultats_modele.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    print({k: res[k] for k in ("accidents", "part_graves", "roc_auc", "pr_auc", "pr_auc_hasard")})


if __name__ == "__main__":
    main()
