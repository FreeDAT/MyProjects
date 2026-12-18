"""Analyse PMO du portefeuille : dérives de coûts et de délais, météo, signal d'alerte précoce,
estimation par classe de référence, revue de la dernière édition, planning d'exemple.

Référence d'un projet (baseline) : sa première estimation publiée (coût et fin prévue).
Estimation actuelle : sa dernière estimation publiée. Les projets dont le périmètre a changé
(référentiel) sont exclus des statistiques de dérive.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.stats import fisher_exact

from pmo import meteo
from pmo.excel import construire as classeur_excel
from pmo.planning import chemin_critique, lire_gan
from pmo.valeur_acquise import depuis_avancement

RACINE = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = RACINE / "data", RACINE / "outputs", RACINE / "docs"
ANS_MIN = 2.0          # suivi minimal pour juger une dérive
SEUIL_ALERTE = 0.05    # dérive de coût jugée « précoce » si > 5 % la première année
SAUT_RUPTURE = 2.5     # coût multiplié ou divisé par plus de 2,5 d'une édition à l'autre : rupture de série
MOIS = 30.4375


def premier(s: pd.Series):
    s = s.dropna()
    return s.iloc[0] if len(s) else None


def dernier(s: pd.Series):
    s = s.dropna()
    return s.iloc[-1] if len(s) else None


def fiches_projets(p: pd.DataFrame, perimetre: set[str], derniere: str) -> pd.DataFrame:
    lignes = []
    for proj, d in p.groupby("projet"):
        d = d.sort_values("edition")
        c = d.dropna(subset=["cout_meur"])
        c = c[c["cout_meur"] > 0]
        f = d.dropna(subset=["fin_prevue"])
        t0 = d["date_edition"].iloc[0]
        an1 = c[c["date_edition"] <= t0 + pd.DateOffset(months=14)]
        c0, c1 = premier(c["cout_meur"]), dernier(c["cout_meur"])
        f0, f1 = premier(f["fin_prevue"]), dernier(f["fin_prevue"])
        derive = c1 / c0 - 1 if c0 else None
        glissement = (f1 - f0).days / MOIS if f0 is not None and f1 is not None else None
        ratios = (c["cout_meur"] / c["cout_meur"].shift()).dropna()
        rupture = bool(((ratios > SAUT_RUPTURE) | (ratios < 1 / SAUT_RUPTURE)).any())
        hausses = int((c["cout_meur"].diff() > 1e-9).sum())
        baisses = int((c["cout_meur"].diff() < -1e-9).sum())
        lignes.append({
            "projet": proj,
            "nom": d["nom"].iloc[-1],
            "ministere": d["ministere"].iloc[-1],
            "premiere_edition": d["edition"].iloc[0],
            "derniere_edition": d["edition"].iloc[-1],
            "editions": len(d),
            "annees_suivi": round((d["date_edition"].iloc[-1] - t0).days / 365.25, 2),
            "en_cours": d["edition"].iloc[-1] == derniere,
            "phase": dernier(d["phase"]),
            "debut": premier(d["debut"]),
            "cout_reference": c0,
            "cout_actuel": c1,
            "derive_cout": derive,
            "derive_cout_an1": (an1["cout_meur"].iloc[-1] / c0 - 1) if c0 and len(an1) else None,
            "fin_reference": f0,
            "fin_actuelle": f1,
            "glissement_mois": glissement,
            "revisions_hausse": hausses,
            "revisions_baisse": baisses,
            "changement_perimetre": proj in perimetre,
            "rupture_serie": rupture,
        })
    fp = pd.DataFrame(lignes)
    fp["meteo_cout"] = fp["derive_cout"].map(meteo.meteo_cout)
    fp["meteo_delai"] = fp["glissement_mois"].map(meteo.meteo_delai)
    fp["meteo"] = [meteo.meteo_globale(a, b) for a, b in zip(fp["meteo_cout"], fp["meteo_delai"])]
    return fp


def classe_reference(fp: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Projets suivis au moins deux ans, hors changement de périmètre : la « classe de référence »."""
    exclus = fp["changement_perimetre"] | fp["rupture_serie"]
    ref = fp[(fp["annees_suivi"] >= ANS_MIN) & fp["derive_cout"].notna() & ~exclus].copy()
    q = lambda s, x: float(np.nanquantile(s, x))
    stats = {
        "exclus_perimetre_ou_rupture": sorted(fp.loc[exclus & (fp["annees_suivi"] >= ANS_MIN), "nom"].tolist()),
        "projets": int(len(ref)),
        "cout_reference_total_meur": round(float(ref["cout_reference"].sum()), 1),
        "cout_actuel_total_meur": round(float(ref["cout_actuel"].sum()), 1),
        "part_en_hausse": round(float((ref["derive_cout"] > 1e-9).mean()), 3),
        "part_en_baisse": round(float((ref["derive_cout"] < -1e-9).mean()), 3),
        "part_derive_sup_20": round(float((ref["derive_cout"] > 0.20).mean()), 3),
        "derive_cout_p50": round(q(ref["derive_cout"], .5), 3),
        "derive_cout_p80": round(q(ref["derive_cout"], .8), 3),
        "derive_cout_p90": round(q(ref["derive_cout"], .9), 3),
        "glissement_p50_mois": round(q(ref["glissement_mois"].dropna(), .5), 1),
        "glissement_p80_mois": round(q(ref["glissement_mois"].dropna(), .8), 1),
        "part_glissement_sup_12": round(float((ref["glissement_mois"].dropna() > 12).mean()), 3),
        "revisions_hausse": int(ref["revisions_hausse"].sum()),
        "revisions_baisse": int(ref["revisions_baisse"].sum()),
    }
    stats["derive_portefeuille"] = round(stats["cout_actuel_total_meur"] / stats["cout_reference_total_meur"] - 1, 3)
    # Sous-échantillon : projets sortis du Panorama (estimation figée, plus proche du coût final)
    sortis = ref[~ref["en_cours"]]
    stats["sortis"] = {"projets": int(len(sortis)),
                       "derive_cout_p50": round(q(sortis["derive_cout"], .5), 3),
                       "derive_cout_p80": round(q(sortis["derive_cout"], .8), 3)}
    return ref, stats


def alerte_precoce(ref: pd.DataFrame) -> dict:
    """Une dérive dès la première année annonce-t-elle une forte dérive finale ?"""
    r = ref[(ref["annees_suivi"] >= 3) & ref["derive_cout_an1"].notna()].copy()
    r["precoce"] = r["derive_cout_an1"] > SEUIL_ALERTE
    r["forte"] = r["derive_cout"] > 0.20
    t = pd.crosstab(r["precoce"], r["forte"]).reindex(index=[True, False], columns=[True, False], fill_value=0)
    _, p = fisher_exact(t.values, alternative="greater")
    grp = {}
    for k, g in r.groupby("precoce"):
        grp["avec_alerte" if k else "sans_alerte"] = {
            "projets": int(len(g)),
            "part_derive_finale_sup_20": round(float(g["forte"].mean()), 3),
            "derive_finale_mediane": round(float(g["derive_cout"].median()), 3),
        }
    return {"seuil_premiere_annee": SEUIL_ALERTE, **grp, "p_valeur_fisher": round(float(p), 4)}


def par_phase(ref: pd.DataFrame, p: pd.DataFrame) -> list[dict]:
    """Dérive selon la phase du projet au moment de sa première estimation (cône d'incertitude)."""
    ph0 = p.dropna(subset=["cout_meur"]).sort_values("edition").groupby("projet")["phase"].first()
    r = ref.assign(phase_initiale=ref["projet"].map(ph0)).dropna(subset=["phase_initiale"])
    out = []
    for ph, g in r.groupby("phase_initiale"):
        out.append({"phase_initiale": ph, "projets": int(len(g)),
                    "derive_mediane": round(float(g["derive_cout"].median()), 3),
                    "part_sup_20": round(float((g["derive_cout"] > .2).mean()), 3)})
    return sorted(out, key=lambda x: -x["projets"])


def portefeuille_par_edition(p: pd.DataFrame) -> pd.DataFrame:
    rows = []
    editions = sorted(p["edition"].unique())
    prec = set()
    for e in editions:
        d = p[p["edition"] == e]
        projets = set(d["projet"])
        rows.append({"edition": e, "projets": len(projets), "cout_total_meur": round(float(d["cout_meur"].sum()), 1),
                     "entrees": len(projets - prec) if prec else len(projets), "sorties": len(prec - projets)})
        prec = projets
    return pd.DataFrame(rows)


def revue_derniere_edition(p: pd.DataFrame, fp: pd.DataFrame) -> dict:
    """Ce qui a changé entre les deux dernières éditions : le cœur d'une revue de portefeuille."""
    eds = sorted(p["edition"].unique())
    a, b = eds[-2], eds[-1]
    pa, pb = p[p["edition"] == a].set_index("projet"), p[p["edition"] == b].set_index("projet")
    entrees = sorted(set(pb.index) - set(pa.index))
    sorties = sorted(set(pa.index) - set(pb.index))
    communs = sorted(set(pa.index) & set(pb.index))
    cout, delai = [], []
    for k in communs:
        ca, cb = pa.at[k, "cout_meur"], pb.at[k, "cout_meur"]
        if pd.notna(ca) and pd.notna(cb) and abs(cb - ca) > 0.01:
            cout.append({"projet": pb.at[k, "nom"], "avant": round(float(ca), 2), "apres": round(float(cb), 2),
                         "variation": round(float(cb / ca - 1), 3) if ca else None,
                         "changement_perimetre": bool(cb / ca > SAUT_RUPTURE or cb / ca < 1 / SAUT_RUPTURE) if ca else False})
        fa, fb = pa.at[k, "fin_prevue"], pb.at[k, "fin_prevue"]
        if pd.notna(fa) and pd.notna(fb) and abs((fb - fa).days) > 31:
            delai.append({"projet": pb.at[k, "nom"], "avant": fa.strftime("%Y-%m"), "apres": fb.strftime("%Y-%m"),
                          "glissement_mois": round((fb - fa).days / MOIS, 1)})
    nom = lambda k, df: df.at[k, "nom"]
    return {
        "edition_precedente": a, "edition": b,
        "entrees": [{"projet": nom(k, pb), "ministere": pb.at[k, "ministere"],
                     "cout_meur": None if pd.isna(pb.at[k, "cout_meur"]) else round(float(pb.at[k, "cout_meur"]), 2)} for k in entrees],
        "sorties": [{"projet": nom(k, pa), "derniere_phase": None if pd.isna(pa.at[k, "phase"]) else pa.at[k, "phase"]} for k in sorties],
        "variations_cout": sorted(cout, key=lambda x: -(x["apres"] - x["avant"])),
        "glissements": sorted(delai, key=lambda x: -x["glissement_mois"]),
    }


def trajectoires(p: pd.DataFrame, fp: pd.DataFrame) -> dict:
    t = {}
    for proj, d in p.groupby("projet"):
        d = d.sort_values("edition")
        t[proj] = [{"e": e, "c": None if pd.isna(c) else round(float(c), 2),
                    "f": None if pd.isna(f) else f.strftime("%Y-%m"), "ph": None if pd.isna(ph) else ph}
                   for e, c, f, ph in zip(d["edition"], d["cout_meur"], d["fin_prevue"], d["phase"])]
    return t


def exemple_planning() -> dict:
    t = lire_gan(RACINE / "exemple" / "planning_deploiement_logiciel.gan")
    cp = chemin_critique(t)
    # Point d'avancement fictif au jour 45, avec un budget de 600 k€ réparti au prorata des durées
    budget, jour = 600.0, 45
    poids = cp["duree"] / cp["duree"].sum()
    prevu = sum(w * min(max((jour - d0) / dur, 0), 1) for w, d0, dur in zip(poids, cp["debut_tot"], cp["duree"]) if dur > 0)
    reel = float((poids * cp["avancement"]).sum())
    va = depuis_avancement(budget, prevu, reel, depense=330.0, duree_prevue=float(cp["fin_tot"].max()))
    return {
        "taches": cp.to_dict(orient="records"),
        "duree_totale_jours": int(cp["fin_tot"].max()),
        "chemin_critique": cp.loc[cp["critique"], "tache"].tolist(),
        "valeur_acquise": {"jour": jour, "budget_keur": budget, "pv": round(va.pv, 1), "ev": round(va.ev, 1),
                           "ac": va.ac, "spi": round(va.spi, 2), "cpi": round(va.cpi, 2), "eac": round(va.eac, 1),
                           "duree_estimee_jours": round(va.duree_estimee, 1)},
    }


def main() -> dict:
    p = pd.read_parquet(DATA / "panel.parquet")
    ref_yaml = yaml.safe_load((RACINE / "referentiel" / "alias_projets.yml").read_text(encoding="utf-8"))
    perimetre = set(ref_yaml.get("perimetre", {}))
    derniere = sorted(p["edition"].unique())[-1]
    fp = fiches_projets(p, perimetre, derniere)
    ref, stats = classe_reference(fp)
    resume = {
        "editions": int(p["edition"].nunique()),
        "premiere_edition": sorted(p["edition"].unique())[0],
        "derniere_edition": derniere,
        "lignes": int(len(p)),
        "projets": int(p["projet"].nunique()),
        "libelles_publies": int(p["cle"].nunique()),
        "projets_en_cours": int(fp["en_cours"].sum()),
        "cout_portefeuille_actuel_meur": round(float(p.loc[p["edition"] == derniere, "cout_meur"].sum()), 1),
        "classe_reference": stats,
        "alerte_precoce": alerte_precoce(ref),
        "par_phase_initiale": par_phase(ref, p),
        "meteo_en_cours": fp[fp["en_cours"]]["meteo"].value_counts().to_dict(),
    }
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    cols = ["nom", "ministere", "premiere_edition", "derniere_edition", "editions", "annees_suivi", "en_cours", "phase",
            "cout_reference", "cout_actuel", "derive_cout", "fin_reference", "fin_actuelle", "glissement_mois",
            "revisions_hausse", "revisions_baisse", "meteo_cout", "meteo_delai", "meteo", "changement_perimetre", "rupture_serie"]
    fp.sort_values(["en_cours", "derive_cout"], ascending=[False, False])[cols].to_csv(OUT / "projets.csv", index=False)
    ped = portefeuille_par_edition(p)
    ped.to_csv(OUT / "portefeuille_par_edition.csv", index=False)
    revue = revue_derniere_edition(p, fp)
    plan = exemple_planning()
    classeur_excel(fp, revue, derniere, OUT / "tableau_de_bord_portefeuille.xlsx")
    (OUT / "resume.json").write_text(json.dumps(resume, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "revue_derniere_edition.json").write_text(json.dumps(revue, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")

    fpj = fp.copy()
    for c in ("debut", "fin_reference", "fin_actuelle"):
        fpj[c] = fpj[c].map(lambda x: None if pd.isna(x) else pd.Timestamp(x).strftime("%Y-%m"))
    fpj = fpj.replace({np.nan: None})
    donnees = {"resume": resume, "editions": ped.to_dict(orient="records"),
               "projets": fpj.to_dict(orient="records"), "trajectoires": trajectoires(p, fp),
               "derives_reference": sorted(round(float(x), 4) for x in ref["derive_cout"]),
               "revue": revue, "planning": plan}
    (DOCS / "donnees.json").write_text(json.dumps(donnees, ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False), encoding="utf-8")
    print(json.dumps(resume, ensure_ascii=False, indent=2))
    print(json.dumps({k: (v[:6] if isinstance(v, list) else v) for k, v in revue.items()}, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in plan.items() if k != "taches"}, ensure_ascii=False, indent=1))
    return resume


if __name__ == "__main__":
    main()
