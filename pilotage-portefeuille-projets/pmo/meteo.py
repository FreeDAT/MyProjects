"""Météo projet : statut vert, orange ou rouge sur les coûts et les délais, et statut global.

Seuils usuels d'un PMO, à paramétrer selon la tolérance du commanditaire :
coût  : vert jusqu'à +5 %, orange jusqu'à +20 %, rouge au-delà ;
délai : vert jusqu'à 3 mois de glissement, orange jusqu'à 12 mois, rouge au-delà.
Une économie ou une avance restent vertes. Une donnée manquante donne « gris » : on ne devine pas.
"""
from __future__ import annotations

import math

VERT, ORANGE, ROUGE, GRIS = "vert", "orange", "rouge", "gris"
ORDRE = {GRIS: -1, VERT: 0, ORANGE: 1, ROUGE: 2}

SEUILS_COUT = (0.05, 0.20)
SEUILS_DELAI_MOIS = (3.0, 12.0)


def _absent(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def meteo_cout(derive: float | None, seuils: tuple[float, float] = SEUILS_COUT) -> str:
    """derive = coût estimé actuel / coût de référence - 1."""
    if _absent(derive):
        return GRIS
    if derive <= seuils[0]:
        return VERT
    return ORANGE if derive <= seuils[1] else ROUGE


def meteo_delai(glissement_mois: float | None, seuils: tuple[float, float] = SEUILS_DELAI_MOIS) -> str:
    """glissement_mois = fin prévue actuelle - fin prévue de référence, en mois."""
    if _absent(glissement_mois):
        return GRIS
    if glissement_mois <= seuils[0]:
        return VERT
    return ORANGE if glissement_mois <= seuils[1] else ROUGE


def meteo_globale(*statuts: str) -> str:
    """Le statut global est le plus dégradé des statuts connus ; gris si aucun n'est connu."""
    connus = [s for s in statuts if s != GRIS]
    return max(connus, key=ORDRE.get) if connus else GRIS
