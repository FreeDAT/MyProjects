import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("PSEUDO_CLE", "cle-de-test")


@pytest.fixture(scope="session")
def spark():
    """Spark simple pour les transformations ; Delta est testé à part (tests marqués delta)."""
    from pricing.spark import session
    s = session("tests", delta=os.environ.get("TESTS_DELTA") == "1")
    yield s
    s.stop()
