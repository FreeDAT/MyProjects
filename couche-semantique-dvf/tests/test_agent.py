import json

import pytest

from agent import Agent, PlanificateurModele, PlanificateurRegles, normaliser
from evaluer import evaluer


def test_normalisation():
    assert normaliser("Saint-Étienne, Côte d'Azur ?") == "saint etienne cote d azur"
    assert normaliser("St Étienne") == "saint etienne"


def test_jeu_d_evaluation(con):
    r = evaluer(con)
    erreurs = [(d["question"], d["ecarts"]) for d in r["details"] if not d["correct"]]
    assert r["exactitude"] >= 0.95, erreurs
    assert r["refus_corrects"] == 1 and r["refus_a_tort"] == 0


def test_reponse_avec_sql_et_nombre_de_ventes(con):
    r = Agent(con).repondre("Prix au m² des appartements à Lyon en 2024 ?")
    assert "€/m²" in r.texte and "ventes" in r.texte and "median(prix_m2)" in r.sql
    assert r.requete["filtres"] == {"type_local": "Appartement", "annee": 2024, "ville": "Lyon"}


def test_nom_de_lieu_ne_declenche_pas_un_filtre(con):
    r = Agent(con).repondre("Prix au m² à Maisons-Laffitte en 2022")
    assert "type_local" not in r.requete["filtres"]


def test_mot_courant_pas_pris_pour_un_lieu(con):
    r = Agent(con).repondre("Quel département est le plus cher en 2024 ?")
    assert "departement" not in r.requete["filtres"]


def test_planificateur_modele_valide_et_retombe_sur_les_regles(con):
    agent = Agent(con)
    regles = agent.planificateur
    bon = PlanificateurModele(agent.couche, lambda p: json.dumps({"metriques": ["nombre_ventes"], "filtres": {"ville": "Nantes", "annee": 2023}}), regles)
    assert bon.planifier("x").requete.filtres == {"ville": "Nantes", "annee": 2023}
    # un modèle qui invente une métrique ou écrit du SQL est rejeté : le planificateur à règles prend le relais
    for sortie in ['{"metriques": ["loyer_moyen"]}', "SELECT * FROM fct_ventes_logements", "pas de json"]:
        plan = PlanificateurModele(agent.couche, lambda p, s=sortie: s, regles).planifier("Prix au m² à Lyon en 2024")
        assert plan.requete.metriques == ["prix_m2_median"] and any("rejetée" in n for n in plan.notes)
    refus = PlanificateurModele(agent.couche, lambda p: '{"refus": "hors catalogue"}', regles).planifier("loyer ?")
    assert refus.requete is None and refus.refus == "hors catalogue"
