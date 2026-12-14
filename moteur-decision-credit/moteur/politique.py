"""Politique de crédit : règles métier versionnées appliquées après le score.

Une politique est un fichier YAML lisible par un analyste risque :
- des règles bloquantes (refus) ou de mise en étude (examen par un conseiller), évaluées dans l'ordre ;
- des seuils de probabilité de défaut : accord, étude, refus.
Le moteur garde la trace de chaque règle déclenchée.
"""
from __future__ import annotations

import operator
from dataclasses import dataclass

from .scorecard import empreinte

OPERATEURS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "==": operator.eq, "!=": operator.ne,
              "dans": lambda a, b: a in b, "hors": lambda a, b: a not in b}
ISSUES = ("accord", "etude", "refus")
GRAVITE = {"accord": 0, "etude": 1, "refus": 2}


@dataclass
class RegleDeclenchee:
    code: str
    description: str
    issue: str


class Politique:
    def __init__(self, contenu: dict):
        self.contenu = contenu
        self.version = contenu["version"]
        self.empreinte = empreinte(contenu)
        self.regles = contenu.get("regles", [])
        self.seuils = contenu["seuils"]
        for r in self.regles:
            if r["issue"] not in ISSUES or r["operateur"] not in OPERATEURS:
                raise ValueError(f"Règle mal formée : {r.get('code')}")
        if not 0 < self.seuils["accord_si_pd_max"] <= self.seuils["etude_si_pd_max"] < 1:
            raise ValueError("Seuils incohérents")

    @staticmethod
    def _vrai(r: dict, demande: dict, pd_estimee: float) -> bool:
        valeur = pd_estimee if r["champ"] == "probabilite_defaut" else demande.get(r["champ"])
        return valeur is not None and OPERATEURS[r["operateur"]](valeur, r["valeur"])

    def appliquer(self, demande: dict, pd_estimee: float) -> tuple[str, list[RegleDeclenchee]]:
        declenchees = []
        for r in self.regles:
            if not (self._vrai(r, demande, pd_estimee) and ("seulement_si" not in r or self._vrai(r["seulement_si"], demande, pd_estimee))):
                continue
            declenchees.append(RegleDeclenchee(r["code"], r["description"], r["issue"]))
        if pd_estimee <= self.seuils["accord_si_pd_max"]:
            issue = "accord"
        elif pd_estimee <= self.seuils["etude_si_pd_max"]:
            issue = "etude"
            declenchees.append(RegleDeclenchee("SEUIL_ETUDE", f"Probabilité de défaut entre {self.seuils['accord_si_pd_max']:.0%} "
                                                              f"et {self.seuils['etude_si_pd_max']:.0%}", "etude"))
        else:
            issue = "refus"
            declenchees.append(RegleDeclenchee("SEUIL_REFUS", f"Probabilité de défaut au-delà de {self.seuils['etude_si_pd_max']:.0%}", "refus"))
        for r in declenchees:                                          # la règle la plus sévère l'emporte
            if GRAVITE[r.issue] > GRAVITE[issue]:
                issue = r.issue
        return issue, declenchees
