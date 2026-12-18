"""Valeur acquise (Earned Value Management) : où en est le projet, en délais et en coûts.

PV (valeur planifiée) : budget du travail prévu à date.
EV (valeur acquise)   : budget du travail réellement fait à date (avancement x budget total).
AC (coût réel)        : ce qui a été dépensé à date.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ValeurAcquise:
    bac: float          # budget à l'achèvement (budget total de référence)
    pv: float
    ev: float
    ac: float
    duree_prevue: float  # en mois

    @property
    def spi(self) -> float:
        """Indice de performance des délais : < 1 = en retard."""
        return self.ev / self.pv

    @property
    def cpi(self) -> float:
        """Indice de performance des coûts : < 1 = chaque euro produit moins d'un euro de travail."""
        return self.ev / self.ac

    @property
    def ecart_delai(self) -> float:
        return self.ev - self.pv

    @property
    def ecart_cout(self) -> float:
        return self.ev - self.ac

    @property
    def eac(self) -> float:
        """Estimation à l'achèvement si la performance des coûts se maintient."""
        return self.bac / self.cpi

    @property
    def vac(self) -> float:
        """Écart à l'achèvement : budget - estimation à l'achèvement (négatif = dépassement)."""
        return self.bac - self.eac

    @property
    def duree_estimee(self) -> float:
        """Durée estimée si la performance des délais se maintient (approximation classique)."""
        return self.duree_prevue / self.spi

    @property
    def tcpi(self) -> float:
        """Performance des coûts nécessaire sur le reste à faire pour tenir le budget."""
        return (self.bac - self.ev) / (self.bac - self.ac)


def depuis_avancement(bac: float, avancement_prevu: float, avancement_reel: float, depense: float,
                      duree_prevue: float) -> ValeurAcquise:
    """Construit les indicateurs à partir de pourcentages d'avancement (0 à 1)."""
    return ValeurAcquise(bac=bac, pv=avancement_prevu * bac, ev=avancement_reel * bac, ac=depense,
                         duree_prevue=duree_prevue)
