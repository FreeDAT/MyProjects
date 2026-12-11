"""Le DPE fait-il le prix ? Mesure de la « valeur verte » des logements dans les Bouches-du-Rhône.

1. Données : ventes DVF 2022-2025 du département et diagnostics de performance énergétique (DPE) de l'ADEME
2. Appariement : chaque vente d'un logement est reliée au DPE du même logement
   (moins de 30 m, surface à ±3 %, DPE établi dans les 24 mois avant la vente, un seul candidat)
3. Modèle hédonique : log(prix au m²) expliqué par l'étiquette DPE, à commune, type de bien, surface,
   époque de construction et trimestre de vente identiques (moindres carrés, erreurs robustes)
4. Indicateurs business : décote par étiquette en %, en euros, et valeur à risque des passoires thermiques

Usage : python src/valeur_verte.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "outputs"
DEP = "13"
ANNEES = [2022, 2023, 2024, 2025]
DVF_URL = "https://files.data.gouv.fr/geo-dvf/latest/csv/{annee}/departements/{dep}.csv.gz"
DPE_API = "https://data.ademe.fr/data-fair/api/v1/datasets/dpe03existant/lines"
DPE_COLS = ["numero_dpe", "date_etablissement_dpe", "etiquette_dpe", "etiquette_ges", "type_batiment", "periode_construction",
            "surface_habitable_logement", "code_insee_ban", "nom_commune_ban", "coordonnee_cartographique_x_ban",
            "coordonnee_cartographique_y_ban", "conso_5_usages_par_m2_ep", "type_energie_principale_chauffage"]
ETIQUETTES = list("ABCDEFG")
REFERENCE = "D"
COULEURS = {"A": "#009C6D", "B": "#52B153", "C": "#78BD76", "D": "#F4E70F", "E": "#F0B50F", "F": "#EB8235", "G": "#D7221F"}
DISTANCE_MAX, ECART_SURFACE, MOIS_AVANT = 30.0, 0.03, 24
# Variantes d'appariement testées pour vérifier que les conclusions ne dépendent pas des réglages
VARIANTES = [(30, 0.10, False), (30, 0.03, False), (30, 0.03, True), (60, 0.02, True), (100, 0.02, True)]
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False})


# ---------- Données ----------
def telecharger() -> None:
    DATA.mkdir(exist_ok=True)
    dvf = DATA / f"dvf-{DEP}-{ANNEES[0]}-{ANNEES[-1]}.csv.gz"
    if not dvf.exists():
        pd.concat(pd.read_csv(DVF_URL.format(annee=a, dep=DEP), low_memory=False) for a in ANNEES).to_csv(dvf, index=False)
    dpe = DATA / f"dpe-{DEP}.csv"
    if not dpe.exists():  # pagination de l'API data-fair de l'ADEME, 10 000 lignes par page
        url, params, morceaux = DPE_API, {"size": 10000, "qs": f"code_departement_ban:{DEP}", "select": ",".join(DPE_COLS)}, []
        while url:
            r = requests.get(url, params=params, timeout=120).json()
            morceaux.append(pd.DataFrame(r["results"]))
            url, params = (r.get("next"), None) if r["results"] else (None, None)
        pd.concat(morceaux).to_csv(dpe, index=False)


def lambert93_vers_wgs84(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Projection inverse Lambert-93 (IGN), RGF93 assimilé à WGS84 (écart inférieur au mètre)."""
    n, c, xs, ys, e, l0 = 0.7256077650532670, 11754255.4261, 700000.0, 12655612.0499, 0.0818191910428158, math.radians(3)
    r = np.hypot(x - xs, y - ys)
    lon = l0 + np.arctan((x - xs) / (ys - y)) / n
    lat_iso = -np.log(np.abs(r / c)) / n
    phi = 2 * np.arctan(np.exp(lat_iso)) - np.pi / 2
    for _ in range(8):
        phi = 2 * np.arctan(((1 + e * np.sin(phi)) / (1 - e * np.sin(phi))) ** (e / 2) * np.exp(lat_iso)) - np.pi / 2
    return np.degrees(lon), np.degrees(phi)


def projeter(lon, lat, lat0=43.4):
    return np.c_[np.radians(lon) * 6371000 * np.cos(np.radians(lat0)), np.radians(lat) * 6371000]


def charger_ventes() -> pd.DataFrame:
    d = pd.read_csv(DATA / f"dvf-{DEP}-{ANNEES[0]}-{ANNEES[-1]}.csv.gz", dtype={"code_commune": str, "id_mutation": str}, low_memory=False)
    d = d[d["nature_mutation"] == "Vente"]
    logements = d["type_local"].isin(["Appartement", "Maison"])
    n_log = logements.groupby(d["id_mutation"]).transform("sum")
    n_local = (d["type_local"] == "Local industriel. commercial ou assimilé").groupby(d["id_mutation"]).transform("sum")
    v = d[logements & (n_log == 1) & (n_local == 0)].drop_duplicates("id_mutation").copy()
    v = v.dropna(subset=["valeur_fonciere", "surface_reelle_bati", "longitude", "latitude"])
    v = v[v["surface_reelle_bati"].between(9, 300)]
    v["prix_m2"] = v["valeur_fonciere"] / v["surface_reelle_bati"]
    v = v[v["prix_m2"].between(500, 15000)]
    v["date"] = pd.to_datetime(v["date_mutation"])
    return v.reset_index(drop=True)


def charger_dpe() -> pd.DataFrame:
    p = pd.read_csv(DATA / f"dpe-{DEP}.csv", dtype={"code_insee_ban": str}, low_memory=False)
    p = p.dropna(subset=["etiquette_dpe", "surface_habitable_logement", "coordonnee_cartographique_x_ban", "coordonnee_cartographique_y_ban"])
    p = p[p["etiquette_dpe"].isin(ETIQUETTES)]
    p["lon"], p["lat"] = lambert93_vers_wgs84(p["coordonnee_cartographique_x_ban"].to_numpy(float), p["coordonnee_cartographique_y_ban"].to_numpy(float))
    p["date_dpe"] = pd.to_datetime(p["date_etablissement_dpe"], errors="coerce")
    return p.dropna(subset=["date_dpe"]).reset_index(drop=True)


# ---------- Appariement ----------
def apparier(ventes: pd.DataFrame, dpe: pd.DataFrame, distance: float = DISTANCE_MAX, ecart: float = ECART_SURFACE,
             unique: bool = True) -> pd.DataFrame:
    """Relie chaque vente au DPE du même logement. Avec unique=True, une vente n'est gardée que si un seul
    DPE correspond, pour éviter de confondre deux appartements de surface proche dans un même immeuble."""
    arbre = cKDTree(projeter(dpe["lon"].to_numpy(), dpe["lat"].to_numpy()))
    xy = projeter(ventes["longitude"].to_numpy(), ventes["latitude"].to_numpy())
    candidats = arbre.query_ball_point(xy, distance)
    surf_dpe, date_dpe = dpe["surface_habitable_logement"].to_numpy(), dpe["date_dpe"].to_numpy()
    xy_dpe = arbre.data
    choix = np.full(len(ventes), -1)
    for i, cand in enumerate(candidats):
        if not cand:
            continue
        cand = np.asarray(cand)
        s, d = ventes.at[i, "surface_reelle_bati"], ventes.at[i, "date"].to_datetime64()
        ok = (np.abs(surf_dpe[cand] / s - 1) <= ecart) & (date_dpe[cand] <= d + np.timedelta64(31, "D")) \
             & (date_dpe[cand] >= d - np.timedelta64(MOIS_AVANT * 30, "D"))
        cand = cand[ok]
        if unique and len(cand) != 1:
            continue
        if len(cand):
            # le plus proche en surface, puis en distance
            score = np.abs(surf_dpe[cand] / s - 1) + np.linalg.norm(xy_dpe[cand] - xy[i], axis=1) / 1000
            choix[i] = cand[np.argmin(score)]
    m = ventes[choix >= 0].copy()
    sel = dpe.iloc[choix[choix >= 0]].reset_index(drop=True)
    for col in ["numero_dpe", "etiquette_dpe", "etiquette_ges", "periode_construction", "conso_5_usages_par_m2_ep",
                "type_energie_principale_chauffage", "surface_habitable_logement", "date_dpe"]:
        m[col] = sel[col].to_numpy()
    return m.reset_index(drop=True)


# ---------- Modèle hédonique ----------
def matrice(m: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    cols = {"const": np.ones(len(m))}
    for e in ETIQUETTES:
        if e != REFERENCE:
            cols[f"DPE {e}"] = (m["etiquette_dpe"] == e).astype(float).to_numpy()
    cols["log surface"] = np.log(m["surface_reelle_bati"]).to_numpy()
    cols["maison"] = (m["type_local"] == "Maison").astype(float).to_numpy()
    for var, prefixe in (("code_commune", "commune"), ("periode_construction", "époque"), ("trimestre", "trimestre")):
        dummies = pd.get_dummies(m[var].astype(str), prefix=prefixe, drop_first=True, dtype=float)
        for c in dummies.columns:
            cols[c] = dummies[c].to_numpy()
    return np.column_stack(list(cols.values())), list(cols)


def ols_robuste(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Moindres carrés avec erreurs-types robustes à l'hétéroscédasticité (HC1)."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    n, k = X.shape
    xtx_inv = np.linalg.pinv(X.T @ X)
    meat = (X * resid[:, None] ** 2).T @ X
    cov = xtx_inv @ meat @ xtx_inv * n / (n - k)
    r2 = 1 - resid.var() / y.var()
    return beta, np.sqrt(np.diag(cov)), r2


def modele_hedonique(m: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    m = m.copy()
    m["trimestre"] = m["date"].dt.to_period("Q").astype(str)
    m["periode_construction"] = m["periode_construction"].fillna("inconnue")
    X, noms = matrice(m)
    beta, se, r2 = ols_robuste(X, np.log(m["prix_m2"].to_numpy()))
    res = pd.DataFrame({"coef": beta, "se": se}, index=noms)
    eti = res.loc[[f"DPE {e}" for e in ETIQUETTES if e != REFERENCE]].copy()
    eti["effet_prix"] = np.exp(eti["coef"]) - 1
    eti["ic_bas"], eti["ic_haut"] = np.exp(eti["coef"] - 1.96 * eti["se"]) - 1, np.exp(eti["coef"] + 1.96 * eti["se"]) - 1
    eti.index = [i.replace("DPE ", "") for i in eti.index]
    return eti, r2


# ---------- Indicateurs business ----------
def indicateurs(m: pd.DataFrame, eti: pd.DataFrame, dpe: pd.DataFrame) -> dict:
    prix_median = float(m["valeur_fonciere"].median())
    effets = eti["effet_prix"].to_dict()
    # Parc diagnostiqué : un DPE par logement (le plus récent)
    parc = dpe.sort_values("date_dpe").drop_duplicates(["coordonnee_cartographique_x_ban", "coordonnee_cartographique_y_ban", "surface_habitable_logement"], keep="last")
    repartition = parc["etiquette_dpe"].value_counts(normalize=True).reindex(ETIQUETTES).round(3)
    return {
        "ventes_appariees": int(len(m)),
        "logements_diagnostiques": int(len(parc)),
        "repartition_parc": repartition.to_dict(),
        "part_passoires_FG": round(float(repartition[["F", "G"]].sum()), 3),
        "effet_prix_par_etiquette_vs_D": {k: round(float(v), 4) for k, v in effets.items()},
        "valeur_bien_median": round(prix_median, -2),
        "prime_B_vs_D_euros_bien_median": round(effets["B"] * prix_median, -2),
        "prime_C_vs_D_euros_bien_median": round(effets["C"] * prix_median, -2),
        "gain_E_vers_C_euros_bien_median": round((effets["C"] - effets["E"]) * prix_median, -2),
        "valeur_mediane_par_type": m.groupby("type_local")["valeur_fonciere"].median().round(-2).to_dict(),
    }


def robustesse(ventes: pd.DataFrame, dpe: pd.DataFrame) -> pd.DataFrame:
    lignes = []
    for distance, ecart, unique in VARIANTES:
        m = apparier(ventes, dpe, distance, ecart, unique)
        eti, r2 = modele_hedonique(m)
        lignes.append({"distance_m": distance, "ecart_surface": ecart, "candidat_unique": unique, "ventes": len(m),
                       **{f"effet_{e}": round(float(eti.loc[e, "effet_prix"]), 4) for e in eti.index}, "r2": round(r2, 3)})
    return pd.DataFrame(lignes)


def graphiques(m: pd.DataFrame, eti: pd.DataFrame, dpe: pd.DataFrame) -> None:
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.6))
    brut = m.groupby("etiquette_dpe")["prix_m2"].median().reindex(ETIQUETTES)
    ax[0].bar(ETIQUETTES, brut, color=[COULEURS[e] for e in ETIQUETTES])
    ax[0].set(title="Prix médian au m² brut selon l'étiquette DPE", ylabel="€/m²")
    eff = pd.concat([eti["effet_prix"], pd.Series({REFERENCE: 0.0})]).reindex(ETIQUETTES) * 100
    bas = pd.concat([eti["ic_bas"], pd.Series({REFERENCE: 0.0})]).reindex(ETIQUETTES) * 100
    haut = pd.concat([eti["ic_haut"], pd.Series({REFERENCE: 0.0})]).reindex(ETIQUETTES) * 100
    ax[1].bar(ETIQUETTES, eff, color=[COULEURS[e] for e in ETIQUETTES], yerr=[eff - bas, haut - eff], capsize=4)
    ax[1].axhline(0, color="#1B1F24", lw=0.8)
    ax[1].set(title=f"Effet sur le prix à caractéristiques égales (référence {REFERENCE})", ylabel="%")
    fig.tight_layout(); fig.savefig(OUT / "valeur_verte.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4))
    part = dpe["etiquette_dpe"].value_counts(normalize=True).reindex(ETIQUETTES) * 100
    ax.bar(ETIQUETTES, part, color=[COULEURS[e] for e in ETIQUETTES])
    ax.set(title="Répartition des DPE établis depuis juillet 2021", ylabel="% des diagnostics")
    fig.tight_layout(); fig.savefig(OUT / "repartition_dpe.png", dpi=150); plt.close(fig)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    telecharger()
    ventes, dpe = charger_ventes(), charger_dpe()
    m = apparier(ventes, dpe)
    print(f"{len(ventes):,} ventes, {len(dpe):,} DPE, {len(m):,} ventes appariées ({len(m) / len(ventes):.0%})")
    eti, r2 = modele_hedonique(m)
    cles = indicateurs(m, eti, dpe)
    cles["r2_modele"] = round(float(r2), 3)
    cles["ventes_totales"] = int(len(ventes)); cles["dpe_total"] = int(len(dpe))
    graphiques(m, eti, dpe)
    rob = robustesse(ventes, dpe)
    rob.to_csv(OUT / "robustesse.csv", index=False)
    print(rob)
    eti.round(4).to_csv(OUT / "effet_etiquettes.csv")
    m[["id_mutation", "date_mutation", "nom_commune", "type_local", "valeur_fonciere", "surface_reelle_bati", "prix_m2",
       "etiquette_dpe", "periode_construction", "conso_5_usages_par_m2_ep"]].to_csv(OUT / "ventes_appariees.csv.gz", index=False)
    (OUT / "indicateurs.json").write_text(json.dumps(cles, ensure_ascii=False, indent=2, default=str))
    print(eti.round(4)); print(json.dumps(cles, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
