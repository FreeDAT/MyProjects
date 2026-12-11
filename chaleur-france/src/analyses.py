"""Chaleur en France : ce que disent des centaines de millions de mesures horaires.

1. Panel de stations stable : métropole, stations dont l'été (juin à septembre) est mesuré à au moins 80 % des
   heures pendant au moins 31 des 35 années 1991-2025. Les moyennes nationales portent sur ces stations, pour ne pas
   confondre réchauffement et ouverture de nouvelles stations.
2. Indicateurs par station et par année : heures à 30 °C et plus, à 35 °C et plus, jours à 30 °C et plus (TX),
   nuits tropicales (TN ≥ 20 °C), heures de chaleur humide (température humide ≥ 24 °C).
3. Tendances : pente de Theil-Sen (robuste aux années extrêmes) par décennie, test de Mann-Kendall, comparaison
   1991-2000 / 2016-2025 ; pente par station pour la carte.
4. Jours les plus chauds : moyenne nationale des TX du panel, jour par jour.
5. Contrôle : anomalie de température annuelle du panel, à comparer au classement des années de Météo-France.

Usage : python src/analyses.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
RES = DATA / "resumes"
HEURES_ETE = 122 * 24                     # juin à septembre
DEBUT, FIN = 1991, 2025                   # années complètes de la fenêtre de tendance
INDICATEURS = {"h30": "Heures à 30 °C et plus", "h35": "Heures à 35 °C et plus", "jours30": "Jours à 30 °C et plus",
               "nuits20": "Nuits tropicales (TN ≥ 20 °C)", "h_tw24": "Heures de chaleur humide (température humide ≥ 24 °C)"}


def metropole(dep: pd.Series) -> pd.Series:
    d = dep.astype(str)
    return d.isin(["2A", "2B"]) | (d.str.fullmatch(r"\d{1,2}") & (pd.to_numeric(d, errors="coerce") <= 95))


def charger(con: duckdb.DuckDBPyConnection) -> tuple[pd.DataFrame, pd.DataFrame]:
    postes = con.execute(f"""
        SELECT poste, any_value(nom) AS nom, avg(lat) AS lat, avg(lon) AS lon, avg(alti) AS alti, any_value(departement) AS departement
        FROM read_parquet('{RES}/postes_*.parquet', union_by_name = true) GROUP BY 1
    """).fetchdf()
    annees = con.execute(f"""
        WITH a AS (SELECT * FROM read_parquet('{RES}/annees_*.parquet', union_by_name = true)),
             j AS (SELECT poste, year(jour) AS annee,
                          count_if(tx >= 30 AND n_tx >= 18) AS jours30, count_if(n_tx >= 18) AS jours_tx,
                          count_if(tn >= 20 AND n_tn >= 18) AS nuits20, count_if(n_tn >= 18) AS jours_tn
                   FROM read_parquet('{RES}/jours_*.parquet', union_by_name = true) GROUP BY ALL)
        SELECT a.*, j.jours30, j.jours_tx, j.nuits20, j.jours_tn FROM a LEFT JOIN j USING (poste, annee)
    """).fetchdf()
    return postes, annees


def panel(annees: pd.DataFrame, postes: pd.DataFrame, debut: int = DEBUT, fin: int = FIN, part: float = 0.8,
          annees_min: int | None = None) -> pd.Index:
    """Stations de métropole dont l'été est bien mesuré presque chaque année de la fenêtre."""
    met = set(postes.loc[metropole(postes["departement"]), "poste"])
    a = annees[(annees["annee"].between(debut, fin)) & annees["poste"].isin(met)]
    valides = a[a["n_t_ete"] >= part * HEURES_ETE].groupby("poste")["annee"].nunique()
    seuil = annees_min if annees_min is not None else int(np.ceil(0.9 * (fin - debut + 1)))
    return valides.index[valides >= seuil]


def series_nationales(annees: pd.DataFrame, stations: pd.Index) -> pd.DataFrame:
    a = annees[annees["poste"].isin(stations) & (annees["n_t_ete"] >= 0.8 * HEURES_ETE)].copy()
    a.loc[a["n_tu_ete"] < 0.8 * HEURES_ETE, "h_tw24"] = np.nan          # humidité mal mesurée cette année-là
    a.loc[a["jours_tx"].fillna(0) < 110, "jours30"] = np.nan            # mai à septembre : 153 jours
    a.loc[a["jours_tn"].fillna(0) < 110, "nuits20"] = np.nan
    g = a.groupby("annee")
    s = g[list(INDICATEURS)].mean()
    s["stations"] = g["poste"].nunique()
    return s.reset_index()


def tendance(annees: np.ndarray, valeurs: np.ndarray) -> dict:
    ok = ~np.isnan(valeurs)
    x, y = annees[ok], valeurs[ok]
    if len(x) < 10:
        return {}
    pente, ordonnee, bas, haut = stats.theilslopes(y, x)
    tau, p = stats.kendalltau(x, y)
    return {"pente_par_decennie": 10 * pente, "ic_bas": 10 * bas, "ic_haut": 10 * haut, "tau": tau, "p_mann_kendall": p,
            "valeur_debut": ordonnee + pente * x.min(), "valeur_fin": ordonnee + pente * x.max()}


def comparaison_decennies(s: pd.DataFrame) -> dict:
    a = s[s["annee"].between(1991, 2000)][list(INDICATEURS)].mean()
    b = s[s["annee"].between(2016, 2025)][list(INDICATEURS)].mean()
    return {k: {"1991-2000": float(a[k]), "2016-2025": float(b[k]), "rapport": float(b[k] / a[k]) if a[k] else None} for k in INDICATEURS}


def tendances_stations(annees: pd.DataFrame, postes: pd.DataFrame, stations: pd.Index) -> pd.DataFrame:
    a = annees[annees["poste"].isin(stations) & annees["annee"].between(DEBUT, FIN) & (annees["n_t_ete"] >= 0.8 * HEURES_ETE)]
    lignes = []
    for poste, g in a.groupby("poste"):
        ligne = {"poste": poste}
        for k in ("h30", "nuits20"):
            t = tendance(g["annee"].to_numpy(float), g[k].to_numpy(float))
            ligne[f"{k}_pente"], ligne[f"{k}_p"] = t.get("pente_par_decennie"), t.get("p_mann_kendall")
        ligne["h30_moyenne_2016_2025"] = g.loc[g["annee"] >= 2016, "h30"].mean()
        ligne["nuits20_moyenne_2016_2025"] = g.loc[g["annee"] >= 2016, "nuits20"].mean()
        lignes.append(ligne)
    return pd.DataFrame(lignes).merge(postes, on="poste", how="left")


def jours_les_plus_chauds(con: duckdb.DuckDBPyConnection, stations: pd.Index, n: int = 20) -> pd.DataFrame:
    con.register("panel_postes", pd.DataFrame({"poste": list(stations)}))
    j = con.execute(f"""
        SELECT jour, avg(tx) AS tx_moyen, count(*) AS stations
        FROM read_parquet('{RES}/jours_*.parquet', union_by_name = true)
        WHERE poste IN (SELECT poste FROM panel_postes) AND n_tx >= 18 AND year(jour) >= {DEBUT}
        GROUP BY 1
    """).fetchdf()
    j = j[j["stations"] >= 0.8 * len(stations)]
    return j.sort_values("tx_moyen", ascending=False).head(n).assign(jour=lambda x: x["jour"].astype(str))


def anomalies_annuelles(annees: pd.DataFrame, stations: pd.Index) -> pd.DataFrame:
    """Température moyenne annuelle (moyenne des heures), en écart à la normale 1991-2020 de chaque station."""
    a = annees[annees["poste"].isin(stations) & (annees["n_t"] >= 0.9 * 8760) & (annees["annee"] <= FIN)].copy()
    normale = a[a["annee"].between(1991, 2020)].groupby("poste")["t_moy"].mean()
    a["anomalie"] = a["t_moy"] - a["poste"].map(normale)
    g = a.groupby("annee").agg(anomalie=("anomalie", "mean"), stations=("poste", "nunique")).reset_index()
    # Classement seulement sur les années où au moins la moitié du panel a une année complète
    g = g[g["stations"] >= 0.5 * len(stations)].copy()
    g["rang"] = g["anomalie"].rank(ascending=False).astype(int)
    return g


def records(annees: pd.DataFrame, postes: pd.DataFrame) -> pd.DataFrame:
    """Nombre d'heures à 35 °C et plus par année, toutes stations de métropole confondues (pas seulement le panel)."""
    met = set(postes.loc[metropole(postes["departement"]), "poste"])
    a = annees[annees["poste"].isin(met)]
    return a.groupby("annee").agg(stations=("poste", "nunique"), heures35=("h35", "sum"),
                                  stations_35=("h35", lambda x: int((x > 0).sum()))).reset_index()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    con = duckdb.connect()
    metas = [json.loads(p.read_text()) for p in RES.glob("meta_*.json")]
    postes, annees = charger(con)
    stations = panel(annees, postes)
    s = series_nationales(annees, stations)
    tend = {k: tendance(s.loc[s["annee"].between(DEBUT, FIN), "annee"].to_numpy(float),
                        s.loc[s["annee"].between(DEBUT, FIN), k].to_numpy(float)) for k in INDICATEURS}
    st = tendances_stations(annees, postes, stations)
    long_panel = panel(annees, postes, 1961, FIN, annees_min=55)
    s_long = series_nationales(annees, long_panel) if len(long_panel) >= 10 else pd.DataFrame()
    res = {
        "volumes": {"fichiers": len(metas), "lignes": int(sum(m["lignes"] for m in metas)), "octets": int(sum(m["octets"] for m in metas)),
                    "stations": int(postes["poste"].nunique()), "stations_metropole": int(metropole(postes["departement"]).sum()),
                    "premiere_annee": int(annees["annee"].min()), "derniere_mesure": str(annees["derniere"].max())},
        "panel": {"stations": int(len(stations)), "fenetre": [DEBUT, FIN], "stations_1961": int(len(long_panel))},
        "indicateurs": INDICATEURS,
        "tendances": tend,
        "decennies": comparaison_decennies(s),
        "stations_hausse_significative_h30": int(((st["h30_pente"] > 0) & (st["h30_p"] < 0.05)).sum()),
        "stations_hausse_significative_nuits20": int(((st["nuits20_pente"] > 0) & (st["nuits20_p"] < 0.05)).sum()),
        "jours_les_plus_chauds": jours_les_plus_chauds(con, stations).round(2).to_dict("records"),
        "anomalies": anomalies_annuelles(annees, stations).round(3).to_dict("records"),
    }
    page = res | {"series": s.round(3).to_dict("records"), "series_1961": s_long.round(3).to_dict("records") if len(s_long) else [],
                  "stations": st.round(3).to_dict("records"), "records": records(annees, postes).to_dict("records")}
    for nom, contenu, opts in (("outputs/resultats.json", res, {"indent": 1}), ("docs/donnees.json", page, {"separators": (",", ":")})):
        texte = json.dumps(contenu, ensure_ascii=False, default=float, **opts)
        (ROOT / nom).write_text(re.sub(r"\b(NaN|-?Infinity)\b", "null", texte))
    s.to_csv(OUT / "series_nationales.csv", index=False)
    print(json.dumps({k: res[k] for k in ("volumes", "panel", "decennies")}, ensure_ascii=False, indent=1, default=float))
    print(pd.DataFrame(tend).T.round(3).to_string())


if __name__ == "__main__":
    main()
