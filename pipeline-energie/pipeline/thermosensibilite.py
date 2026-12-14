"""Thermosensibilité de la consommation d'électricité française et correction climatique.

À partir du mart dbt `fct_consommation_meteo` (consommation quotidienne RTE et température nationale
pondérée par la population) :

1. Modèle de référence estimé sur 2018-2019, avant la crise sanitaire et la crise de l'énergie :
   puissance moyenne du jour = socle + gradient de chauffage × max(0, seuil − T lissée)
   + gradient de climatisation × max(0, T lissée − seuil clim) + effets du jour de la semaine,
   des jours fériés et des congés. La température est lissée (inertie des bâtiments) ; seuils et
   lissage sont choisis par recherche exhaustive.
2. Gradient de chauffage réestimé hiver par hiver : la sensibilité au froid a-t-elle changé ?
3. Contrefactuel : ce qu'aurait consommé la France chaque jour avec les comportements de 2018-2019
   et la météo réelle. L'écart mesure l'effet de tout ce qui n'est pas la météo (sobriété, prix,
   industrie, efficacité, crise sanitaire).
4. Consommation annuelle corrigée du climat : ramenée à une température normale (moyenne
   2018-2025 du même jour de l'année).

Usage : python -m pipeline.thermosensibilite
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from dateutil.easter import easter

ROOT = Path(__file__).resolve().parents[1]
ENTREPOT = ROOT / "data" / "entrepot.duckdb"
REFERENCE = (date(2018, 1, 1), date(2019, 12, 31))


def jours_feries(annees) -> set[date]:
    out = set()
    for a in annees:
        p = easter(a)
        out |= {date(a, 1, 1), date(a, 5, 1), date(a, 5, 8), date(a, 7, 14), date(a, 8, 15), date(a, 11, 1),
                date(a, 11, 11), date(a, 12, 25), p + timedelta(days=1), p + timedelta(days=39), p + timedelta(days=50)}
    return out


def lire(entrepot: Path = ENTREPOT) -> pd.DataFrame:
    con = duckdb.connect(str(entrepot), read_only=True)
    d = con.execute("select * from main_marts.fct_consommation_meteo order by jour").df()
    con.close()
    d["jour"] = pd.to_datetime(d["jour"])
    return d


def preparer(d: pd.DataFrame, alpha: float) -> pd.DataFrame:
    d = d.sort_values("jour").copy()
    d["t_lisse"] = d["tmoy_ponderee"].ewm(alpha=alpha, adjust=False).mean()
    feries = jours_feries(range(d["jour"].dt.year.min(), d["jour"].dt.year.max() + 1))
    d["ferie"] = d["jour"].dt.date.isin(feries)
    jj = d["jour"].dt
    d["conges_ete"] = (jj.month == 8) & (jj.day <= 25)
    d["fetes"] = ((jj.month == 12) & (jj.day >= 24)) | ((jj.month == 1) & (jj.day <= 1))
    return d


def matrice(d: pd.DataFrame, seuil: float, seuil_clim: float) -> np.ndarray:
    cols = [np.ones(len(d)), np.maximum(0, seuil - d["t_lisse"]), np.maximum(0, d["t_lisse"] - seuil_clim)]
    for j in range(2, 8):                                   # lundi = référence
        cols.append((d["jour_semaine"] == j).astype(float))
    cols += [d["ferie"].astype(float), d["conges_ete"].astype(float), d["fetes"].astype(float)]
    return np.column_stack(cols)


def ajuster(d: pd.DataFrame):
    """Meilleurs seuils et lissage sur la période de référence (moindres carrés)."""
    meilleur = None
    for alpha in (1.0, 0.7, 0.5, 0.35):
        p = preparer(d, alpha)
        ref = p[(p["jour"].dt.date >= REFERENCE[0]) & (p["jour"].dt.date <= REFERENCE[1])]
        y = ref["puissance_moyenne_mw"].to_numpy()
        for s in np.arange(12, 19.5, 0.5):
            for c in np.arange(18, 25.5, 1):
                if c <= s:
                    continue
                X = matrice(ref, s, c)
                b, *_ = np.linalg.lstsq(X, y, rcond=None)
                sse = float(((y - X @ b) ** 2).sum())
                if meilleur is None or sse < meilleur[0]:
                    meilleur = (sse, alpha, float(s), float(c), b)
    sse, alpha, s, c, b = meilleur
    p = preparer(d, alpha)
    ref = p[(p["jour"].dt.date >= REFERENCE[0]) & (p["jour"].dt.date <= REFERENCE[1])]
    y = ref["puissance_moyenne_mw"].to_numpy()
    pred = matrice(ref, s, c) @ b
    return p, {"alpha_lissage": alpha, "seuil_chauffage": s, "seuil_climatisation": c,
               "socle_mw": float(b[0]), "gradient_chauffage_mw_par_degre": float(b[1]),
               "gradient_climatisation_mw_par_degre": float(b[2]),
               "r2": float(1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()),
               "mape": float(np.mean(np.abs(y - pred) / y)), "coefficients": b.tolist()}


def gradient_par_hiver(p: pd.DataFrame, seuil: float) -> list[dict]:
    """Gradient de chauffage réestimé sur chaque hiver (novembre à mars), seuil de référence."""
    out = []
    for a in range(p["jour"].dt.year.min(), p["jour"].dt.year.max() + 1):
        h = p[((p["jour"].dt.year == a) & (p["jour"].dt.month >= 11)) | ((p["jour"].dt.year == a + 1) & (p["jour"].dt.month <= 3))]
        if len(h) < 120:
            continue
        X = matrice(h, seuil, 99)[:, [0, 1] + list(range(3, 12))]
        b, *_ = np.linalg.lstsq(X, h["puissance_moyenne_mw"].to_numpy(), rcond=None)
        out.append({"hiver": f"{a}-{a + 1}", "gradient_mw_par_degre": float(b[1]), "jours": int(len(h)),
                    "t_moyenne": float(h["tmoy_ponderee"].mean())})
    return out


def normales(p: pd.DataFrame) -> pd.Series:
    """Température normale de chaque jour de l'année : moyenne 2018-2025, lissée sur 15 jours."""
    base = p[p["jour"].dt.year <= 2025]
    jda = base.groupby(base["jour"].dt.dayofyear.clip(upper=365))["t_lisse"].mean()
    etendu = pd.concat([jda.iloc[-15:], jda, jda.iloc[:15]])
    return etendu.rolling(15, center=True).mean().iloc[15:-15]


def analyser(d: pd.DataFrame) -> dict:
    p, m = ajuster(d)
    s, c, b = m["seuil_chauffage"], m["seuil_climatisation"], np.array(m["coefficients"])
    p["prevu_reference_mw"] = matrice(p, s, c) @ b
    p["ecart_reference"] = p["puissance_moyenne_mw"] / p["prevu_reference_mw"] - 1
    norm = normales(p)
    p["t_normale"] = p["jour"].dt.dayofyear.clip(upper=365).map(norm)
    effet_meteo = b[1] * (np.maximum(0, s - p["t_lisse"]) - np.maximum(0, s - p["t_normale"])) \
        + b[2] * (np.maximum(0, p["t_lisse"] - c) - np.maximum(0, p["t_normale"] - c))
    p["conso_corrigee_gwh"] = p["consommation_gwh"] - effet_meteo * 24 / 1000

    annees = []
    for a, g in p.groupby(p["jour"].dt.year):
        annees.append({"annee": int(a), "jours": int(len(g)), "complete": len(g) >= 365,
                       "conso_twh": float(g["consommation_gwh"].sum() / 1000),
                       "conso_corrigee_twh": float(g["conso_corrigee_gwh"].sum() / 1000),
                       "t_moyenne": float(g["tmoy_ponderee"].mean()),
                       "ecart_reference": float(g["consommation_gwh"].sum() / (g["prevu_reference_mw"].sum() * 24 / 1000) - 1)})
    hivers = []
    for a in range(p["jour"].dt.year.min(), p["jour"].dt.year.max() + 1):
        h = p[((p["jour"].dt.year == a) & (p["jour"].dt.month >= 11)) | ((p["jour"].dt.year == a + 1) & (p["jour"].dt.month <= 3))]
        if len(h) >= 120:
            hivers.append({"hiver": f"{a}-{a + 1}", "conso_twh": float(h["consommation_gwh"].sum() / 1000),
                           "ecart_reference": float(h["consommation_gwh"].sum() / (h["prevu_reference_mw"].sum() * 24 / 1000) - 1),
                           "t_moyenne": float(h["tmoy_ponderee"].mean())})
    mois = (p.groupby(p["jour"].dt.to_period("M"))
            .apply(lambda g: pd.Series({"ecart": g["consommation_gwh"].sum() / (g["prevu_reference_mw"].sum() * 24 / 1000) - 1,
                                        "t": g["tmoy_ponderee"].mean()}), include_groups=False).reset_index())
    froid = p.loc[p["tmoy_ponderee"].idxmin()]
    return {
        "periode": {"debut": str(p["jour"].min().date()), "fin": str(p["jour"].max().date()), "jours": int(len(p))},
        "modele": {k: v for k, v in m.items() if k != "coefficients"} | {"reference": f"{REFERENCE[0].year}-{REFERENCE[1].year}"},
        "un_degre_de_moins_gwh_par_jour": m["gradient_chauffage_mw_par_degre"] * 24 / 1000,
        "jour_le_plus_froid": {"jour": str(froid["jour"].date()), "t": float(froid["tmoy_ponderee"]), "pointe_mw": float(froid["pointe_mw"]),
                               "conso_gwh": float(froid["consommation_gwh"])},
        "gradients_hiver": gradient_par_hiver(p, s),
        "annees": annees, "hivers": hivers,
        "mois": [{"mois": str(r["jour"]), "ecart": float(r["ecart"]), "t": float(r["t"])} for _, r in mois.iterrows()],
        "points": [[str(r.jour.date()), round(r.tmoy_ponderee, 1), round(r.puissance_moyenne_mw), int(r.jour_semaine)]
                   for r in p[["jour", "tmoy_ponderee", "puissance_moyenne_mw", "jour_semaine"]].itertuples()],
    }


def main() -> None:
    r = analyser(lire())
    for dossier in (ROOT / "outputs", ROOT / "docs"):
        dossier.mkdir(exist_ok=True)
    (ROOT / "outputs" / "thermosensibilite.json").write_text(json.dumps({k: v for k, v in r.items() if k not in ("points", "mois")},
                                                                         ensure_ascii=False, indent=1))
    (ROOT / "docs" / "donnees.json").write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")))
    m = r["modele"]
    print(f"Période {r['periode']['debut']} → {r['periode']['fin']} ({r['periode']['jours']} jours)")
    print(f"Référence {m['reference']} : seuil de chauffage {m['seuil_chauffage']} °C, gradient {m['gradient_chauffage_mw_par_degre']:,.0f} MW/°C, "
          f"R² {m['r2']:.3f}, erreur moyenne {m['mape']:.1%}")
    for h in r["hivers"]:
        print(f"Hiver {h['hiver']} : {h['conso_twh']:.0f} TWh, écart au comportement 2018-2019 {h['ecart_reference']:+.1%}")


if __name__ == "__main__":
    main()
