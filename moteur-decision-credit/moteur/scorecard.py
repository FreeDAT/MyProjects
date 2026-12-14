"""Grille de score (scorecard) : chaque modalité de chaque variable rapporte des points.

Le modèle est une régression logistique sur les poids de l'évidence (WoE) des classes de chaque
variable, convertie en points (600 points pour une cote de 50 bons pour 1 mauvais, 20 points pour
doubler la cote). Une grille est explicable par construction : le score est la somme des points
affichés, et les motifs de la décision sont les variables qui retirent le plus de points par rapport
au meilleur cas.

Une grille est un artefact JSON figé, identifié par l'empreinte SHA-256 de son contenu.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass

from .variables import CATEGORIES, LIBELLES


def empreinte(contenu: dict) -> str:
    return hashlib.sha256(json.dumps(contenu, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass
class Contribution:
    variable: str
    libelle: str
    valeur: object
    classe: str
    points: float
    points_max: float

    @property
    def manque(self) -> float:
        return self.points_max - self.points


class Grille:
    def __init__(self, contenu: dict):
        self.contenu = contenu
        self.version = contenu["version"]
        self.empreinte = empreinte(contenu)
        self.variables = contenu["variables"]
        self.facteur, self.decalage = contenu["echelle"]["facteur"], contenu["echelle"]["decalage"]

    def classe(self, variable: str, valeur) -> dict:
        v = self.variables[variable]
        if v["type"] == "categorie":
            code = valeur if valeur in CATEGORIES[variable] else next(
                (c for c, lib in CATEGORIES[variable].items() if lib == valeur), None)
            if code is None:
                raise ValueError(f"Modalité inconnue pour {variable} : {valeur}")
            return next(c for c in v["classes"] if code in c["modalites"])
        x = float(valeur)
        return next(c for c in v["classes"] if (c["min"] is None or x >= c["min"]) and (c["max"] is None or x < c["max"]))

    def evaluer(self, demande: dict) -> tuple[float, float, list[Contribution]]:
        contribs = []
        for var, v in self.variables.items():
            c = self.classe(var, demande[var])
            contribs.append(Contribution(var, LIBELLES[var], demande[var], c["libelle"], c["points"],
                                         max(k["points"] for k in v["classes"])))
        score = sum(c.points for c in contribs)
        return score, self.probabilite_defaut(score), contribs

    def probabilite_defaut(self, score: float) -> float:
        """Inverse de l'échelle : score = décalage + facteur × ln(cote bons/mauvais)."""
        cote = math.exp((score - self.decalage) / self.facteur)
        return 1 / (1 + cote)

    @staticmethod
    def motifs(contribs: list[Contribution], n: int = 4) -> list[dict]:
        """Variables qui coûtent le plus de points par rapport à leur meilleure modalité (codes motifs)."""
        tries = sorted((c for c in contribs if c.manque > 0.5), key=lambda c: -c.manque)[:n]
        return [{"variable": c.variable, "libelle": c.libelle, "classe": c.classe, "points_perdus": round(c.manque, 1)} for c in tries]
