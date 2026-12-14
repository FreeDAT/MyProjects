"""Chiffres de l'étude de cas produit, tirés de deux autres projets du portfolio, sans donnée inventée.

- Marché et opportunité : enquêtes SINOE de l'ADEME (projet dechets-collectivites-ademe) — collectivités
  chargées de la collecte, population, verre collecté par habitant selon la typologie d'habitat.
- Valeur pour l'exploitant : simulation de huit semaines de collecte du verre à Paris
  (projet collecte-verre-paris) — vidages, heures de camion, débordements selon la stratégie.
- Prototype : les 1 277 points d'apport volontaire du verre de Paris et le verre déposé par jour.

Usage : python src/analyse.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
DECHETS = REPO / "dechets-collectivites-ademe" / "docs" / "donnees.json"
VERRE = REPO / "collecte-verre-paris" / "docs" / "donnees.json"


def marche(dechets: dict) -> dict:
    c = pd.DataFrame(dechets["collectivites"])
    c = c[c["verre"].notna() & (c["population"] > 0)]
    typo = c.groupby("typologie")["verre"].quantile([.5, .75]).unstack()
    typo.columns = ["mediane", "q3"]
    c = c.join(typo, on="typologie")
    c["ecart_q3_t"] = (c["q3"] - c["verre"]).clip(lower=0) * c["population"] / 1000
    c["ecart_mediane_t"] = (c["mediane"] - c["verre"]).clip(lower=0) * c["population"] / 1000
    taille = pd.cut(c["population"], [0, 20_000, 50_000, 100_000, 300_000, np.inf],
                    labels=["moins de 20 000", "20 000 à 50 000", "50 000 à 100 000", "100 000 à 300 000", "300 000 et plus"])
    seg = c.groupby(taille, observed=False).agg(collectivites=("nom", "size"), population=("population", "sum"),
                                                verre_t=("verre", lambda s: float((s * c.loc[s.index, "population"]).sum() / 1000)))
    return {
        "annee": dechets["annee_comparaison"],
        "collectivites": int(len(c)), "population": int(c["population"].sum()),
        "verre_t": float((c["verre"] * c["population"]).sum() / 1000),
        "verre_kg_hab": float((c["verre"] * c["population"]).sum() / c["population"].sum()),
        "potentiel_verre_t": float(c["ecart_q3_t"].sum()),
        "potentiel_mediane_t": float(c["ecart_mediane_t"].sum()),
        "part_sous_mediane": float((c["verre"] < c["mediane"]).mean()),
        "typologies": [{"typologie": t, "mediane": float(r["mediane"]), "q3": float(r["q3"]),
                        "collectivites": int((c["typologie"] == t).sum()),
                        "potentiel_t": float(c.loc[c["typologie"] == t, "ecart_q3_t"].sum())} for t, r in typo.iterrows()],
        "segments": [{"taille": str(k), **{kk: (int(v) if kk != "verre_t" else float(v)) for kk, v in r.items()}} for k, r in seg.iterrows()],
    }


def valeur(verre: dict) -> dict:
    s = verre["resultats"]["strategies"]
    a, b, c = s["A"], s["B"], s["C"]
    return {"parametres": verre["resultats"]["parametres"], "strategies": s,
            "gain_c_vs_b": {"vidages": c["vidages_par_semaine"] / b["vidages_par_semaine"] - 1,
                            "heures": c["heures_par_semaine"] / b["heures_par_semaine"] - 1,
                            "km": c["km_par_semaine"] / b["km_par_semaine"] - 1,
                            "deborde": c["verre_deborde_kg_par_semaine"] / b["verre_deborde_kg_par_semaine"] - 1},
            "gain_c_vs_a": {"deborde": c["verre_deborde_kg_par_semaine"] / a["verre_deborde_kg_par_semaine"] - 1,
                            "heures": c["heures_par_semaine"] / a["heures_par_semaine"] - 1}}


def points(verre: dict) -> list:
    """Points du prototype : longitude, latitude, type, habitants desservis, kg déposés par jour."""
    return [[round(p[0], 5), round(p[1], 5), p[2], int(p[3]), round(p[4], 1)] for p in verre["points"]]


def main() -> None:
    dechets = json.loads(DECHETS.read_text())
    verre = json.loads(VERRE.read_text())
    out = {"marche": marche(dechets), "valeur": valeur(verre), "points": points(verre),
           "sources": {"dechets": dechets["source"], "verre": "Simulation collecte-verre-paris (Ville de Paris, INSEE, OpenStreetMap, OR-Tools)"}}
    (ROOT / "docs" / "donnees.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    (ROOT / "outputs" / "chiffres_cles.json").write_text(json.dumps({k: v for k, v in out.items() if k != "points"}, ensure_ascii=False, indent=1))
    m, v = out["marche"], out["valeur"]
    print(f"{m['collectivites']} collectivités, {m['population'] / 1e6:.1f} M d'habitants, {m['verre_t'] / 1e3:.0f} kt de verre ({m['verre_kg_hab']:.1f} kg/hab)")
    print(f"Potentiel si chaque collectivité atteignait le quartile supérieur de sa typologie : {m['potentiel_verre_t'] / 1e3:.0f} kt")
    print(f"Capteurs vs fréquence adaptée : vidages {v['gain_c_vs_b']['vidages']:+.0%}, heures {v['gain_c_vs_b']['heures']:+.0%}")


if __name__ == "__main__":
    main()
