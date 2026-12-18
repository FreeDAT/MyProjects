"""Tests de la boîte à outils PMO : météo, valeur acquise, chemin critique."""
import math
from pathlib import Path

import pandas as pd
import pytest

from pmo import meteo
from pmo.planning import Tache, chemin_critique, lire_gan
from pmo.valeur_acquise import depuis_avancement

RACINE = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("derive,attendu", [(-0.1, "vert"), (0.05, "vert"), (0.051, "orange"), (0.2, "orange"),
                                            (0.21, "rouge"), (None, "gris"), (math.nan, "gris")])
def test_meteo_cout(derive, attendu):
    assert meteo.meteo_cout(derive) == attendu


@pytest.mark.parametrize("mois,attendu", [(-2, "vert"), (3, "vert"), (6, "orange"), (12, "orange"), (13, "rouge"), (None, "gris")])
def test_meteo_delai(mois, attendu):
    assert meteo.meteo_delai(mois) == attendu


def test_meteo_globale_prend_le_plus_degrade():
    assert meteo.meteo_globale("vert", "rouge") == "rouge"
    assert meteo.meteo_globale("gris", "orange") == "orange"
    assert meteo.meteo_globale("gris", "gris") == "gris"


def test_valeur_acquise_cas_de_l_etude():
    # Projet de 2 M€ sur 12 mois ; à 6 mois : 50 % prévu, 40 % réalisé, 1,1 M€ dépensés
    va = depuis_avancement(2.0, 0.5, 0.4, 1.1, 12)
    assert va.pv == pytest.approx(1.0) and va.ev == pytest.approx(0.8)
    assert va.spi == pytest.approx(0.8)
    assert va.cpi == pytest.approx(0.8 / 1.1)
    assert va.eac == pytest.approx(2.75)
    assert va.vac == pytest.approx(-0.75)
    assert va.duree_estimee == pytest.approx(15)
    assert va.tcpi == pytest.approx(1.2 / 0.9)


def test_chemin_critique_simple():
    # A(3) -> B(2) -> D(4) ; A -> C(1) -> D : C a 1 jour de marge
    t = {"A": Tache("A", "A", 3, liens=[("B", 2, 0), ("C", 2, 0)]),
         "B": Tache("B", "B", 2, liens=[("D", 2, 0)]),
         "C": Tache("C", "C", 1, liens=[("D", 2, 0)]),
         "D": Tache("D", "D", 4)}
    cp = chemin_critique(t).set_index("id")
    assert cp.loc["D", "fin_tot"] == 9
    assert list(cp.index[cp["critique"]]) == ["A", "B", "D"]
    assert cp.loc["C", "marge"] == 1


def test_lien_debut_debut_avec_decalage():
    t = {"A": Tache("A", "A", 10, liens=[("B", 1, 4)]), "B": Tache("B", "B", 3)}
    cp = chemin_critique(t).set_index("id")
    assert cp.loc["B", "debut_tot"] == 4
    assert cp.loc["B", "marge"] == 3


def test_boucle_detectee():
    t = {"A": Tache("A", "A", 1, liens=[("B", 2, 0)]), "B": Tache("B", "B", 1, liens=[("A", 2, 0)])}
    with pytest.raises(ValueError):
        chemin_critique(t)


def test_planning_ganttproject_exemple():
    t = lire_gan(RACINE / "exemple" / "planning_deploiement_logiciel.gan")
    cp = chemin_critique(t)
    assert cp["fin_tot"].max() == 83
    assert "Recette fonctionnelle et tests utilisateurs" in set(cp.loc[cp["critique"], "tache"])
    assert "Formation des agents" not in set(cp.loc[cp["critique"], "tache"])


def test_classeur_excel_en_formules(tmp_path):
    import json
    from openpyxl import load_workbook
    from pmo.excel import construire
    projets = pd.DataFrame([
        {"nom": "A", "ministere": "M", "phase": "Déploiement", "en_cours": True, "cout_reference": 10.0, "cout_actuel": 13.0,
         "derive_cout": 0.3, "fin_reference": "2025-01", "fin_actuelle": "2026-06", "changement_perimetre": False, "rupture_serie": False},
        {"nom": "B", "ministere": "M", "phase": "Cadrage", "en_cours": True, "cout_reference": 20.0, "cout_actuel": 20.0,
         "derive_cout": 0.0, "fin_reference": "2027-01", "fin_actuelle": "2027-01", "changement_perimetre": False, "rupture_serie": False},
        {"nom": "C", "ministere": "M", "phase": "Terminé", "en_cours": False, "cout_reference": 5.0, "cout_actuel": 5.0,
         "derive_cout": 0.0, "fin_reference": None, "fin_actuelle": None, "changement_perimetre": False, "rupture_serie": False},
    ])
    revue = {"edition_precedente": "2025-06", "edition": "2025-12", "variations_cout": [], "glissements": []}
    f = construire(projets, revue, "2025-12", tmp_path / "t.xlsx")
    wb = load_workbook(f)
    assert wb.sheetnames == ["Synthèse", "Paramètres", "Projets", "Revue"]
    p = wb["Projets"]
    assert p.max_row == 3  # projets en cours seulement
    assert str(p["L2"].value).startswith("=IF(")  # météo calculée en formule
    assert "SeuilCoutRouge" in p["J2"].value
    assert "Projets" in p.tables
