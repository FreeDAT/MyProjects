"""Collecte du verre à Paris : tournées à jours fixes, fréquences adaptées ou collecte à la demande ?

Huit semaines sont simulées jour par jour, avec le même verre déposé pour les trois stratégies :
- A, jours fixes : Paris découpé en 6 secteurs, chaque secteur collecté un jour par semaine
- B, fréquences adaptées : chaque point a sa propre fréquence, calculée sur son remplissage moyen
- C, à la demande : des capteurs de remplissage déclenchent la collecte des points pleins aux trois quarts
  ou qui le seront avant la prochaine tournée

Chaque jour, les points à vider sont répartis en tournées par un solveur de tournées de véhicules avec
capacité (Google OR-Tools, recherche locale guidée), sur les vrais temps de trajet routiers.

Hypothèses (paramétrables) : colonne pleine à 1 200 kg (4 m³ de verre), camion de 10 tonnes, 4 minutes de
vidage par point, collecte du lundi au samedi, plus de dépôts le week-end.

Usage : python src/simulation.py
"""
from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from sklearn.cluster import KMeans

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
CAPACITE_POINT, CAPACITE_CAMION = 1200.0, 10000.0
VIDAGE_S = 240
SEUIL_DEMANDE = 0.75
JOURS = 56
SECTEURS = 6
FACTEUR_JOUR = np.array([0.9, 0.9, 0.9, 0.9, 0.95, 1.2, 1.25])      # lundi → dimanche, moyenne 1
FACTEUR_JOUR = FACTEUR_JOUR / FACTEUR_JOUR.mean()


# ---------- Tournées ----------
def tournees(duree: np.ndarray, noeuds: list[int], demandes: list[float], limite_s: int = 3) -> tuple[list[list[int]], float]:
    """Problème de tournées avec capacité. noeuds : indices dans la matrice (0 = dépôt, ajouté ici).
    Retourne les tournées (indices de la matrice) et la durée totale en secondes (trajets + vidages)."""
    if not noeuds:
        return [], 0.0
    tous = [0] + list(noeuds)
    dem = [0] + [int(round(d)) for d in demandes]
    sous = duree[np.ix_(tous, tous)]
    cout = np.rint(sous + np.r_[0, np.full(len(noeuds), VIDAGE_S)][None, :]).astype(np.int64)   # vidage compté à l'arrivée
    # nombre de camions disponibles : assez pour qu'un remplissage glouton tienne toujours (chaque camion peut perdre
    # au plus une colonne de place) ; un camion inutilisé ne coûte rien
    nv = math.ceil(sum(dem) / (CAPACITE_CAMION - max(dem))) + 1
    for essai in range(3):
        routes_cout = _resoudre(cout, dem, tous, nv + 2 * essai, limite_s * (1 + essai))
        if routes_cout is not None:
            return routes_cout
    raise RuntimeError("pas de solution")


def _resoudre(cout: np.ndarray, dem: list[int], tous: list[int], nv: int, limite_s: int) -> tuple[list[list[int]], float] | None:
    gestion = pywrapcp.RoutingIndexManager(len(tous), nv, 0)
    modele = pywrapcp.RoutingModel(gestion)
    rappel = modele.RegisterTransitCallback(lambda i, j: int(cout[gestion.IndexToNode(i), gestion.IndexToNode(j)]))
    modele.SetArcCostEvaluatorOfAllVehicles(rappel)
    rappel_dem = modele.RegisterUnaryTransitCallback(lambda i: dem[gestion.IndexToNode(i)])
    modele.AddDimensionWithVehicleCapacity(rappel_dem, 0, [int(CAPACITE_CAMION)] * nv, True, "charge")
    p = pywrapcp.DefaultRoutingSearchParameters()
    p.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    p.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    p.time_limit.seconds = limite_s
    sol = modele.SolveWithParameters(p)
    if sol is None:
        return None
    routes = []
    for v in range(nv):
        i, r = modele.Start(v), []
        while not modele.IsEnd(i):
            n = gestion.IndexToNode(i)
            if n:
                r.append(tous[n])
            i = sol.Value(modele.NextVar(i))
        if r:
            routes.append(r)
    return routes, float(sol.ObjectiveValue())


def distance_tournees(dist: np.ndarray, routes: list[list[int]]) -> float:
    return float(sum(dist[0, r[0]] + sum(dist[a, b] for a, b in zip(r, r[1:])) + dist[r[-1], 0] for r in routes))


# ---------- Stratégies ----------
def secteurs(p: pd.DataFrame, k: int = SECTEURS, seed: int = 0) -> np.ndarray:
    return KMeans(k, n_init=10, random_state=seed).fit_predict(p[["lon", "lat"]].to_numpy() * [math.cos(math.radians(48.86)), 1])


def frequences(taux: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Intervalle (en jours ouvrés) entre deux passages pour remplir à 80 % en moyenne, et décalages équilibrant la charge."""
    par_jour_ouvre = taux * 7 / 6
    intervalle = np.clip(np.floor(0.8 * CAPACITE_POINT / np.maximum(par_jour_ouvre, 1e-6)), 1, 24).astype(int)
    charge = np.zeros(24)
    decalage = np.zeros(len(taux), int)
    for i in np.argsort(-par_jour_ouvre):
        d = intervalle[i]
        cout = [charge[o::d].sum() for o in range(d)]
        decalage[i] = int(np.argmin(cout))
        charge[decalage[i]::d] += 1
    return intervalle, decalage


def simuler(p: pd.DataFrame, duree: np.ndarray, dist: np.ndarray, strategie: str, depots: np.ndarray, remplissage0: np.ndarray,
            limite_s: int = 3) -> tuple[pd.DataFrame, list]:
    n = len(p)
    taux = p["kg_par_jour"].to_numpy()
    plein = remplissage0.copy()
    sect = secteurs(p) if strategie == "A" else None
    intervalle, decalage = frequences(taux) if strategie == "B" else (None, None)
    jours, ouvre, routes_exemple = [], 0, []
    for t in range(JOURS):
        jour_sem = t % 7
        plein += depots[t]
        deborde = np.maximum(plein - CAPACITE_POINT, 0)
        plein = np.minimum(plein, CAPACITE_POINT)
        ligne = {"jour": t, "strategie": strategie, "debordement_kg": float(deborde.sum()), "points_pleins": int((plein >= CAPACITE_POINT).sum())}
        if jour_sem < 6:                                            # dimanche : pas de collecte
            if strategie == "A":
                choisis = np.nonzero(sect == jour_sem)[0]
            elif strategie == "B":
                choisis = np.nonzero((ouvre - decalage) % intervalle == 0)[0]
            else:
                prochain = 2 if jour_sem == 5 else 1                # le samedi, la prochaine collecte est lundi
                prevu = plein + taux * FACTEUR_JOUR[(jour_sem + 1) % 7] * prochain
                choisis = np.nonzero((plein >= SEUIL_DEMANDE * CAPACITE_POINT) | (prevu >= 0.95 * CAPACITE_POINT))[0]
            t0 = time.perf_counter()
            routes, cout = tournees(duree, [i + 1 for i in choisis], list(plein[choisis]), limite_s)
            ligne |= {"points_vides": int(len(choisis)), "tournees": len(routes), "heures": cout / 3600,
                      "km": distance_tournees(dist, routes) / 1000, "kg_collectes": float(plein[choisis].sum()),
                      "remplissage_moyen_au_vidage": float(plein[choisis].mean() / CAPACITE_POINT) if len(choisis) else None,
                      "secondes_solveur": round(time.perf_counter() - t0, 1)}
            if t == JOURS - 2 - (JOURS - 2) % 7:                    # un lundi en fin de période, pour la carte
                routes_exemple = [[int(i) - 1 for i in r] for r in routes]
            plein[choisis] = 0
            ouvre += 1
        jours.append(ligne)
    return pd.DataFrame(jours), routes_exemple


def scenario_depots(p: pd.DataFrame, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Verre déposé chaque jour à chaque point : moyenne × effet du jour × aléa (loi gamma, coefficient de variation 50 %)."""
    rng = np.random.default_rng(seed)
    taux = p["kg_par_jour"].to_numpy()
    alea = rng.gamma(4, 0.25, size=(JOURS, len(p)))
    depots = taux[None, :] * FACTEUR_JOUR[np.arange(JOURS) % 7][:, None] * alea
    return depots, rng.uniform(0, 0.5, len(p)) * CAPACITE_POINT


def resume(j: pd.DataFrame, depose_kg: float | None = None) -> dict:
    o = j.dropna(subset=["km"])
    semaines = j["jour"].nunique() / 7
    return {"km_par_semaine": float(o["km"].sum() / semaines), "heures_par_semaine": float(o["heures"].sum() / semaines),
            "vidages_par_semaine": float(o["points_vides"].sum() / semaines), "tournees_par_semaine": float(o["tournees"].sum() / semaines),
            "remplissage_moyen_au_vidage": float(np.average(o["remplissage_moyen_au_vidage"].fillna(0), weights=o["points_vides"].clip(lower=1))),
            "verre_deborde_kg_par_semaine": float(j["debordement_kg"].sum() / semaines),
            "points_jours_pleins_par_semaine": float(j["points_pleins"].sum() / semaines)} | (
        {"part_du_verre_qui_deborde": float(j["debordement_kg"].sum() / depose_kg)} if depose_kg else {})


def main() -> None:
    OUT.mkdir(exist_ok=True); DOCS.mkdir(exist_ok=True)
    p = pd.read_csv(DATA / "points.csv")
    m = np.load(DATA / "matrice.npz")
    duree, dist = np.nan_to_num(m["duree"], nan=3600), np.nan_to_num(m["distance"], nan=50000)
    depots, init = scenario_depots(p)
    res, series, exemple = {}, [], {}
    noms = {"A": "Jours fixes par secteur", "B": "Fréquence adaptée à chaque point", "C": "À la demande (capteurs)"}
    for s in "ABC":
        j, routes = simuler(p, duree, dist, s, depots, init)
        res[s] = {"nom": noms[s]} | resume(j, float(depots.sum()))
        series.append(j)
        exemple[s] = routes
        print(s, json.dumps(res[s], ensure_ascii=False))
    # Comparaison principale : capteurs (C) contre fréquences adaptées (B), deux stratégies au service comparable.
    # Le passage hebdomadaire (A) laisse déborder trop de verre pour servir de référence de coût.
    b, c = res["B"], res["C"]
    res["C_vs_B"] = {k: 1 - c[k] / b[k] for k in ("km_par_semaine", "heures_par_semaine", "vidages_par_semaine", "verre_deborde_kg_par_semaine")}
    params = json.loads((DATA / "parametres.json").read_text())
    sortie = {"parametres": params | {"capacite_point_kg": CAPACITE_POINT, "capacite_camion_kg": CAPACITE_CAMION,
                                       "vidage_minutes": VIDAGE_S / 60, "seuil_capteur": SEUIL_DEMANDE, "jours_simules": JOURS},
              "strategies": res}
    pd.concat(series).round(3).to_csv(OUT / "simulation_journaliere.csv", index=False)
    (OUT / "resultats.json").write_text(json.dumps(sortie, ensure_ascii=False, indent=2))
    texte = json.dumps({"resultats": sortie, "points": p[["lon", "lat", "type", "habitants", "kg_par_jour"]].round(5).values.tolist(),
                        "tournees_exemple": exemple, "journalier": pd.concat(series).round(2).to_dict("list")},
                       ensure_ascii=False, separators=(",", ":"))
    (DOCS / "donnees.json").write_text(re.sub(r"\b(NaN|-?Infinity)\b", "null", texte))      # JSON strict pour le navigateur


if __name__ == "__main__":
    main()
