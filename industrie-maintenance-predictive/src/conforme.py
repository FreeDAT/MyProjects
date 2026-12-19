"""Prédiction conforme : une borne basse garantie sur la durée de vie restante, et un entretien
par créneaux dont le risque de panne est fixé à l'avance.

Une prévision ponctuelle (« il reste 30 cycles ») ne dit pas si l'on peut parier dessus. La
prédiction conforme transforme les erreurs passées du modèle en une borne basse : « il reste
au moins L cycles, avec une probabilité d'au moins 1 − α ». Elle ne suppose rien sur la forme
des erreurs, seulement que les moteurs futurs ressemblent aux moteurs de calibration.

Les erreurs du modèle sont bien plus faibles près de la panne qu'en début de vie : un seul
quantile donnerait des bornes inutilement larges près de la fin. On calibre donc un quantile
par tranche de durée de vie prévue (conformité dite « de Mondrian »), ce qui garantit la
couverture dans chaque tranche.

Application : les entretiens ne se font pas à n'importe quel cycle, mais à des créneaux
espacés de S cycles. À chaque créneau, on entretient si la borne basse passe sous S, c'est-à-
dire si le moteur pourrait ne pas atteindre le créneau suivant.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TRANCHES = [0, 10, 20, 35, 55, 80, np.inf]


def tranche(pred: np.ndarray) -> np.ndarray:
    return np.digitize(pred, TRANCHES[1:-1])


def quantile_conforme(scores: np.ndarray, alpha: float) -> float:
    """Quantile corrigé pour un échantillon fini : rang ceil((n + 1)(1 − α))."""
    n = len(scores)
    if n == 0:
        return np.inf
    k = int(np.ceil((n + 1) * (1 - alpha)))
    return float(np.sort(scores)[min(k, n) - 1]) if k <= n else np.inf


def calibrer(pred: np.ndarray, vrai: np.ndarray, alpha: float) -> np.ndarray:
    """Marge à retrancher à la prévision, par tranche : quantile de (prévu − vrai)."""
    t = tranche(pred)
    return np.array([quantile_conforme((pred - vrai)[t == k], alpha) for k in range(len(TRANCHES) - 1)])


def borne_basse(pred: np.ndarray, marges: np.ndarray) -> np.ndarray:
    return np.maximum(pred - marges[tranche(pred)], 0.0)


def couverture(pred, vrai, marges) -> float:
    return float(np.mean(vrai >= borne_basse(pred, marges)))


def politique_creneaux(score: np.ndarray, moteur: np.ndarray, cycle: np.ndarray, vie: np.ndarray,
                       S: int, seuil: float) -> dict:
    """Entretien au premier créneau (cycles S, 2S, …) où le score passe sous le seuil ; panne si le
    moteur atteint sa fin de vie avant. score = borne basse (règle conforme) ou prévision (règle ponctuelle)."""
    df = pd.DataFrame({"m": moteur, "c": cycle, "s": score, "v": vie})
    vies = df.groupby("m").v.first()
    cren = df[(df.c % S == 0) & (df.c < df.v) & (df.s <= seuil)]
    declenche = cren.groupby("m").c.min().reindex(vies.index)
    panne = declenche.isna()
    cycles = np.where(panne, vies, declenche)
    return {"pannes": int(panne.sum()), "entretiens": int((~panne).sum()), "cycles": float(cycles.sum()),
            "moteurs": int(len(vies)), "taux_panne": float(panne.mean()),
            "vie_perdue_moyenne": float((vies - cycles)[~panne].mean()) if (~panne).any() else 0.0}


def etude(oof: np.ndarray, y: np.ndarray, moteur: np.ndarray, cycle: np.ndarray, vie: np.ndarray,
          pred_test: np.ndarray, vrai_test: np.ndarray, cout, graine: int = 0) -> dict:
    """Calibration sur la moitié des moteurs d'apprentissage, évaluation sur l'autre moitié
    (prévisions hors échantillon), puis contrôle sur les 707 moteurs du banc d'essai NASA."""
    rng = np.random.default_rng(graine)
    moteurs = np.unique(moteur)
    calib = set(rng.choice(moteurs, size=len(moteurs) // 2, replace=False))
    c = np.array([m in calib for m in moteur])
    e = ~c

    niveaux = [0.20, 0.10, 0.05, 0.02, 0.01]
    couv = []
    for a in niveaux:
        marges = calibrer(oof[c], y[c], a)
        marges_tout = calibrer(oof, y, a)
        couv.append({"alpha": a, "cible": 1 - a,
                     "evaluation": couverture(oof[e], y[e], marges),
                     "banc_nasa": couverture(pred_test, vrai_test, marges_tout),
                     "marge_pres_de_la_fin": float(marges[0]), "marge_debut_de_vie": float(marges[-1])})

    creneaux = []
    for S in (5, 10, 20):
        conformes = []
        for a in [0.30, 0.20, 0.10, 0.05, 0.02, 0.01, 0.005]:
            marges = calibrer(oof[c], y[c], a)
            r = politique_creneaux(borne_basse(oof[e], marges), moteur[e], cycle[e], vie[e], S, S)
            conformes.append({"alpha": a, **r, "cout_par_cycle": cout(r)})
        ponctuelles = [{"seuil": h, **(r := politique_creneaux(oof[e], moteur[e], cycle[e], vie[e], S, h)), "cout_par_cycle": cout(r)}
                       for h in range(S, S + 61, 2)]
        # règle ponctuelle réglée honnêtement : seuil choisi au moindre coût sur les moteurs de calibration
        h_calib = min(range(S, S + 61, 2), key=lambda h: cout(politique_creneaux(oof[c], moteur[c], cycle[c], vie[c], S, h)))
        reglee = politique_creneaux(oof[e], moteur[e], cycle[e], vie[e], S, h_calib)
        creneaux.append({"S": S, "conformes": conformes, "ponctuelles": ponctuelles,
                         "ponctuelle_reglee": {"seuil": h_calib, **reglee, "cout_par_cycle": cout(reglee)}})

    # exemple de bande pour la page : un moteur d'évaluation
    marges90 = calibrer(oof[c], y[c], 0.10)
    return {"couverture": couv, "creneaux": creneaux, "tranches": [t if np.isfinite(t) else None for t in TRANCHES],
            "marges_90": [float(x) for x in marges90], "moteurs_calibration": int(len(calib)),
            "moteurs_evaluation": int(len(moteurs) - len(calib))}
