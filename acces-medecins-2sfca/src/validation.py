"""Validation contre l'APL officielle de la DREES : notre indicateur classe-t-il les communes comme elle ?

Trois indicateurs sont comparés à l'APL :
- la densité communale naïve (médecins de la commune / habitants), la mesure qu'on voit le plus souvent ;
- notre E2SFCA (distances à vol d'oiseau, population brute) ;
- notre E2SFCA avec une demande pondérée par l'âge (population standardisée de la DREES).

Mesures : corrélation de rang (Spearman), et accord sur les communes sous-dotées (APL ≤ 2,5) avec un seuil
calé pour classer la même part de population que l'APL.

Usage : python src/validation.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acces import PARENTS, commune_parente  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
SEUIL_APL = 2.5
INDICATEURS = {"densite_commune": "Densité dans la commune (naïve)", "acces_2sfca": "E2SFCA, vol d'oiseau",
               "acces_2sfca_age": "E2SFCA, demande pondérée par l'âge"}


def ramener_a_la_geographie_apl(c: pd.DataFrame, apl: pd.DataFrame) -> pd.DataFrame:
    """Si l'APL est publiée pour Paris, Lyon et Marseille entiers, on agrège nos arrondissements (moyenne pondérée)."""
    if set(PARENTS.values()) & set(apl["code_commune"]):
        c = c.assign(code_commune=commune_parente(c["code_commune"]))
    cols = [k for k in INDICATEURS if k in c]
    g = c.assign(**{k: c[k] * c["population"] for k in cols}).groupby("code_commune")
    agr = g[cols + ["population", "medecins_commune"]].sum()
    for k in cols:
        agr[k] = agr[k] / agr["population"].where(agr["population"] > 0)
    agr["densite_commune"] = agr["medecins_commune"] / agr["population"].clip(lower=1) * 1e4
    agr[["nom", "dep"]] = g[["nom", "dep"]].first()
    return agr.reset_index()


def accord_sous_dotation(m: pd.DataFrame, col: str) -> dict:
    """Seuil de notre indicateur calé sur la part de population sous-dotée selon l'APL, puis accord en population."""
    sous_apl = m["apl"] <= SEUIL_APL
    part = float(m.loc[sous_apl, "population"].sum() / m["population"].sum())
    o = m.sort_values(col)
    cum = o["population"].cumsum() / o["population"].sum()
    seuil = float(o.loc[cum <= part, col].max()) if (cum <= part).any() else float(o[col].min())
    sous_nous = m[col] <= seuil
    vp = m.loc[sous_apl & sous_nous, "population"].sum()
    return {"part_population_sous_dotee_apl": part, "seuil_cale": seuil,
            "rappel": float(vp / m.loc[sous_apl, "population"].sum()),
            "precision": float(vp / max(m.loc[sous_nous, "population"].sum(), 1)),
            "accord_global": float(m.loc[sous_apl == sous_nous, "population"].sum() / m["population"].sum())}


def comparer(c: pd.DataFrame, apl: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    m = ramener_a_la_geographie_apl(c, apl).merge(apl, on="code_commune", how="inner")
    m = m[m["population"] > 0]
    res = {"communes_comparees": int(len(m)), "population_comparee": int(m["population"].sum()),
           "annee_apl": int(apl["annee"].iloc[0]) if "annee" in apl else None, "indicateurs": {}}
    for col, libelle in INDICATEURS.items():
        if col not in m:
            continue
        rho = spearmanr(m[col], m["apl"]).statistic
        grandes = m[m["population"] >= 2000]
        res["indicateurs"][col] = {"libelle": libelle, "spearman": float(rho),
                                   "spearman_communes_2000_hab": float(spearmanr(grandes[col], grandes["apl"]).statistic),
                                   **accord_sous_dotation(m, col)}
    meilleur = max(res["indicateurs"], key=lambda k: res["indicateurs"][k]["spearman"])
    m["rang_apl"] = m["apl"].rank(pct=True)
    m["rang_nous"] = m[meilleur].rank(pct=True)
    m["ecart_rang"] = m["rang_nous"] - m["rang_apl"]
    grandes = m[m["population"] >= 10000]
    res["indicateur_retenu"] = meilleur
    res["plus_forts_desaccords"] = {
        "nous_plus_optimistes": grandes.nlargest(8, "ecart_rang")[["nom", "dep", "population", "apl", meilleur]].round(2).to_dict("records"),
        "nous_plus_pessimistes": grandes.nsmallest(8, "ecart_rang")[["nom", "dep", "population", "apl", meilleur]].round(2).to_dict("records")}
    # rapport moyen entre les deux échelles : consultations par an et par habitant / médecins pour 10 000 habitants
    res["consultations_par_medecin_pour_10000"] = float(np.average(m["apl"], weights=m["population"]) /
                                                        np.average(m[meilleur], weights=m["population"]))
    return res, m


def main() -> None:
    c = pd.read_csv(OUT / "communes_acces.csv.gz", dtype={"code_commune": str, "dep": str})
    apl = pd.read_csv(DATA / "apl.csv", dtype={"code_commune": str})
    res, m = comparer(c, apl)
    OUT.mkdir(exist_ok=True)
    (OUT / "validation_apl.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    nuage = m[m["population"] >= 1000].sample(min(4000, len(m)), random_state=0)
    col = res["indicateur_retenu"]
    (DOCS / "validation.json").write_text(json.dumps({"resultats": res, "nuage": nuage[["nom", "dep", "population", "apl", col]]
                                                      .rename(columns={col: "nous"}).round(3).values.tolist()},
                                                     ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({k: v for k, v in res.items() if k != "plus_forts_desaccords"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
