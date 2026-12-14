import sys
from pathlib import Path

import duckdb
import pytest

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ICI))


@pytest.fixture(scope="session")
def base(tmp_path_factory):
    """Construit la base avec les vrais modèles dbt, sur des fichiers DVF synthétiques."""
    import os
    import subprocess

    import synthetique

    dossier = tmp_path_factory.mktemp("dvf")
    synthetique.ecrire(dossier)
    chemin = dossier / "dvf.duckdb"
    env = os.environ | {"DVF_DUCKDB": str(chemin), "DO_NOT_TRACK": "1"}
    # dbt dans un processus séparé : il garde sinon une connexion DuckDB ouverte en écriture
    res = subprocess.run(["dbt", "build", "--project-dir", str(ROOT / "dbt"), "--profiles-dir", str(ROOT / "dbt"),
                              "--target-path", str(dossier / "target"), "--log-path", str(dossier / "logs"),
                              "--vars", f'{{fichiers_dvf: "{dossier}/dvf-*.csv.gz"}}'],
                         env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stdout[-3000:]
    return chemin


@pytest.fixture()
def con(base):
    c = duckdb.connect(str(base), read_only=True)
    yield c
    c.close()
