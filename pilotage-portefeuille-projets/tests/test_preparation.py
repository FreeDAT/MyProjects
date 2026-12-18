"""Tests de la préparation des données : formats de date, de coût, phases, référentiel."""
import pandas as pd
import pytest
import yaml
from pathlib import Path

from pipeline.preparer import date_debut, nombre, normaliser_nom, phase

RACINE = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("brut,attendu", [("janvier 20", "2020-01"), ("septembre 2014", "2014-09"), ("février 15", "2015-02"),
                                          ("01/12/2014", "2014-12"), ("2016-01-01", "2016-01"),
                                          (pd.Timestamp("2018-03-17"), "2018-03"), (None, None), (pd.NaT, None)])
def test_date_debut(brut, attendu):
    d = date_debut(brut)
    assert (d.strftime("%Y-%m") if d is not None else None) == attendu


@pytest.mark.parametrize("brut,attendu", [(12, 12.0), ("9,66", 9.66), ("151,4", 151.4), ("En cadrage", None), (None, None)])
def test_nombre(brut, attendu):
    assert nombre(brut) == attendu


def test_normalisation_des_noms():
    assert normaliser_nom("Mistr@l") == "mistr l"
    assert normaliser_nom("SI-Samu  (étape \"Construction & Pilote\")") == "si samu etape construction pilote"


def test_phases():
    assert phase("Déploiement / Bilan intermédiaire") == "Déploiement / Bilan"
    assert phase("Conception / Réalisation") == "Conception / Réalisation"
    assert phase("Les éléments chiffrés des projets en cours d’appel d’offres ...") == "Non publié (révision ou appel d'offres)"


def test_referentiel_sans_chaine_ni_cycle():
    ref = yaml.safe_load((RACINE / "referentiel" / "alias_projets.yml").read_text(encoding="utf-8"))
    alias = ref["alias"]
    # une cible n'est jamais elle-même un alias : un seul saut suffit
    assert not set(alias.values()) & set(alias)
    assert set(ref["perimetre"]) <= set(alias.values()) | {k for k in ref["perimetre"]}
