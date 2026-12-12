"""Le marché du médicament de ville en France, année après année : taille, classes thérapeutiques, substances qui
montent et qui baissent, part du prix et du volume dans la croissance, focus sur les analogues du GLP-1, profils
d'âge et de sexe, et projection prudente de l'année suivante."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
ATC1 = {"A": "Appareil digestif et métabolisme", "B": "Sang et organes hématopoïétiques", "C": "Système cardiovasculaire",
        "D": "Dermatologie", "G": "Système génito-urinaire et hormones sexuelles", "H": "Hormones systémiques (hors hormones sexuelles)",
        "J": "Anti-infectieux généraux", "L": "Antinéoplasiques et immunomodulateurs", "M": "Muscle et squelette", "N": "Système nerveux",
        "P": "Antiparasitaires", "R": "Système respiratoire", "S": "Organes sensoriels", "V": "Divers"}
AGES = {0: "moins de 20 ans", 20: "20 à 59 ans", 60: "60 ans et plus"}


def normaliser_nom(x: pd.Series) -> pd.Series:
    return (x.fillna("").str.upper().str.normalize("NFKD").str.encode("ascii", "ignore").str.decode("ascii")
            .str.replace(r"[^A-Z0-9]+", " ", regex=True).str.strip())


def harmoniser(s: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """La classification ATC change (2020 : analogues du GLP-1 de A10BX vers A10BJ ; 2022 : inhibiteurs de protéines
    kinases de L01XE vers L01E…). Un ancien code est ramené au code le plus récent de la même substance (même nom)
    s'il lui succède : l'ancien code disparaît au plus tard l'année où le nouveau apparaît. L'année de bascule, les
    deux codes coexistent souvent (stocks, délais de mise à jour) ; au-delà d'une année commune, ce sont deux usages
    distincts (hydrocortisone digestive et systémique, par exemple) et chaque code est gardé."""
    s = s.copy()
    s["cle"] = normaliser_nom(s.l_atc5)
    annees = s.groupby("ATC5").annee.agg(["min", "max"])
    carte = {}
    for cle, codes in s[s.cle != ""].groupby("cle").ATC5.unique().items():
        if len(codes) < 2:
            continue
        a = annees.loc[codes].sort_values(["max", "min"])
        recent = a.index[-1]
        for code, r in a.iloc[:-1].iterrows():
            if r["max"] <= a.loc[recent, "min"] and r["min"] < a.loc[recent, "min"]:
                carte[code] = recent
    changes = s[s.ATC5.isin(carte)].drop_duplicates("ATC5")
    s["ATC5"] = s.ATC5.replace(carte)
    noms = s.sort_values("annee").groupby("ATC5").l_atc5.last()
    s = s.groupby(["ATC5", "annee"], as_index=False)[["nbc", "REM", "BSE", "BOITES"]].sum()
    s["l_atc5"] = s.ATC5.map(noms)
    return s, [{"ancien": a, "nouveau": carte[a], "nom": str(n).capitalize()} for a, n in zip(changes.ATC5, changes.l_atc5)]


def charger() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    s = pd.read_parquet(DATA / "atc5.parquet")
    s = s[s.ATC5.notna() & (s.ATC5.str.len() == 7)].copy()
    s, changements = harmoniser(s)
    charger.changements = changements
    s["ATC1"], s["ATC2"] = s.ATC5.str[0], s.ATC5.str[:3]
    labels2 = {}
    if (DATA / "atc2.parquet").exists():
        a2 = pd.read_parquet(DATA / "atc2.parquet")
        labels2 = a2.sort_values("annee").groupby("ATC2").l_atc2.last().to_dict()
    ag = pd.read_parquet(DATA / "atc5_age_sexe.parquet") if (DATA / "atc5_age_sexe.parquet").exists() else pd.DataFrame()
    return s, ag, labels2


def marche_annuel(s: pd.DataFrame) -> list[dict]:
    g = s.groupby("annee").agg(rem=("REM", "sum"), bse=("BSE", "sum"), boites=("BOITES", "sum"), substances=("ATC5", "nunique"))
    return [{"annee": int(a), **{k: float(v) for k, v in r.items()}} for a, r in g.iterrows()]


def croissance_annuelle(debut: float, fin: float, ans: int) -> float | None:
    return float((fin / debut) ** (1 / ans) - 1) if debut > 0 and fin > 0 and ans > 0 else None


def prix_volume(s: pd.DataFrame, a0: int, a1: int) -> dict:
    """Décomposition de la variation des remboursements entre deux années : volume (boîtes au prix de départ),
    prix et gamme (variation du remboursement par boîte), entrées et sorties de substances."""
    x0 = s[s.annee == a0].set_index("ATC5")[["REM", "BOITES"]]
    x1 = s[s.annee == a1].set_index("ATC5")[["REM", "BOITES"]]
    communs = x0.index.intersection(x1.index)
    c0, c1 = x0.loc[communs], x1.loc[communs]
    ok = (c0.BOITES > 0) & (c1.BOITES > 0)
    p0, p1 = c0.REM[ok] / c0.BOITES[ok], c1.REM[ok] / c1.BOITES[ok]
    volume = float(((c1.BOITES[ok] - c0.BOITES[ok]) * p0).sum())
    prix = float(((p1 - p0) * c1.BOITES[ok]).sum())
    autres = float((c1.REM[~ok] - c0.REM[~ok]).sum())
    entrees = float(x1.REM[~x1.index.isin(x0.index)].sum())
    sorties = float(-x0.REM[~x0.index.isin(x1.index)].sum())
    return {"debut": a0, "fin": a1, "rem_debut": float(x0.REM.sum()), "rem_fin": float(x1.REM.sum()), "volume": volume, "prix": prix + autres,
            "entrees": entrees, "sorties": sorties, "substances_entrees": int((~x1.index.isin(x0.index)).sum()),
            "substances_sorties": int((~x0.index.isin(x1.index)).sum())}


def projeter(serie: pd.Series, ans: int = 4) -> dict | None:
    """Tendance log-linéaire sur les dernières années, prolongée d'un an (une extrapolation, pas une prévision)."""
    y = serie.dropna().tail(ans)
    if len(y) < 3 or (y <= 0).any():
        return None
    t = np.arange(len(y))
    b, a = np.polyfit(t, np.log(y.to_numpy()), 1)
    resid = np.log(y.to_numpy()) - (a + b * t)
    s = float(np.sqrt((resid ** 2).sum() / max(len(y) - 2, 1)))
    centre = float(np.exp(a + b * len(y)))
    return {"annee": int(y.index.max() + 1), "valeur": centre, "bas": centre * np.exp(-1.96 * max(s, 0.02)), "haut": centre * np.exp(1.96 * max(s, 0.02)),
            "croissance_tendance": float(np.exp(b) - 1)}


def propre(o):
    """Remplace les valeurs manquantes (NaN) par null : le JSON des navigateurs ne connaît pas NaN."""
    if isinstance(o, float):
        return None if not np.isfinite(o) else o
    if isinstance(o, dict):
        return {k: propre(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [propre(v) for v in o]
    return o


def main() -> None:
    s, ag, labels2 = charger()
    annees = sorted(s.annee.unique())
    a0, a1 = int(annees[0]), int(annees[-1])
    sources = json.loads((DATA / "sources.json").read_text()) if (DATA / "sources.json").exists() else {}
    marche = marche_annuel(s)

    piv = s.pivot_table(index="ATC5", columns="annee", values="REM", aggfunc="sum")
    boites = s.pivot_table(index="ATC5", columns="annee", values="BOITES", aggfunc="sum")
    conso = s.pivot_table(index="ATC5", columns="annee", values="nbc", aggfunc="sum")
    noms = s.sort_values("annee").groupby("ATC5").l_atc5.last().fillna(pd.Series(s.ATC5.unique(), index=s.ATC5.unique()))
    tot1 = piv[a1].sum()

    def ligne(code: str) -> dict:
        r = piv.loc[code]
        return {"atc5": code, "nom": str(noms[code]).capitalize(), "classe": code[:3], "rem": float(r.get(a1, np.nan)), "part": float(r.get(a1, 0) / tot1),
                "rem_debut": float(r.get(a0, np.nan)) if not pd.isna(r.get(a0)) else None,
                "croissance_annuelle": croissance_annuelle(r.get(a0, np.nan), r.get(a1, np.nan), a1 - a0),
                "consommants": float(conso.loc[code].get(a1, np.nan)) if code in conso.index else None,
                "rem_par_boite": float(r.get(a1, np.nan) / boites.loc[code].get(a1, np.nan)) if code in boites.index and boites.loc[code].get(a1, 0) else None}

    top = [ligne(c) for c in piv[a1].sort_values(ascending=False).head(25).index]
    delta = (piv[a1].fillna(0) - piv[a0].fillna(0)).sort_values()
    hausses = [{**ligne(c), "variation": float(delta[c])} for c in delta.tail(12).index[::-1]]
    baisses = [{**ligne(c), "variation": float(delta[c])} for c in delta.head(10).index]

    g1 = s.groupby(["annee", "ATC1"]).REM.sum().unstack()
    atc1 = [{"atc1": k, "nom": ATC1.get(k, k), "rem": {str(int(a)): float(v) for a, v in g1[k].items()}} for k in g1.columns]
    g2 = s.groupby(["annee", "ATC2"]).REM.sum().unstack()
    classes = []
    for k in g2.loc[a1].sort_values(ascending=False).head(15).index:
        classes.append({"atc2": k, "nom": str(labels2.get(k, k)).capitalize(), "rem": float(g2.loc[a1, k]), "part": float(g2.loc[a1, k] / g2.loc[a1].sum()),
                        "croissance_annuelle": croissance_annuelle(g2.loc[a0, k], g2.loc[a1, k], a1 - a0),
                        "serie": {str(int(a)): float(v) for a, v in g2[k].items()}, "projection": projeter(g2[k])})

    glp1 = s[s.ATC5.str.startswith("A10BJ")]
    focus = [{"atc5": c, "nom": str(noms[c]).capitalize(), "rem": {str(int(a)): float(v) for a, v in d.set_index("annee").REM.items()},
              "consommants": {str(int(a)): float(v) for a, v in d.set_index("annee").nbc.items()}} for c, d in glp1.groupby("ATC5")]

    profils = []
    if len(ag):
        ag = ag[ag.annee == a1]
        for code in [t["atc5"] for t in top[:12]] + list(glp1.ATC5.unique()):
            d = ag[ag.ATC5 == code]
            if not len(d) or code in [p["atc5"] for p in profils]:
                continue
            tot = d.nbc.sum()
            profils.append({"atc5": code, "nom": str(noms[code]).capitalize(),
                            "age": {AGES.get(int(k), str(k)): float(v / tot) for k, v in d.groupby("age").nbc.sum().items() if int(k) in AGES},
                            "femmes": float(d[d.sexe.astype(int) == 2].nbc.sum() / d[d.sexe.astype(int).isin([1, 2])].nbc.sum())})

    pv = prix_volume(s, a0, a1)
    pv_recent = prix_volume(s, int(annees[-2]), a1)
    series = {c: {"n": str(noms[c]).capitalize(), "r": [None if pd.isna(piv.loc[c].get(a)) else round(float(piv.loc[c].get(a)), 0) for a in annees],
                  "c": [None if c not in conso.index or pd.isna(conso.loc[c].get(a)) else int(conso.loc[c].get(a)) for a in annees]}
              for c in piv.index if piv.loc[c].max() >= 1e5}
    proj_total = projeter(pd.Series({int(m["annee"]): m["rem"] for m in marche}))
    resultats = {"sources": sources, "annees": [int(a) for a in annees], "marche": marche, "projection_marche": proj_total,
                 "croissance_annuelle_marche": croissance_annuelle(marche[0]["rem"], marche[-1]["rem"], a1 - a0),
                 "concentration": {"top10": float(piv[a1].sort_values(ascending=False).head(10).sum() / tot1),
                                   "top50": float(piv[a1].sort_values(ascending=False).head(50).sum() / tot1), "substances": int(piv[a1].notna().sum())},
                 "prix_volume": pv, "prix_volume_recent": pv_recent, "top": top, "hausses": hausses, "baisses": baisses,
                 "classes": classes, "atc1": atc1, "glp1": focus, "profils": profils,
                 "codes_harmonises": getattr(charger, "changements", [])}
    resultats, series = propre(resultats), propre(series)
    OUT.mkdir(exist_ok=True)
    (OUT / "resultats.json").write_text(json.dumps({k: v for k, v in resultats.items() if k not in ("atc1",)}, ensure_ascii=False, indent=1, allow_nan=False))
    DOCS.mkdir(exist_ok=True)
    (DOCS / "donnees.json").write_text(json.dumps({**resultats, "series": series}, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    print(json.dumps({"marche": marche, "pv": pv, "pv_recent": pv_recent, "top": [(t["nom"], round(t["rem"] / 1e6)) for t in top[:10]],
                      "hausses": [(t["nom"], round(t["variation"] / 1e6)) for t in hausses[:8]], "concentration": resultats["concentration"],
                      "glp1": [(f["nom"], f["rem"]) for f in focus]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
