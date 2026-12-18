"""Contrôles sur les données réelles, quand le panel a été construit (workflow)."""
from pathlib import Path

import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parents[1]
PANEL = RACINE / "data" / "panel.parquet"
pytestmark = pytest.mark.skipif(not PANEL.exists(), reason="panel non construit")


def test_un_projet_par_edition():
    p = pd.read_parquet(PANEL)
    assert not p.duplicated(["projet", "edition"]).any()


def test_toutes_les_editions_lues():
    p = pd.read_parquet(PANEL)
    assert p["edition"].nunique() >= 22
    assert p.groupby("edition").size().min() >= 40


def test_couts_plausibles():
    p = pd.read_parquet(PANEL)
    c = p["cout_meur"].dropna()
    assert (c >= 0).all() and c.max() < 2000  # en millions d'euros


def test_fin_apres_debut():
    p = pd.read_parquet(PANEL).dropna(subset=["debut", "fin_prevue"])
    assert (p["fin_prevue"] > p["debut"]).all()
