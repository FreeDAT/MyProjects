"""Indicateurs business du marché immobilier français, calculés à partir de la base SQLite DVF.

Sorties (dossier outputs/) :
- marche_national.csv       ventes, montants échangés et prix médians par année et type de bien
- marche_trimestriel.csv    ventes et montants par trimestre
- departements.csv          indicateurs par département et évolutions 2022 → dernière année
- communes.csv              prix médian et évolution des communes d'au moins 30 ventes par an
- anomalies.csv             ventes au prix anormal détectées par Isolation Forest
- indicateurs.json          chiffres clés
- graphiques PNG

Usage : python src/indicateurs.py   (après src/ingestion.py)
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).resolve().parents[1]
DB, OUT = ROOT / "data" / "dvf.sqlite", ROOT / "outputs"
MIN_VENTES_COMMUNE = 30
BLEU, VERT, GRIS, ROUGE = "#243B6B", "#0F766E", "#9CA3AF", "#B91C1C"
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False})


def charger(con: sqlite3.Connection) -> pd.DataFrame:
    """Ventes d'un seul logement (appartement ou maison), sur lesquelles le prix au m² est interprétable."""
    df = pd.read_sql("""SELECT id_mutation, annee, trimestre, dep, code_commune, commune, type, valeur, surface, lon, lat, prix_m2
                        FROM ventes_logement WHERE n_logements = 1 AND type != 'Mixte'""", con)
    # Filtre des valeurs manifestement erronées avant tout calcul de médiane
    return df[df["surface"].between(9, 500) & df["prix_m2"].between(200, 30000)]


def evol(a, b):
    return (b / a - 1) if a else np.nan


def marche_national(df: pd.DataFrame) -> pd.DataFrame:
    m = df.groupby(["annee", "type"]).agg(ventes=("valeur", "size"), montant_mds=("valeur", "sum"),
                                          prix_m2_median=("prix_m2", "median"), surface_mediane=("surface", "median"))
    m["montant_mds"] /= 1e9
    return m.round(2)


def departements(df: pd.DataFrame, premiere: int, derniere: int) -> pd.DataFrame:
    g = df.groupby(["dep", "annee"]).agg(ventes=("valeur", "size"), montant=("valeur", "sum"),
                                         prix_m2=("prix_m2", "median")).unstack("annee")
    d = pd.DataFrame({
        f"ventes_{derniere}": g[("ventes", derniere)],
        f"montant_{derniere}_M€": g[("montant", derniere)] / 1e6,
        f"prix_m2_{derniere}": g[("prix_m2", derniere)],
        f"evol_ventes_{premiere}_{derniere}": g[("ventes", derniere)] / g[("ventes", premiere)] - 1,
        f"evol_ventes_{derniere - 1}_{derniere}": g[("ventes", derniere)] / g[("ventes", derniere - 1)] - 1,
        f"evol_prix_{premiere}_{derniere}": g[("prix_m2", derniere)] / g[("prix_m2", premiere)] - 1,
    })
    d[f"part_du_marche_{derniere}"] = d[f"montant_{derniere}_M€"] / d[f"montant_{derniere}_M€"].sum()
    return d.sort_values(f"montant_{derniere}_M€", ascending=False)


def communes(df: pd.DataFrame, premiere: int, derniere: int) -> pd.DataFrame:
    g = df[df["annee"].isin([premiere, derniere])].groupby(["code_commune", "annee"]).agg(
        commune=("commune", "first"), dep=("dep", "first"), ventes=("valeur", "size"),
        prix_m2=("prix_m2", "median"), lon=("lon", "median"), lat=("lat", "median")).unstack("annee")
    ok = (g[("ventes", premiere)] >= MIN_VENTES_COMMUNE) & (g[("ventes", derniere)] >= MIN_VENTES_COMMUNE)
    g = g[ok]
    c = pd.DataFrame({"commune": g[("commune", derniere)], "dep": g[("dep", derniere)],
                      f"ventes_{premiere}": g[("ventes", premiere)], f"ventes_{derniere}": g[("ventes", derniere)],
                      f"prix_m2_{premiere}": g[("prix_m2", premiere)], f"prix_m2_{derniere}": g[("prix_m2", derniere)],
                      "lon": g[("lon", derniere)], "lat": g[("lat", derniere)]})
    c["evol_prix"] = c[f"prix_m2_{derniere}"] / c[f"prix_m2_{premiere}"] - 1
    c["evol_ventes"] = c[f"ventes_{derniere}"] / c[f"ventes_{premiere}"] - 1
    return c.sort_values(f"ventes_{derniere}", ascending=False)


def anomalies(df: pd.DataFrame, annee: int, part: float = 0.01) -> tuple[pd.DataFrame, pd.Series]:
    """Isolation Forest sur le prix au m² rapporté à la médiane de la commune et du type de bien."""
    d = df[df["annee"] == annee].copy()
    med = d.groupby(["code_commune", "type"])["prix_m2"].transform("median")
    n = d.groupby(["code_commune", "type"])["prix_m2"].transform("size")
    d = d[n >= 10].copy()
    d["ecart_log"] = np.log(d["prix_m2"]) - np.log(med[n >= 10])
    X = np.c_[d["ecart_log"], np.log(d["surface"]), np.log(d["valeur"])]
    iso = IsolationForest(n_estimators=200, contamination=part, random_state=42, n_jobs=-1).fit(X)
    d["score"] = -iso.score_samples(X)
    d["anomalie"] = iso.predict(X) == -1
    d["sens"] = np.where(d["ecart_log"] > 0, "trop cher", "trop bon marché")
    resume = d[d["anomalie"]].groupby("sens").size()
    return d[d["anomalie"]].sort_values("score", ascending=False), resume


def graphiques(nat: pd.DataFrame, trim: pd.DataFrame, dep: pd.DataFrame, com: pd.DataFrame, premiere: int, derniere: int):
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
    v = nat["ventes"].unstack("type") / 1000
    v.plot.bar(ax=ax[0], color=[BLEU, VERT], rot=0)
    ax[0].set(title="Ventes de logements par an (milliers)", xlabel="", ylabel="milliers")
    p = nat["prix_m2_median"].unstack("type")
    p.plot(ax=ax[1], marker="o", color=[BLEU, VERT])
    ax[1].set(title="Prix médian au m²", xlabel="", ylabel="€/m²"); ax[1].set_xticks(p.index)
    fig.tight_layout(); fig.savefig(OUT / "marche_national.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(12, 4))
    etiquettes = [f"{a} T{t}" for a, t in trim.index]
    ax.bar(range(len(trim)), trim["ventes"] / 1000, color=BLEU)
    ax.set_xticks(range(len(trim)), etiquettes, rotation=45, ha="right")
    ax.set(title="Ventes de logements par trimestre (milliers)", ylabel="milliers")
    fig.tight_layout(); fig.savefig(OUT / "marche_trimestriel.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 8))
    lim = 0.25
    sc = ax.scatter(com["lon"], com["lat"], c=com["evol_prix"].clip(-lim, lim), cmap="RdBu_r", vmin=-lim, vmax=lim,
                    s=np.sqrt(com[f"ventes_{derniere}"]) * 1.2, alpha=0.8, linewidths=0)
    fig.colorbar(sc, shrink=0.7, label=f"Évolution du prix médian au m², {premiere} → {derniere}")
    ax.set_xlim(-5.2, 9.7); ax.set_ylim(41.3, 51.2); ax.set_aspect(1 / np.cos(np.radians(46.5)))
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_title(f"Communes d'au moins {MIN_VENTES_COMMUNE} ventes : évolution des prix {premiere} → {derniere}")
    fig.tight_layout(); fig.savefig(OUT / "carte_communes.png", dpi=150); plt.close(fig)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    df = charger(con)
    premiere, derniere = int(df["annee"].min()), int(df["annee"].max())

    nat = marche_national(df)
    trim = df.groupby(["annee", "trimestre"]).agg(ventes=("valeur", "size"), montant_mds=("valeur", "sum"))
    trim["montant_mds"] = (trim["montant_mds"] / 1e9).round(2)
    dep = departements(df, premiere, derniere)
    com = communes(df, premiere, derniere)
    anom, resume_anom = anomalies(df, derniere)

    nat.to_csv(OUT / "marche_national.csv"); trim.to_csv(OUT / "marche_trimestriel.csv")
    dep.round(4).to_csv(OUT / "departements.csv"); com.round(4).to_csv(OUT / "communes.csv")
    anom[["id_mutation", "commune", "type", "valeur", "surface", "prix_m2", "ecart_log", "sens", "score"]].head(500).round(3).to_csv(OUT / "anomalies.csv", index=False)
    graphiques(nat, trim, dep, com, premiere, derniere)

    an = df.groupby("annee").agg(ventes=("valeur", "size"), montant=("valeur", "sum"))
    cles = {
        "periode": [premiere, derniere],
        "ventes_par_an": an["ventes"].to_dict(),
        "montant_mds_par_an": (an["montant"] / 1e9).round(1).to_dict(),
        f"evol_ventes_{premiere}_{derniere}": round(evol(an.loc[premiere, "ventes"], an.loc[derniere, "ventes"]), 3),
        f"evol_ventes_{derniere - 1}_{derniere}": round(evol(an.loc[derniere - 1, "ventes"], an.loc[derniere, "ventes"]), 3),
        "prix_m2_median": nat["prix_m2_median"].unstack("type").round(0).to_dict(),
        "communes_suivies": int(len(com)),
        "communes_en_baisse_de_prix": round(float((com["evol_prix"] < 0).mean()), 3),
        "anomalies_detectees": int(resume_anom.sum()),
        "anomalies_par_sens": resume_anom.to_dict(),
        "departements_top5_montant": dep.head(5)[[f"montant_{derniere}_M€", f"part_du_marche_{derniere}"]].round(3).to_dict("index"),
    }
    (OUT / "indicateurs.json").write_text(json.dumps(cles, ensure_ascii=False, indent=2, default=lambda x: x.item() if hasattr(x, "item") else str(x)))
    print(json.dumps(cles, ensure_ascii=False, indent=2, default=lambda x: x.item() if hasattr(x, "item") else str(x)))


if __name__ == "__main__":
    main()
