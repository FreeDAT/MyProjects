"""Rejeu de la production, mois par mois, de janvier 2023 à décembre 2025.

Question : faut-il réentraîner le modèle, et à quel rythme ? On rejoue 36 mois de ventes réelles en comparant
quatre politiques, toutes avec un contrôle champion / challenger (un nouveau modèle n'est déployé que s'il fait
mieux que le modèle en place sur le dernier mois connu) :

- statique : entraîné une fois sur 2022, jamais réentraîné
- annuel : réentraîné chaque janvier sur les 12 derniers mois
- mensuel : réentraîné chaque mois sur les 12 derniers mois
- sur alerte : réentraîné seulement quand la surveillance se déclenche (biais, erreur ou dérive des données)

Les prix réels ne sont connus qu'avec retard (DVF est publié deux fois par an) : le paramètre --delai fixe ce
retard en mois. Puis on injecte des incidents connus dans le flux de données pour vérifier que la surveillance
les détecte, et en combien de temps.

Usage : python monitoring/rejeu.py --delai 0     (puis --delai 6)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "training"), str(ROOT / "monitoring")]
from drift import psi  # noqa: E402
from qualite import controler  # noqa: E402
from train import CAT, NUM, pipeline, preparer, reference, telecharger  # noqa: E402

OUT = ROOT / "outputs"
DEBUT, FIN = "2023-01", "2025-12"
FENETRE = 12                      # mois d'historique pour chaque entraînement
SEUIL_BIAIS, SEUIL_DEGRADATION, SEUIL_PSI = 0.05, 0.15, 0.2
VARIABLES_SURVEILLEES = ["surface", "pieces", "longitude", "latitude", "terrain"]


def charger(annees=(2022, 2023, 2024, 2025)) -> pd.DataFrame:
    d = pd.concat([preparer(telecharger(a)) for a in annees], ignore_index=True)
    d["mois_vente"] = pd.to_datetime(d["date_mutation"]).dt.to_period("M")
    return d


def entrainer(d: pd.DataFrame):
    m = pipeline(0.5).set_params(modele__max_iter=250)
    return m.fit(d[NUM + CAT], d["prix_m2"])


def fenetre(d: pd.DataFrame, fin: pd.Period, mois: int = FENETRE) -> pd.DataFrame:
    return d[(d["mois_vente"] > fin - mois) & (d["mois_vente"] <= fin)]


def surveiller(lot: pd.DataFrame, modele, ref: dict, mae_ref: float) -> dict:
    """Indicateurs de surveillance sur un mois dont on connaît les prix."""
    pred = modele.predict(lot[NUM + CAT])
    err = pred - lot["prix_m2"].to_numpy()
    psis = {c: psi(ref[c], lot[c].to_numpy()) for c in VARIABLES_SURVEILLEES}
    biais = float(np.median(err) / np.median(lot["prix_m2"]))
    mae = float(np.mean(np.abs(err)))
    alertes = [f"biais {biais:+.1%}"] * (abs(biais) > SEUIL_BIAIS) + [f"erreur {mae:.0f}"] * (mae > mae_ref * (1 + SEUIL_DEGRADATION)) \
        + [f"dérive {c}" for c, v in psis.items() if v > SEUIL_PSI]
    return {"mae": mae, "biais": biais, "psi_max": max(psis.values()), "alertes": alertes}


def politique(d: pd.DataFrame, nom: str, delai: int) -> tuple[pd.DataFrame, dict]:
    mois = pd.period_range(DEBUT, FIN, freq="M")
    fin_init = pd.Period("2022-12", "M")
    train0 = fenetre(d, fin_init)
    champion, ref = entrainer(train0), reference(train0)
    mae_ref = float(np.mean(np.abs(champion.predict(train0[NUM + CAT]) - train0["prix_m2"]))) * 1.25   # repère hors échantillon
    lignes, reentrainements, deploiements, t0 = [], 0, 0, time.perf_counter()
    for t in mois:
        connu = t - 1 - delai                                    # dernier mois dont on connaît les prix
        alerte = False
        if nom == "sur_alerte" and connu > fin_init:
            alerte = bool(surveiller(d[d["mois_vente"] == connu], champion, ref, mae_ref)["alertes"])
        doit = {"statique": False, "annuel": t.month == 1, "mensuel": True, "sur_alerte": alerte}[nom]
        if doit and connu - 1 > fin_init:
            # challenger entraîné sans le dernier mois connu, jugé sur ce mois face au champion
            challenger = entrainer(fenetre(d, connu - 1))
            reentrainements += 1
            valid = d[d["mois_vente"] == connu]
            if len(valid) and np.mean(np.abs(challenger.predict(valid[NUM + CAT]) - valid["prix_m2"])) < \
                    np.mean(np.abs(champion.predict(valid[NUM + CAT]) - valid["prix_m2"])):
                champion, ref = challenger, reference(fenetre(d, connu - 1))
                deploiements += 1
        lot = d[d["mois_vente"] == t]
        err = champion.predict(lot[NUM + CAT]) - lot["prix_m2"].to_numpy()
        lignes.append({"politique": nom, "mois": str(t), "ventes": len(lot), "mae": float(np.mean(np.abs(err))),
                       "mape": float(np.mean(np.abs(err) / lot["prix_m2"].to_numpy())),
                       "biais_median": float(np.median(err) / np.median(lot["prix_m2"])), "reentraine": doit})
    r = pd.DataFrame(lignes)
    apres = r[r["mois"] >= "2024-06"]
    resume = {"politique": nom, "mae_moyenne": float(np.average(r["mae"], weights=r["ventes"])),
              "mape_moyenne": float(np.average(r["mape"], weights=r["ventes"])),
              "biais_absolu_moyen_depuis_juin_2024": float(apres["biais_median"].abs().mean()),
              "reentrainements": reentrainements, "deploiements": deploiements, "secondes_de_calcul": round(time.perf_counter() - t0, 1)}
    return r, resume


# ---------- Incidents injectés ----------
def incident(lot: pd.DataFrame, nature: str, rng: np.random.Generator) -> pd.DataFrame:
    lot = lot.copy()
    if nature == "baisse_des_prix_10pct":
        lot["prix_m2"] *= 0.90
    elif nature == "surfaces_en_dm2_sur_5pct":
        s = rng.random(len(lot)) < 0.05
        lot.loc[s, "surface"] *= 100
    elif nature == "coordonnees_inversees_sur_10pct":
        s = rng.random(len(lot)) < 0.10
        lot.loc[s, ["longitude", "latitude"]] = lot.loc[s, ["latitude", "longitude"]].to_numpy()
    elif nature == "afflux_de_maisons":
        lot = pd.concat([lot, lot[lot["type_local"] == "Maison"]], ignore_index=True)
    return lot


def tester_incidents(d: pd.DataFrame, debut: str = "2024-06") -> list[dict]:
    """Le champion de fin 2023 surveille 2024 ; l'incident commence en juin. Détection : premier mois en alerte."""
    rng = np.random.default_rng(0)
    base = fenetre(d, pd.Period("2023-12", "M"))
    champion, ref = entrainer(base), reference(base)
    mae_ref = float(np.mean(np.abs(champion.predict(base[NUM + CAT]) - base["prix_m2"]))) * 1.25
    res = []
    for nature in ["aucun", "baisse_des_prix_10pct", "surfaces_en_dm2_sur_5pct", "coordonnees_inversees_sur_10pct", "afflux_de_maisons"]:
        detection_qualite = detection_derive = None
        fausses_alertes, mae_avant, mae_pendant = 0, [], []
        for t in pd.period_range("2024-01", "2024-12", freq="M"):
            lot = d[d["mois_vente"] == t]
            actif = nature != "aucun" and t >= pd.Period(debut, "M")
            if actif:
                lot = incident(lot, nature, rng)
            q = controler(lot)
            valides = lot[q["valide"]]
            s = surveiller(valides, champion, ref, mae_ref)
            alerte = bool(s["alertes"]) or not q["lot_accepte"]
            (mae_pendant if actif else mae_avant).append(s["mae"])
            if alerte and not actif:
                fausses_alertes += 1
            if actif and not q["lot_accepte"] and detection_qualite is None:
                detection_qualite = str(t)
            if actif and s["alertes"] and detection_derive is None:
                detection_derive = str(t) + " : " + ", ".join(s["alertes"])
        res.append({"incident": nature, "debut": debut if nature != "aucun" else None, "detecte_par_controle_qualite": detection_qualite,
                    "detecte_par_surveillance": detection_derive, "fausses_alertes_avant_incident": fausses_alertes,
                    "mae_avant": float(np.mean(mae_avant)), "mae_pendant": float(np.mean(mae_pendant)) if mae_pendant else None})
    return res


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--delai", type=int, default=0, help="retard de connaissance des prix réels, en mois")
    a = p.parse_args()
    d = charger()
    OUT.mkdir(exist_ok=True)
    # second scénario : le marché baisse brutalement de 10 % en juin 2024 (prix réels × 0,9 ensuite)
    choc = d.copy()
    choc.loc[choc["mois_vente"] >= pd.Period("2024-06", "M"), "prix_m2"] *= 0.90
    series, resumes = [], []
    for scenario, donnees in (("marche_reel", d), ("choc_de_prix_juin_2024", choc)):
        for nom in ["statique", "annuel", "mensuel", "sur_alerte"]:
            r, s = politique(donnees, nom, a.delai)
            series.append(r.assign(scenario=scenario))
            resumes.append(s | {"scenario": scenario})
            print(scenario, s)
    pd.concat(series).round(4).to_csv(OUT / f"rejeu_delai_{a.delai}.csv", index=False)
    sortie = {"delai_mois": a.delai, "periode": [DEBUT, FIN], "politiques": resumes}
    if a.delai == 0:
        sortie["incidents"] = tester_incidents(d)
        print(json.dumps(sortie["incidents"], ensure_ascii=False, indent=1))
    (OUT / f"rejeu_delai_{a.delai}.json").write_text(json.dumps(sortie, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
