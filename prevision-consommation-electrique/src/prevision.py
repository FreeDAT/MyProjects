"""Prévision horaire de la consommation d'électricité en France, comparée à la prévision officielle de RTE.

Données :
- éCO2mix national (RTE, ODRÉ) : consommation réalisée et prévision RTE de la veille, au pas de 30 min
- Températures quotidiennes départementales (ODRÉ), agrégées en une température moyenne France

Méthode : modèle Gradient Boosting sur le calendrier, les jours fériés, la température et la consommation
passée disponible au moment de la prévision (48 h et 7 jours avant), évalué en **backtest** : on
réentraîne chaque année sur tout l'historique précédent et on prévoit l'année suivante.

Usage : python src/prevision.py   (les fichiers sont téléchargés s'ils sont absents de data/)
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "outputs"
ODRE = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/{}/exports/csv?delimiter=%3B"
FICHIERS = {"eco2mix-national-cons-def": "eco2mix-national-cons-def.csv",
            "temperature-quotidienne-departementale": "temperature-quotidienne-departementale.csv"}
PRIX_ECART_EUR_MWH = 100   # hypothèse de coût d'un MWh d'écart (ajustement de dernière minute), paramétrable
SEUIL_CHAUFFAGE = 15.0     # °C, seuil usuel des degrés-jours de chauffage
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False})


# ---------- Données ----------
def telecharger() -> None:
    DATA.mkdir(exist_ok=True)
    for jeu, nom in FICHIERS.items():
        if not (DATA / nom).exists():
            print("Téléchargement", jeu)
            (DATA / nom).write_bytes(requests.get(ODRE.format(jeu), timeout=600).content)


def paques(annee: int) -> date:
    """Date de Pâques (algorithme de Meeus/Jones/Butcher)."""
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois = (h + l - 7 * m + 114) // 31
    jour = (h + l - 7 * m + 114) % 31 + 1
    return date(annee, mois, jour)


def jours_feries(annees) -> set[date]:
    feries = set()
    for a in annees:
        p = paques(a)
        feries |= {date(a, 1, 1), date(a, 5, 1), date(a, 5, 8), date(a, 7, 14), date(a, 8, 15), date(a, 11, 1),
                   date(a, 11, 11), date(a, 12, 25), p + timedelta(days=1), p + timedelta(days=39), p + timedelta(days=50)}
    return feries


def charger() -> pd.DataFrame:
    e = pd.read_csv(DATA / FICHIERS["eco2mix-national-cons-def"], sep=";",
                    usecols=["date_heure", "consommation", "prevision_j1"])
    e = e.dropna(subset=["consommation"])
    e["t"] = pd.to_datetime(e["date_heure"], utc=True).dt.tz_convert("Europe/Paris")
    h = e.set_index("t").sort_index()[["consommation", "prevision_j1"]].resample("h").mean()

    t = pd.read_csv(DATA / FICHIERS["temperature-quotidienne-departementale"], sep=";")
    t["jour"] = pd.to_datetime(t["date_obs"]).dt.date
    temp = t.groupby("jour")["tmoy"].mean().rename("temperature")

    df = h.reset_index()
    df["jour"] = df["t"].dt.date
    df = df.merge(temp, left_on="jour", right_index=True, how="inner").dropna(subset=["consommation"])
    return df.set_index("t")


# ---------- Variables explicatives ----------
def variables(df: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame(index=df.index)
    X["heure"] = df.index.hour
    X["jour_semaine"] = df.index.dayofweek
    jdy = df.index.dayofyear
    X["saison_sin"], X["saison_cos"] = np.sin(2 * np.pi * jdy / 365.25), np.cos(2 * np.pi * jdy / 365.25)
    feries = jours_feries(range(df.index.year.min(), df.index.year.max() + 1))
    jour = pd.Series(df.index.date, index=df.index)
    X["ferie"] = jour.isin(feries).astype(int)
    X["pont"] = (jour.map(lambda d: (d + timedelta(days=1)) in feries or (d - timedelta(days=1)) in feries) & (X["jour_semaine"] < 5)).astype(int)
    X["aout"] = (df.index.month == 8).astype(int)
    X["noel"] = ((df.index.month == 12) & (df.index.day >= 24) | (df.index.month == 1) & (df.index.day <= 2)).astype(int)
    X["temperature"] = df["temperature"]
    X["degres_chauffage"] = (SEUIL_CHAUFFAGE - df["temperature"]).clip(lower=0)
    X["temperature_veille"] = df["temperature"].shift(24)
    # Consommation passée réellement connue au moment d'une prévision faite la veille
    X["conso_48h"] = df["consommation"].shift(48)
    X["conso_7j"] = df["consommation"].shift(168)
    return X


# ---------- Backtest ----------
def backtest(df: pd.DataFrame, annees_test: list[int]) -> pd.DataFrame:
    X, y = variables(df), df["consommation"]
    ok = X.notna().all(axis=1)
    resultats = []
    for annee in annees_test:
        train = ok & (df.index.year < annee)
        test = ok & (df.index.year == annee)
        if not test.any():
            continue
        modele = HistGradientBoostingRegressor(max_iter=600, learning_rate=0.05, max_leaf_nodes=63, random_state=42)
        modele.fit(X[train], y[train])
        r = df.loc[test, ["consommation", "prevision_j1"]].copy()
        r["prevision_modele"] = modele.predict(X[test])
        r["prevision_naive"] = X.loc[test, "conso_7j"]
        resultats.append(r)
        print(f"{annee} : entraînement sur {train.sum():,} heures, test sur {test.sum():,} heures")
    return pd.concat(resultats)


def metriques(r: pd.DataFrame) -> pd.DataFrame:
    lignes = {}
    for nom, col in (("Naïve (même heure, 7 jours avant)", "prevision_naive"), ("RTE (prévision de la veille)", "prevision_j1"),
                     ("Modèle Gradient Boosting", "prevision_modele")):
        d = r.dropna(subset=[col])
        err = d[col] - d["consommation"]
        lignes[nom] = {"MAPE": float((err.abs() / d["consommation"]).mean()), "MAE_MW": float(err.abs().mean()),
                       "ecart_annuel_TWh": float(err.abs().sum() / 1e6 / d.index.year.nunique()),
                       "cout_ecart_annuel_M€": float(err.abs().sum() * PRIX_ECART_EUR_MWH / 1e6 / d.index.year.nunique())}
    return pd.DataFrame(lignes).T


def thermosensibilite(df: pd.DataFrame) -> dict:
    """MW supplémentaires par degré de moins, sur les jours ouvrés d'hiver (régression linéaire)."""
    j = df.resample("D").agg({"consommation": "mean", "temperature": "mean"}).dropna()
    j = j[(j.index.dayofweek < 5) & (j["temperature"] < SEUIL_CHAUFFAGE)]
    reg = LinearRegression().fit(j[["temperature"]], j["consommation"])
    return {"MW_par_degre": round(float(-reg.coef_[0])), "jours": int(len(j)), "r2": round(float(reg.score(j[["temperature"]], j["consommation"])), 3)}


def graphiques(df: pd.DataFrame, r: pd.DataFrame, met: pd.DataFrame) -> None:
    derniere = r[r.index.year == r.index.year.max()]
    semaine = derniere.loc[derniere.index[derniere.index.month == 1][0]:].iloc[: 24 * 14]
    fig, ax = plt.subplots(figsize=(13, 4.2))
    ax.plot(semaine.index, semaine["consommation"] / 1000, color="#1B1F24", lw=2, label="consommation réelle")
    ax.plot(semaine.index, semaine["prevision_j1"] / 1000, color="#9CA3AF", lw=1.5, label="prévision RTE de la veille")
    ax.plot(semaine.index, semaine["prevision_modele"] / 1000, color="#B4533A", lw=1.5, ls="--", label="modèle")
    ax.set(title=f"Deux semaines de janvier {semaine.index[0].year} : réel et prévisions", ylabel="GW"); ax.legend(frameon=False)
    fig.tight_layout(); fig.savefig(OUT / "previsions_janvier.png", dpi=150); plt.close(fig)

    j = df.resample("D").agg({"consommation": "mean", "temperature": "mean"}).dropna()
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
    ouvres = j.index.dayofweek < 5
    ax[0].scatter(j.loc[ouvres, "temperature"], j.loc[ouvres, "consommation"] / 1000, s=4, alpha=0.4, color="#243B6B")
    ax[0].set(title="Consommation quotidienne et température (jours ouvrés)", xlabel="température moyenne France (°C)", ylabel="GW moyens")
    mape = r.assign(erreur=(r["prevision_modele"] - r["consommation"]).abs() / r["consommation"],
                    erreur_rte=(r["prevision_j1"] - r["consommation"]).abs() / r["consommation"]).groupby(r.index.hour)[["erreur", "erreur_rte"]].mean() * 100
    ax[1].plot(mape.index, mape["erreur_rte"], color="#9CA3AF", marker="o", label="RTE")
    ax[1].plot(mape.index, mape["erreur"], color="#B4533A", marker="o", label="modèle")
    ax[1].set(title="Erreur moyenne selon l'heure (MAPE, %)", xlabel="heure", ylabel="%"); ax[1].legend(frameon=False)
    fig.tight_layout(); fig.savefig(OUT / "temperature_erreurs.png", dpi=150); plt.close(fig)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    telecharger()
    df = charger()
    annees = sorted(df.index.year.unique())
    r = backtest(df, [a for a in annees if a >= 2021])
    met = metriques(r)
    par_an = r.groupby(r.index.year).apply(lambda d: metriques(d)["MAPE"]).round(4)
    thermo = thermosensibilite(df)
    pointes = df["consommation"].groupby(df.index.year).agg(["max", "mean"])
    pointes["facteur_charge"] = pointes["mean"] / pointes["max"]
    graphiques(df, r, met)

    r.round(0).to_csv(OUT / "previsions_backtest.csv.gz")
    met.round(4).to_csv(OUT / "metriques.csv"); par_an.to_csv(OUT / "mape_par_annee.csv")
    cles = {"periode": [str(df.index.min().date()), str(df.index.max().date())], "heures": int(len(df)),
            "metriques": met.round(4).to_dict("index"), "mape_par_annee": par_an.to_dict("index"),
            "thermosensibilite_hiver": thermo, "hypothese_prix_ecart_eur_mwh": PRIX_ECART_EUR_MWH,
            "pointe_annuelle_MW": pointes["max"].round(0).to_dict(), "facteur_charge": pointes["facteur_charge"].round(3).to_dict()}
    (OUT / "indicateurs.json").write_text(json.dumps(cles, ensure_ascii=False, indent=2, default=str))
    print(met.round(4)); print(thermo)


if __name__ == "__main__":
    main()
