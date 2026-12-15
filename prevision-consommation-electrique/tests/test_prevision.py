"""Tests du calendrier, des variables explicatives et du backtest, sur une série simulée."""
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import prevision  # noqa: E402


@pytest.mark.parametrize("annee,attendu", [(2024, date(2024, 3, 31)), (2025, date(2025, 4, 20)), (2026, date(2026, 4, 5))])
def test_paques(annee, attendu):
    assert prevision.paques(annee) == attendu


def test_jours_feries_2025():
    f = prevision.jours_feries([2025])
    assert len(f) == 11
    assert {date(2025, 4, 21), date(2025, 5, 29), date(2025, 6, 9), date(2025, 7, 14)} <= f   # lundi de Pâques, Ascension, Pentecôte


@pytest.fixture
def serie():
    t = pd.date_range("2019-01-01", "2022-12-31 23:00", freq="h", tz="Europe/Paris")
    jour = t.dayofyear.to_numpy()
    rng = np.random.default_rng(0)
    temp_jour = pd.Series(12 - 9 * np.cos(2 * np.pi * jour / 365.25) + rng.normal(0, 2, len(t)), index=t).resample("D").mean()
    temperature = temp_jour.reindex(t.normalize()).to_numpy()
    conso = 50_000 + 2_000 * np.clip(15 - temperature, 0, None) + 6_000 * np.sin(np.pi * t.hour.to_numpy() / 24) - 4_000 * (t.dayofweek.to_numpy() >= 5)
    return pd.DataFrame({"consommation": conso + rng.normal(0, 500, len(t)), "prevision_j1": conso,
                         "temperature": temperature}, index=t)


def test_variables_sans_fuite_de_donnees(serie):
    X = prevision.variables(serie)
    # La consommation de l'heure prévue n'est jamais utilisée : seulement 48 h et 7 jours avant
    assert X["conso_48h"].iloc[48] == serie["consommation"].iloc[0]
    assert X["conso_7j"].iloc[168] == serie["consommation"].iloc[0]
    assert X.loc["2022-07-14", "ferie"].eq(1).all()
    assert (X["degres_chauffage"] >= 0).all()


def test_backtest_entraine_sur_le_passe_uniquement(serie):
    r = prevision.backtest(serie, [2022])
    assert r.index.year.unique().tolist() == [2022]
    met = prevision.metriques(r)
    assert met.loc["Modèle Gradient Boosting", "MAPE"] < 0.03                     # le signal simulé est appris
    assert met.loc["Modèle Gradient Boosting", "MAPE"] < met.loc["Naïve (même heure, 7 jours avant)", "MAPE"]


def test_thermosensibilite(serie):
    t = prevision.thermosensibilite(serie)
    assert t["MW_par_degre"] == pytest.approx(2_000, rel=0.15)
