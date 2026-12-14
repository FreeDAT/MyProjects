import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(scope="session")
def entraine(tmp_path_factory):
    """Grille apprise sur des demandes synthétiques au format UCI."""
    import entrainer
    import synthetique

    dossier = tmp_path_factory.mktemp("modele")
    (dossier / "german.data").write_text(synthetique.lignes())
    entrainer.DATA, entrainer.OUT, entrainer.ART = dossier, dossier, dossier
    entrainer.main()
    return dossier


@pytest.fixture()
def client(entraine, tmp_path):
    """API sur une base migrée par Alembic : PostgreSQL si BASE_URL_TEST est défini (CI), SQLite sinon."""
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text

    from moteur import api

    url = os.environ.get("BASE_URL_TEST") or f"sqlite:///{tmp_path / 'decisions.db'}"
    if url.startswith("postgresql"):
        with create_engine(url).begin() as c:
            c.execute(text("drop table if exists rejeux, decisions, artefacts, alembic_version cascade"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["url"] = url
    command.upgrade(cfg, "head")
    api.demarrer(url, entraine / "grille-v1.json", ROOT / "politiques" / "politique-v1.yml")
    with TestClient(api.app) as c:
        yield c
    api.etat.Session = None


@pytest.fixture()
def demande():
    return {"reference_client": "C-1", "compte": "pas de compte courant", "duree_mois": 24, "historique": "crédits en cours remboursés à temps",
            "objet": "voiture d'occasion", "montant": 4500, "epargne": "100 à 500 DM", "anciennete_emploi": "4 à 7 ans", "taux_effort": 2,
            "autres_debiteurs": "aucun", "anciennete_logement": 3, "patrimoine": "voiture ou autre", "age": 35, "autres_credits": "aucun",
            "logement": "propriétaire", "nb_credits": 1, "emploi": "qualifié ou fonctionnaire", "personnes_a_charge": 1}


DEC = {"X-Cle-API": "cle-decision-locale"}
AUD = {"X-Cle-API": "cle-audit-locale"}
