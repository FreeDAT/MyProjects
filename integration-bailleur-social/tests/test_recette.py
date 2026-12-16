"""Recette sur la base chargée : exécutée dans le workflow, après le chargement de SQL Server."""
import os

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("MSSQL_PASSWORD"), reason="base SQL Server non disponible")


def test_cahier_de_recette_conforme():
    from pipeline import db, recette
    ecarts = [r for r in recette.controles(db.connecter()) if not r["ok"]]
    assert not ecarts, ecarts
