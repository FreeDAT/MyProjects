"""Tests de l'extraction (partitionnement) et du chargement idempotent dans l'entrepôt."""
import sys
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import extract, load  # noqa: E402


def releves(jour: str, conso: float) -> pd.DataFrame:
    t = pd.date_range(f"{jour} 00:00", periods=48, freq="30min", tz="Europe/Paris").tz_convert("UTC")
    df = pd.DataFrame({"date_heure": t.strftime("%Y-%m-%dT%H:%M:%S+00:00"), "consommation": conso})
    for c in extract.COLONNES[2:]:
        df[c] = 1000.0
    return df


def test_partitions_par_jour_local(tmp_path):
    df = pd.concat([releves("2026-03-01", 50000), releves("2026-03-02", 52000)])
    lignes = extract.ecrire_partitions(df, tmp_path)
    assert lignes == {"2026-03-01": 48, "2026-03-02": 48}
    assert (tmp_path / "date=2026-03-01" / "eco2mix.csv").exists()


def test_chargement_idempotent(tmp_path):
    landing, entrepot = tmp_path / "landing", tmp_path / "e.duckdb"
    extract.ecrire_partitions(pd.concat([releves("2026-03-01", 50000), releves("2026-03-02", 52000)]), landing)
    assert load.charger(landing, entrepot) == 96
    # On rejoue le 2 mars avec une donnée corrigée : pas de doublon, la nouvelle valeur remplace l'ancienne
    extract.ecrire_partitions(releves("2026-03-02", 53000), landing)
    assert load.charger(landing, entrepot) == 96
    con = duckdb.connect(str(entrepot))
    assert con.execute("SELECT DISTINCT consommation FROM raw.eco2mix WHERE jour_partition = '2026-03-02'").fetchall() == [(53000,)]
