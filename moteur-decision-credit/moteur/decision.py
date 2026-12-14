"""Calcul d'une décision : fonction pure de (demande, grille, politique).

Aucune dépendance à l'heure, au hasard ou à la base : rejouer une décision avec les mêmes
artefacts redonne exactement le même résultat, ce que vérifie l'endpoint de rejeu.
"""
from __future__ import annotations

from .politique import Politique
from .scorecard import Grille
from .variables import CATEGORIES


def normaliser(demande: dict) -> dict:
    """Modalités en codes (les libellés français sont acceptés), nombres en float."""
    d = dict(demande)
    for var, mods in CATEGORIES.items():
        v = d.get(var)
        if v not in mods:
            code = next((c for c, lib in mods.items() if lib == v), None)
            if code is None:
                raise ValueError(f"Modalité inconnue pour {var} : {v!r}")
            d[var] = code
    return d


def decider(demande: dict, grille: Grille, politique: Politique) -> dict:
    d = normaliser(demande)
    score, pd_estimee, contribs = grille.evaluer(d)
    issue, regles = politique.appliquer(d, pd_estimee)
    return {
        "issue": issue,
        "score": round(score, 2),
        "probabilite_defaut": round(pd_estimee, 6),
        "motifs": Grille.motifs(contribs),
        "contributions": [{"variable": c.variable, "libelle": c.libelle, "classe": c.classe, "points": round(c.points, 2)} for c in contribs],
        "regles": [r.__dict__ for r in regles],
        "grille": {"version": grille.version, "empreinte": grille.empreinte},
        "politique": {"version": politique.version, "empreinte": politique.empreinte},
    }
