"""Péage urbain de New York : effets sur les trajets en taxi et en VTC, et sur leur vitesse.

Depuis le 5 janvier 2025, chaque trajet en taxi (0,75 $) ou en VTC à grand volume (1,50 $) qui entre dans la zone
de péage (Manhattan au sud de la 60e rue), en sort, y circule ou la traverse paie un péage par trajet, en plus du
péage des voitures particulières.

Méthode : différence de différences sur séries quotidiennes, d'une année sur l'autre.
- Pour chaque jour, D = log(groupe traité) − log(groupe témoin) : trajets qui touchent la zone contre trajets
  entièrement hors de Manhattan, ou vitesse dans la zone contre vitesse hors de Manhattan. Le témoin absorbe ce qui
  touche toute la ville (météo, jours fériés, conjoncture).
- On compare D au même jour de la semaine un an plus tôt (364 jours) : ΔD = D(jour) − D(jour − 364). Pour 2026, la
  comparaison se fait avec 2024 (728 jours), dernière année sans péage. La saisonnière propre à chaque groupe
  s'annule.
- Moyenne des ΔD sur une année, erreurs-types de Newey-West (les jours voisins se ressemblent).
- Les écarts d'une année sur l'autre ne sont pas nuls avant le péage : la zone perd des trajets face au reste de
  la ville depuis 2023. On mesure donc une rupture de tendance : effet 2025 = ΔD(2025 contre 2024) − ΔD(2024
  contre 2023). Placebo : ΔD(2024 contre 2023) − ΔD(2023 contre 2022), qui doit être nul si la tendance est stable.
- Témoin principal : le reste de Manhattan (au nord de la 60e rue), voisin et comparable. Les autres
  arrondissements servent de second témoin ; pour les taxis jaunes, ils ne conviennent pas (leurs courses y ont
  été multipliées par plus de cinq entre 2022 et 2025).

Usage : python src/analyses.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
AGR = DATA / "agregats"
DEBUT_PEAGE = pd.Timestamp("2025-01-05")
ANNEE_REF = 2024
NOMS = {"yellow": "taxis jaunes", "green": "taxis verts", "fhvhv": "VTC (Uber, Lyft)"}
KMH_PAR_MPH = 1.609344


# ---------- Estimation ----------
def ecarts_annuels(traite: pd.Series, temoin: pd.Series) -> pd.DataFrame:
    """ΔD par jour. traite et temoin : séries quotidiennes positives indexées par date."""
    d = np.log(traite.where(traite > 0)) - np.log(temoin.where(temoin > 0))
    d = d.dropna()
    d.index = pd.DatetimeIndex(d.index)
    annee = d.index.year
    k = np.where(annee > ANNEE_REF, annee - ANNEE_REF, 1)                 # 2025 → 2024, 2026 → 2024, sinon année − 1
    base = d.index - pd.to_timedelta(364 * k, "D")
    delta = d.to_numpy() - d.reindex(base).to_numpy()
    attendue = np.where(annee > ANNEE_REF, ANNEE_REF, annee - 1)           # la base doit tomber dans l'année voulue
    delta = np.where(base.year == attendue, delta, np.nan)
    out = pd.DataFrame({"date": d.index, "D": d.to_numpy(), "delta": delta, "base": base}).dropna()
    out["periode"] = periode(out["date"])
    return out


def periode(dates: pd.Series) -> pd.Series:
    dates = pd.to_datetime(pd.Series(dates))
    a = dates.dt.year
    lab = np.where(dates >= DEBUT_PEAGE, a.astype(str) + " (contre 2024)",
                   np.where(a <= ANNEE_REF, "placebo " + a.astype(str) + " (contre " + (a - 1).astype(str) + ")", "avant le péage"))
    return pd.Series(lab, index=dates.index)


def moyenne_hac(x: np.ndarray, lags: int = 14) -> tuple[float, float]:
    """Moyenne et erreur-type de Newey-West (noyau de Bartlett)."""
    x = np.asarray(x, float)
    n = len(x)
    if n < 3:
        return float("nan"), float("nan")
    e = x - x.mean()
    s = e @ e / n
    for l in range(1, min(lags, n - 1) + 1):
        s += 2 * (1 - l / (lags + 1)) * (e[l:] @ e[:-l]) / n
    return float(x.mean()), float(np.sqrt(max(s, 0) / n))


def effets(ec: pd.DataFrame) -> list[dict]:
    lignes = []
    for p, g in ec.groupby("periode"):
        if p == "avant le péage":
            continue
        m, se = moyenne_hac(g["delta"].to_numpy())
        lignes.append({"periode": p, "jours": int(len(g)), "log": m, "se": se, "effet": float(np.expm1(m)),
                       "ic_bas": float(np.expm1(m - 1.96 * se)), "ic_haut": float(np.expm1(m + 1.96 * se))})
    return sorted(lignes, key=lambda r: (not r["periode"].startswith("placebo"), r["periode"]))


def mensuel(ec: pd.DataFrame) -> list[dict]:
    lignes = []
    for mois, g in ec.groupby(ec["date"].dt.to_period("M")):
        m, se = moyenne_hac(g["delta"].to_numpy(), lags=7)
        lignes.append({"mois": str(mois), "effet": float(np.expm1(m)), "ic_bas": float(np.expm1(m - 1.96 * se)),
                       "ic_haut": float(np.expm1(m + 1.96 * se)), "jours": int(len(g))})
    return lignes


# ---------- Données ----------
def connexion() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(f"CREATE VIEW q AS SELECT * FROM read_parquet('{AGR}/quotidien_*.parquet', union_by_name = true)")
    con.execute(f"CREATE VIEW zm AS SELECT * FROM read_parquet('{AGR}/zones_*.parquet', union_by_name = true)")
    return con


def series_quotidiennes(con: duckdb.DuckDBPyConnection, depuis: str = "2022-01-01") -> pd.DataFrame:
    """Par service, jour, classe de trajet et plage tarifaire du péage (plein tarif : 5 h-21 h en semaine,
    9 h-21 h le week-end ; sinon nuit)."""
    return con.execute(f"""
        SELECT service, jour,
               CASE WHEN o = 'Z' AND d = 'Z' THEN 'ZZ' WHEN o = 'Z' OR d = 'Z' THEN 'Z_autre'
                    WHEN o = 'M' AND d = 'M' THEN 'MM' WHEN o = 'B' AND d = 'B' THEN 'BB' ELSE 'autre' END AS classe,
               CASE WHEN (dayofweek(jour) BETWEEN 1 AND 5 AND heure BETWEEN 5 AND 20)
                      OR (dayofweek(jour) IN (0, 6) AND heure BETWEEN 9 AND 20) THEN 'plein tarif' ELSE 'nuit' END AS tarif,
               sum(n) AS n, sum(n_peage) AS n_peage, sum(peage) AS peage, sum(n_valides) AS n_valides,
               sum(dist_valides) AS dist, sum(duree_valides) AS duree, sum(prix) AS prix
        FROM q WHERE jour >= DATE '{depuis}' GROUP BY ALL
    """).fetchdf().assign(jour=lambda x: pd.to_datetime(x["jour"]))


def serie(s: pd.DataFrame, service: str, classes: list[str], mesure: str, tarif: str | None = None) -> pd.Series:
    g = s[(s["service"] == service) & s["classe"].isin(classes)]
    if tarif:
        g = g[g["tarif"] == tarif]
    j = g.groupby("jour")[["n", "dist", "duree", "n_valides"]].sum()
    if mesure == "trajets":
        return j["n"]
    v = j["dist"] / j["duree"] * 3600 * KMH_PAR_MPH          # km/h
    return v.where(j["n_valides"] >= 200)


ANALYSES = [
    # (clé, libellé, mesure, classes traitées, classes témoins, plage)
    ("trajets_zone", "Trajets qui touchent la zone (témoin : reste de Manhattan)", "trajets", ["ZZ", "Z_autre"], ["MM"], None),
    ("trajets_internes", "Trajets entièrement dans la zone (témoin : reste de Manhattan)", "trajets", ["ZZ"], ["MM"], None),
    ("trajets_zone_temoin_hors_manhattan", "Trajets qui touchent la zone (témoin : hors de Manhattan)", "trajets", ["ZZ", "Z_autre"], ["BB"], None),
    ("vitesse_zone", "Vitesse dans la zone (témoin : reste de Manhattan)", "vitesse", ["ZZ"], ["MM"], None),
    ("vitesse_zone_plein_tarif", "Vitesse dans la zone, heures de plein tarif", "vitesse", ["ZZ"], ["MM"], "plein tarif"),
    ("vitesse_zone_nuit", "Vitesse dans la zone, nuit (peu d'embouteillages)", "vitesse", ["ZZ"], ["MM"], "nuit"),
    ("vitesse_zone_temoin_hors_manhattan", "Vitesse dans la zone (témoin : hors de Manhattan)", "vitesse", ["ZZ"], ["BB"], None),
    ("vitesse_manhattan_nord", "Vitesse dans le reste de Manhattan (témoin : hors de Manhattan)", "vitesse", ["MM"], ["BB"], None),
]


def cotes_taxis(s: pd.DataFrame, classes: list[str]) -> pd.Series:
    """Cote des taxis jaunes face aux VTC (trajets en taxi / trajets en VTC) pour des classes de trajets."""
    g = s[s["classe"].isin(classes) & s["service"].isin(["yellow", "fhvhv"])].groupby(["jour", "service"])["n"].sum().unstack()
    return g["yellow"] / g["fhvhv"]


def ruptures(lignes: list[dict]) -> list[dict]:
    """Rupture de tendance : écart d'une année sur l'autre après le péage, moins celui de l'année précédente."""
    e = {r["periode"]: r for r in lignes}
    a23, a24 = e.get("placebo 2023 (contre 2022)"), e.get("placebo 2024 (contre 2023)")
    a25, a26 = e.get("2025 (contre 2024)"), e.get("2026 (contre 2024)")
    out = []
    for nom, x, y, k in (("placebo de rupture 2024", a24, a23, 1), ("rupture 2025", a25, a24, 1), ("rupture 2026", a26, a24, 2)):
        if x and y and x["log"] == x["log"] and y["log"] == y["log"]:
            m, se = x["log"] - k * y["log"], float(np.hypot(x["se"], k * y["se"]))
            out.append({"periode": nom, "jours": x["jours"], "log": m, "se": se, "effet": float(np.expm1(m)),
                        "ic_bas": float(np.expm1(m - 1.96 * se)), "ic_haut": float(np.expm1(m + 1.96 * se))})
    return out


def estimer(s: pd.DataFrame) -> tuple[list[dict], dict]:
    tableau, courbes = [], {}
    travaux = [(service, cle, lib, (lambda service=service, mesure=mesure, t=t, plage=plage: serie(s, service, t, mesure, plage)),
                (lambda service=service, mesure=mesure, c=c, plage=plage: serie(s, service, c, mesure, plage)))
               for service in ("yellow", "fhvhv") for cle, lib, mesure, t, c, plage in ANALYSES]
    travaux.append(("yellow", "cote_taxis_zone", "Cote des taxis face aux VTC dans la zone (témoin : reste de Manhattan)",
                    lambda: cotes_taxis(s, ["ZZ", "Z_autre"]), lambda: cotes_taxis(s, ["MM"])))
    for service, cle, lib, f_t, f_c in travaux:
        ec = ecarts_annuels(f_t(), f_c())
        if ec.empty:
            continue
        annuels = effets(ec)
        for r in annuels + ruptures(annuels):
            tableau.append({"service": service, "analyse": cle, "libelle": lib} | r)
        courbes[f"{service}|{cle}"] = mensuel(ec)
    return tableau, courbes


def niveaux(s: pd.DataFrame) -> list[dict]:
    """Vitesses moyennes (km/h) et trajets quotidiens, par année, service et classe : ordres de grandeur."""
    s = s.assign(annee=s["jour"].dt.year)
    g = s.groupby(["service", "annee", "classe"]).agg(n=("n", "sum"), dist=("dist", "sum"), duree=("duree", "sum"),
                                                     jours=("jour", "nunique")).reset_index()
    g["trajets_par_jour"] = g["n"] / g["jours"]
    g["vitesse_kmh"] = g["dist"] / g["duree"] * 3600 * KMH_PAR_MPH
    return g[["service", "annee", "classe", "trajets_par_jour", "vitesse_kmh"]].round(2).to_dict("records")


def peage(s: pd.DataFrame) -> list[dict]:
    """Depuis le 5 janvier 2025 : part des trajets qui paient, selon qu'ils touchent la zone ou non, et montants."""
    p = s[s["jour"] >= DEBUT_PEAGE].assign(annee=lambda x: x["jour"].dt.year,
                                         touche=lambda x: x["classe"].isin(["ZZ", "Z_autre"]))
    g = p.groupby(["service", "annee", "touche"]).agg(n=("n", "sum"), n_peage=("n_peage", "sum"), peage=("peage", "sum"),
                                                      jours=("jour", "nunique")).reset_index()
    g["part_qui_paient"] = g["n_peage"] / g["n"]
    g["peage_par_jour_dollars"] = g["peage"] / g["jours"]
    return g.round(4).to_dict("records")


def zones_carte(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Par zone de taxi, tous services : départs et vitesse des trajets internes à Manhattan, mêmes mois de 2024 et
    de 2025 (février à décembre, pour écarter les premiers jours de janvier 2025 sans péage)."""
    z = con.execute("""
        SELECT zone, substr(mois, 1, 4) AS annee, sum(departs) AS departs,
               sum(dist_manhattan) AS dist, sum(duree_manhattan) AS duree, sum(n_valides_manhattan) AS n_valides
        FROM zm WHERE substr(mois, 1, 4) IN ('2024', '2025') AND substr(mois, 6, 2) >= '02'
          AND service IN ('yellow', 'fhvhv') GROUP BY ALL
    """).fetchdf()
    w = z.pivot(index="zone", columns="annee", values=["departs", "dist", "duree", "n_valides"])
    out = pd.DataFrame(index=w.index)
    out["departs_2024"], out["departs_2025"] = w[("departs", "2024")], w[("departs", "2025")]
    out["evolution_departs"] = out["departs_2025"] / out["departs_2024"] - 1
    v24 = w[("dist", "2024")] / w[("duree", "2024")]
    v25 = w[("dist", "2025")] / w[("duree", "2025")]
    assez = (w[("n_valides", "2024")] >= 2000) & (w[("n_valides", "2025")] >= 2000)
    out["vitesse_2025_kmh"] = (v25 * 3600 * KMH_PAR_MPH).where(assez)
    out["evolution_vitesse"] = (v25 / v24 - 1).where(assez)
    return out.reset_index().round(4).to_dict("records")


def volumes(con: duckdb.DuckDBPyConnection) -> tuple[dict, list[dict]]:
    metas = [json.loads(p.read_text()) for p in sorted(AGR.glob("meta_*.json"))]
    m = pd.DataFrame(metas)
    res = {"fichiers": int(len(m)), "lignes": int(m["lignes"].sum()), "octets": int(m["octets"].sum()),
           "par_service": {s: {"fichiers": int(len(g)), "lignes": int(g["lignes"].sum()), "premier_mois": g["mois"].min(),
                               "dernier_mois": g["mois"].max()} for s, g in m.groupby("service")}}
    mens = con.execute("""
        SELECT service, strftime(jour, '%Y-%m') AS mois, sum(n) AS trajets FROM q GROUP BY ALL ORDER BY 2
    """).fetchdf()
    return res, mens.to_dict("records")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    con = connexion()
    vol, mens = volumes(con)
    print(f"{vol['fichiers']} fichiers, {vol['lignes']:,} lignes, {vol['octets'] / 1e9:,.1f} Go")
    s = series_quotidiennes(con)
    tableau, courbes = estimer(s)
    res = {"volumes": vol, "debut_peage": str(DEBUT_PEAGE.date()), "effets": tableau, "niveaux": niveaux(s), "peage": peage(s)}
    ctrl = OUT / "zones_controle.json"
    if ctrl.exists():
        res["zones_controle"] = json.loads(ctrl.read_text())
    zc = zones_carte(con)
    pd.DataFrame(tableau).to_csv(OUT / "effets.csv", index=False)
    texte = json.dumps(res, ensure_ascii=False, indent=1, default=float)
    (OUT / "resultats.json").write_text(re.sub(r"\b(NaN|-?Infinity)\b", "null", texte))
    page = res | {"courbes": courbes, "mensuel": mens, "zones": zc}
    texte = json.dumps(page, ensure_ascii=False, separators=(",", ":"), default=float)
    (DOCS / "donnees.json").write_text(re.sub(r"\b(NaN|-?Infinity)\b", "null", texte))      # JSON strict
    t = pd.DataFrame(tableau)
    if len(t):
        print(t[["service", "analyse", "periode", "jours", "effet", "ic_bas", "ic_haut"]].round(3).to_string())


if __name__ == "__main__":
    main()
