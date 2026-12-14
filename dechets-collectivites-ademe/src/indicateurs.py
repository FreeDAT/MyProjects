"""Indicateurs déchets ménagers et assimilés (DMA) par collectivité, à partir des enquêtes SINOE de l'ADEME.

Ce que calcule le script :
1. Population desservie et tonnages par flux (hors gravats) de chaque collectivité à compétence collecte.
2. Contrôles qualité : performances publiées comparées aux tonnages divisés par la population, valeurs
   aberrantes, années d'enquête partielles (repérées par la population couverte, pas en dur).
3. Tendance nationale pondérée par la population sur les années complètes et trajectoire vers
   l'objectif légal de -15 % de DMA par habitant en 2030 par rapport à 2010.
4. Comparaison de chaque collectivité à ses pairs de même typologie d'habitat (médiane, quartiles,
   rang), car un territoire touristique ou rural ne produit pas les mêmes déchets qu'une ville dense.
5. Destination des DMA (valorisation matière et organique, incinération, stockage) par département.

Usage : python src/indicateurs.py   (après src/telecharger.py)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"

# Flux hors gravats (suffixe _hg) : les gravats de déchèterie pèsent lourd et varient selon l'accueil des artisans.
FLUX = {
    "dma": "Total DMA",
    "omr": "Ordures ménagères résiduelles",
    "verre": "Verre",
    "papier": "Emballages et papiers",
    "biodechet": "Biodéchets",
    "aut_cs_men": "Autres collectes séparées",
    "dech": "Déchèteries",
}
SEUIL_COUVERTURE = 0.9        # une année est « complète » si elle couvre au moins 90 % de la population maximale observée
BORNES_KG_HAB = (150, 2500)   # en dehors : valeur exclue des comparaisons (erreur de saisie probable ou territoire atypique)
OBJECTIF_2030 = -0.15         # Code de l'environnement, art. L541-1 : -15 % de DMA par habitant en 2030 par rapport à 2010
MATIERE = {"Valorisation matière", "Valorisation organique"}


def lire(nom: str) -> pd.DataFrame:
    return pd.read_csv(DATA / f"{nom}.csv.gz", dtype={"code_departement": str, "code_region": str, "C_DEPT": str})


# --------------------------------------------------------------------------- collectivités

def table_collectivites(tonnage: pd.DataFrame, perf: pd.DataFrame, acteurs: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par collectivité et année : population, tonnes et kg/hab par flux, typologie."""
    cle = ["annee", "code_acteur"]
    t = tonnage[cle + ["libelle_acteur", "code_departement", "libelle_departement", "code_region", "libelle_region"]
                + [f"tonnage_{f}_hg" for f in FLUX]].copy()
    p = perf[cle + [f"perf_{f}_hg" for f in FLUX]]
    a = acteurs[cle + ["typa1", "pop_adh_coll"]].drop_duplicates(cle)
    d = t.merge(p, on=cle, how="left").merge(a, on=cle, how="left")
    d = d.rename(columns={f"tonnage_{f}_hg": f"t_{f}" for f in FLUX} | {f"perf_{f}_hg": f"perf_{f}" for f in FLUX})
    # population : celle déclarée pour la collecte, sinon déduite de tonnage / performance
    pop_deduite = d["t_dma"] / d["perf_dma"].where(d["perf_dma"] > 0) * 1000
    d["population"] = d["pop_adh_coll"].where(d["pop_adh_coll"] > 0, pop_deduite)
    d = d[(d["population"] > 0) & (d["t_dma"] > 0)].copy()
    for f in FLUX:
        d[f"kg_{f}"] = d[f"t_{f}"].fillna(0) / d["population"] * 1000
    d["t_cs"] = d["t_dma"] - d["t_omr"].fillna(0)
    d["part_tri"] = (d["t_cs"] / d["t_dma"]).clip(0, 1)           # part des DMA collectée hors poubelle résiduelle
    # écart entre la performance publiée et notre calcul (population différente, corrections ADEME)
    d["ecart_perf"] = (d["kg_dma"] / d["perf_dma"] - 1).where(d["perf_dma"] > 0)
    # une collectivité a toujours des ordures résiduelles : OMR nulles = flux déclarés incomplets
    # (fréquent avant 2017, quand la collecte des OMR relevait d'un autre syndicat)
    d["flux_incomplets"] = d["t_omr"].fillna(0) <= 0
    d["aberrant"] = ~d["kg_dma"].between(*BORNES_KG_HAB) | d["flux_incomplets"]
    d["typologie"] = d["typa1"].fillna("Non renseignée").str.capitalize()
    return d.drop(columns=["typa1", "pop_adh_coll"])


def annees_completes(d: pd.DataFrame) -> list[int]:
    couv = d.groupby("annee")["population"].sum()
    return sorted(int(a) for a in couv[couv >= SEUIL_COUVERTURE * couv.max()].index)


def tendance_nationale(d: pd.DataFrame) -> pd.DataFrame:
    """kg/hab pondérés par la population : somme des tonnes / somme des habitants, par année."""
    ok = d[~d["aberrant"]]
    g = ok.groupby("annee")
    n = pd.DataFrame({"collectivites": g.size(), "population": g["population"].sum()})
    for f in FLUX:
        n[f"kg_{f}"] = g[f"t_{f}"].sum() / n["population"] * 1000
    n["part_tri"] = 1 - g["t_omr"].sum() / g["t_dma"].sum()
    n["complete"] = n.index.isin(annees_completes(d))
    return n.reset_index()


def trajectoire(n: pd.DataFrame) -> dict:
    """Référence 2010 (année complète la plus proche, ou moyenne des années encadrantes), tendance et objectif 2030."""
    c = n[n["complete"]].set_index("annee")["kg_dma"]
    if 2010 in c.index:
        ref, base = float(c[2010]), "2010"
    else:
        avant, apres = c[c.index < 2010], c[c.index > 2010]
        if len(avant) and len(apres):
            ref, base = float((avant.iloc[-1] + apres.iloc[0]) / 2), f"moyenne {avant.index[-1]} et {apres.index[0]}"
        else:
            ref, base = float(c.iloc[0]), str(c.index[0])
    recent = c[c.index >= c.index.max() - 8]                       # tendance des dernières années complètes
    pente, ordonnee = np.polyfit(recent.index.values, recent.values, 1)
    cible = ref * (1 + OBJECTIF_2030)
    projete = float(pente * 2030 + ordonnee)
    return {"reference_2010": ref, "base_reference": base, "cible_2030": cible, "derniere_annee": int(c.index.max()),
            "dernier_kg": float(c.iloc[-1]), "evolution_depuis_2010": float(c.iloc[-1] / ref - 1),
            "pente_kg_par_an": float(pente), "projection_2030": projete, "ecart_projection_cible": projete - cible,
            "annee_cible_atteinte": annee_cible(cible, pente, ordonnee)}


def annee_cible(cible: float, pente: float, ordonnee: float) -> int | None:
    """Année où la tendance atteint la cible ; None si elle ne l'atteint pas avant 2060 (extrapolation sans objet)."""
    if pente >= 0:
        return None
    a = int(np.ceil((cible - ordonnee) / pente))
    return a if a <= 2060 else None


def pairs(d: pd.DataFrame, annee: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Statistiques par typologie et position de chaque collectivité parmi ses pairs, pour une année."""
    a = d[(d["annee"] == annee) & ~d["aberrant"]].copy()
    indic = ["kg_dma", "kg_omr", "part_tri", "kg_dech"]
    stats = a.groupby("typologie")[indic].describe(percentiles=[.25, .5, .75])
    s = pd.DataFrame({"collectivites": a.groupby("typologie").size(),
                      "population": a.groupby("typologie")["population"].sum()})
    for i in indic:
        for q, nom in [("25%", "q1"), ("50%", "mediane"), ("75%", "q3")]:
            s[f"{i}_{nom}"] = stats[(i, q)]
    for i in indic:
        a[f"{i}_mediane_pairs"] = a["typologie"].map(s[f"{i}_mediane"])
        a[f"{i}_rang_pairs"] = a.groupby("typologie")[i].rank(pct=True)   # 0 = le plus bas de sa typologie
    a["ecart_dma_pairs"] = a["kg_dma"] / a["kg_dma_mediane_pairs"] - 1
    return s.reset_index(), a


def evolution(d: pd.DataFrame, annees: list[int]) -> pd.DataFrame:
    """Évolution des kg de DMA par habitant de chaque collectivité entre sa première et sa dernière année complète."""
    c = d[d["annee"].isin(annees) & ~d["aberrant"]].sort_values("annee")
    g = c.groupby("code_acteur")
    e = pd.DataFrame({"premiere": g["annee"].first(), "derniere": g["annee"].last(),
                      "kg_premiere": g["kg_dma"].first(), "kg_derniere": g["kg_dma"].last()})
    e = e[e["derniere"] - e["premiere"] >= 6]                      # au moins six ans de recul
    e["evolution"] = e["kg_derniere"] / e["kg_premiere"] - 1
    return e


def qualite(d: pd.DataFrame) -> dict:
    e = d["ecart_perf"].abs().dropna()
    return {"lignes": int(len(d)), "aberrantes_exclues": int(d["aberrant"].sum()),
            "flux_incomplets": int(d["flux_incomplets"].sum()),
            "ecart_perf_median": float(e.median()), "part_ecart_perf_sup_5pc": float((e > .05).mean()),
            "sans_typologie": int((d["typologie"] == "Non renseignée").sum())}


# --------------------------------------------------------------------------- traitement

def destination(dest: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Parts de chaque filière de traitement, nationale par année et par département pour la dernière année."""
    x = dest.rename(columns={"ANNEE": "annee", "C_DEPT": "dep", "N_DEPT": "departement",
                             "L_TYP_REG_SERVICE": "filiere", "TONNAGE_DMA": "tonnes"})
    x = x[x["tonnes"] > 0]
    nat = x.pivot_table(index="annee", columns="filiere", values="tonnes", aggfunc="sum").fillna(0)
    nat_part = nat.div(nat.sum(axis=1), axis=0)
    derniere = int(x["annee"].max())
    dep = x[x["annee"] == derniere].pivot_table(index=["dep", "departement"], columns="filiere",
                                                 values="tonnes", aggfunc="sum").fillna(0)
    tot = dep.sum(axis=1)
    dep_out = pd.DataFrame({"tonnes": tot,
                            "valorisation_matiere_organique": dep[[c for c in dep if c in MATIERE]].sum(axis=1) / tot,
                            "incineration": dep[[c for c in dep if c.startswith("Incinération")]].sum(axis=1) / tot,
                            "stockage": dep[[c for c in dep if c.startswith("Stockage")]].sum(axis=1) / tot})
    nat_out = nat_part.copy()
    nat_out["tonnes_stockage"] = nat[[c for c in nat if c.startswith("Stockage")]].sum(axis=1)
    return nat_out.reset_index(), dep_out.reset_index()


# --------------------------------------------------------------------------- sortie

def arrondir(x, n=3):
    if isinstance(x, dict):
        return {k: arrondir(v, n) for k, v in x.items()}
    if isinstance(x, list):
        return [arrondir(v, n) for v in x]
    if isinstance(x, (float, np.floating)):
        return None if not np.isfinite(x) else round(float(x), n)
    if isinstance(x, np.integer):
        return int(x)
    return x


def main() -> None:
    d = table_collectivites(lire("tonnage"), lire("performance"), lire("acteurs"))
    annees = annees_completes(d)
    n = tendance_nationale(d)
    traj = trajectoire(n)
    derniere = annees[-1]
    typo, pos = pairs(d, derniere)
    evo = evolution(d, annees)
    nat_dest, dep_dest = destination(lire("destination"))

    serie = d[d["annee"].isin(annees) & ~d["aberrant"]].pivot_table(index="code_acteur", columns="annee", values="kg_dma")
    pos = pos.join(evo[["premiere", "kg_premiere", "evolution"]], on="code_acteur")
    colls = []
    for _, r in pos.sort_values("population", ascending=False).iterrows():
        s = serie.loc[r["code_acteur"]].dropna() if r["code_acteur"] in serie.index else pd.Series(dtype=float)
        colls.append({"nom": r["libelle_acteur"], "dep": r["code_departement"], "departement": r["libelle_departement"],
                      "region": r["libelle_region"], "typologie": r["typologie"], "population": int(r["population"]),
                      "dma": r["kg_dma"], "omr": r["kg_omr"], "verre": r["kg_verre"], "papier": r["kg_papier"],
                      "biodechet": r["kg_biodechet"], "dech": r["kg_dech"], "part_tri": r["part_tri"],
                      "mediane_pairs": r["kg_dma_mediane_pairs"], "ecart_pairs": r["ecart_dma_pairs"],
                      "rang_pairs": r["kg_dma_rang_pairs"], "evolution": r["evolution"], "depuis": r["premiere"],
                      "serie": {str(int(k)): v for k, v in s.items()}})

    dep_kg = (pos.groupby(["code_departement", "libelle_departement"])
              .apply(lambda g: pd.Series({"kg_dma": g["t_dma"].sum() / g["population"].sum() * 1000,
                                          "kg_omr": g["t_omr"].sum() / g["population"].sum() * 1000,
                                          "population": g["population"].sum()}), include_groups=False)
              .reset_index().rename(columns={"code_departement": "dep", "libelle_departement": "departement"}))
    deps = dep_kg.merge(dep_dest.drop(columns="departement"), on="dep", how="outer")

    resultats = {
        "source": "ADEME, base SINOE (enquêtes collecte et traitement), data.ademe.fr",
        "annees_completes": annees, "annee_comparaison": derniere,
        "annee_destination": int(nat_dest["annee"].max()),
        "flux": FLUX, "qualite": qualite(d), "trajectoire": traj,
        "national": n.to_dict(orient="records"),
        "destination_nationale": nat_dest.to_dict(orient="records"),
        "typologies": typo.to_dict(orient="records"),
        "departements": deps.to_dict(orient="records"),
        "collectivites": colls,
    }
    resultats = arrondir(resultats)
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    (OUT / "resultats.json").write_text(json.dumps({k: v for k, v in resultats.items() if k != "collectivites"},
                                                    ensure_ascii=False, indent=1))
    pos.drop(columns=[c for c in pos.columns if c.startswith("t_")]).to_csv(OUT / f"collectivites_{derniere}.csv", index=False)
    (DOCS / "donnees.json").write_text(json.dumps(resultats, ensure_ascii=False, separators=(",", ":")))
    print(f"Années complètes : {annees}")
    print(f"DMA par habitant : {traj['dernier_kg']:.0f} kg en {traj['derniere_annee']} "
          f"({traj['evolution_depuis_2010']:+.1%} depuis 2010) ; cible 2030 : {traj['cible_2030']:.0f} kg ; "
          f"projection 2030 : {traj['projection_2030']:.0f} kg")
    print(f"{len(colls)} collectivités comparées à leurs pairs en {derniere}")


if __name__ == "__main__":
    main()
