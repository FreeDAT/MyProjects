"""Tests du nettoyage, de l'ingénierie de variables et des modèles, sur un petit jeu DVF simulé."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pipeline import CAT, NUM, enrichir, modeles, nettoyer  # noqa: E402


def ligne(id_mut, type_local, surface=50, valeur=150_000, commune="Marseille 8e Arrondissement", nature="Vente"):
    return {"id_mutation": id_mut, "date_mutation": "2024-03-01", "nature_mutation": nature, "valeur_fonciere": valeur,
            "code_commune": "13208", "nom_commune": commune, "type_local": type_local, "surface_reelle_bati": surface,
            "nombre_pieces_principales": 2, "longitude": 5.38, "latitude": 43.26}


@pytest.fixture
def dvf():
    rng = np.random.default_rng(0)
    lignes = [ligne(f"m{i}", "Appartement", surface=rng.uniform(20, 120), valeur=rng.uniform(80_000, 600_000)) for i in range(200)]
    lignes += [
        ligne("cave", "Appartement"), ligne("cave", "Dépendance", surface=np.nan),     # appartement + cave : gardé
        ligne("lot", "Appartement"), ligne("lot", "Appartement"),                       # deux appartements : exclu
        ligne("maison", "Maison"),                                                       # maison : exclue
        ligne("aix", "Appartement", commune="Aix-en-Provence"),                          # hors Marseille : exclu
        ligne("echange", "Appartement", nature="Echange"),                               # pas une vente : exclu
        ligne("minuscule", "Appartement", surface=5),                                    # surface aberrante : exclue
    ]
    return pd.DataFrame(lignes)


def test_nettoyage_garde_les_bonnes_ventes(dvf):
    df, journal = nettoyer(dvf)
    ids = set(df["id_mutation"])
    assert "cave" in ids
    assert not ids & {"lot", "maison", "aix", "echange", "minuscule"}
    assert journal["lignes_brutes"] == len(dvf)
    assert (df["type_local"] == "Appartement").all()


def test_nettoyage_retire_les_prix_extremes(dvf):
    df, journal = nettoyer(dvf)
    bas, haut = journal["bornes_prix_m2"]
    assert df["prix_m2"].between(bas - 1, haut + 1).all()


def test_enrichir_calcule_les_variables(dvf):
    df = enrichir(nettoyer(dvf)[0])
    assert set(NUM + CAT) <= set(df.columns)
    assert (df["arrondissement"] == "8").all()
    # Le point (43.26, 5.38) est à environ 4 km du Vieux-Port
    assert df["km_vieux_port"].between(3.5, 4.5).all()
    assert not df[NUM].isna().any().any()


@pytest.mark.parametrize("nom", list(modeles()))
def test_chaque_modele_s_entraine_et_predit(dvf, nom):
    df = enrichir(nettoyer(dvf)[0])
    modele = modeles()[nom].fit(df[NUM + CAT], df["prix_m2"])
    pred = modele.predict(df[NUM + CAT])
    assert pred.shape == (len(df),) and np.isfinite(pred).all()
