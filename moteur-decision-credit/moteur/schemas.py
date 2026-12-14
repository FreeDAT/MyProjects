from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Demande(BaseModel):
    """Demande de crédit. Les variables catégorielles acceptent le code UCI (A11…) ou le libellé français."""
    reference_client: str | None = Field(None, max_length=100)
    compte: str
    duree_mois: int = Field(ge=1, le=120)
    historique: str
    objet: str
    montant: float = Field(gt=0, le=1_000_000)
    epargne: str
    anciennete_emploi: str
    taux_effort: int = Field(ge=1, le=4)
    autres_debiteurs: str
    anciennete_logement: int = Field(ge=1, le=4)
    patrimoine: str
    age: int = Field(ge=0, le=120)
    autres_credits: str
    logement: str
    nb_credits: int = Field(ge=0, le=10)
    emploi: str
    personnes_a_charge: int = Field(ge=0, le=10)

    model_config = {"json_schema_extra": {"example": {
        "reference_client": "C-0001", "compte": "pas de compte courant", "duree_mois": 24, "historique": "crédits en cours remboursés à temps",
        "objet": "voiture d'occasion", "montant": 4500, "epargne": "100 à 500 DM", "anciennete_emploi": "4 à 7 ans", "taux_effort": 2,
        "autres_debiteurs": "aucun", "anciennete_logement": 3, "patrimoine": "voiture ou autre", "age": 35, "autres_credits": "aucun",
        "logement": "propriétaire", "nb_credits": 1, "emploi": "qualifié ou fonctionnaire", "personnes_a_charge": 1}}}


class Reponse(BaseModel):
    id: str
    cree_le: str
    issue: Literal["accord", "etude", "refus"]
    score: float
    probabilite_defaut: float
    motifs: list[dict]
    regles: list[dict]
    contributions: list[dict]
    grille: dict
    politique: dict
    duree_ms: float


class RejeuReponse(BaseModel):
    decision_id: str
    identique: bool
    mode: Literal["memes_artefacts", "artefacts_actuels"]
    issue_origine: str
    issue_rejeu: str
    differences: list[str]
    resultat: dict


class SimulationDemande(BaseModel):
    politique_candidate: str = Field(description="Version d'une politique du dossier politiques/, par exemple politique-v2")
    depuis: str | None = None
    limite: int = Field(10_000, ge=1, le=100_000)
