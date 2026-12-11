"""Test de bout en bout de l'export BI sur un mini-entrepôt construit à la main."""
import json
import sys
from pathlib import Path

import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import exporter  # noqa: E402


@pytest.fixture
def entrepot(tmp_path, monkeypatch):
    db = tmp_path / "t.duckdb"
    con = duckdb.connect(str(db))
    con.execute("""create table dim_territoire as select * from (values
        ('COM-13001', 'COM', 'Commune', '13001', 'Aix-en-Provence', '13', 5.45, 43.53),
        ('COM-13055', 'COM', 'Commune', '13055', 'Marseille', '13', 5.37, 43.30),
        ('DEP-13', 'DEP', 'Département', '13', null, '13', null, null),
        ('FRANCE-1', 'FRANCE', 'France', '1', null, null, null, null))
        t(id_territoire, niveau, libelle_niveau, code_territoire, nom, departement, lon, lat)""")
    con.execute("create table dim_indicateur as select 'POP' code_indicateur, 'Population' libelle, 'Population' theme")
    lignes = [("COM-13001", "POP", 2023, 147000), ("COM-13001", "POP", 2017, 143000), ("COM-13055", "POP", 2023, 877000),
              ("COM-13055", "POP", 2017, 863000), ("DEP-13", "POP", 2023, 2072000), ("DEP-13", "SUP", 2023, 5087),
              ("DEP-13", "MED_SL", 2023, 22800), ("DEP-13", "PR_MD60", 2023, 18.1), ("DEP-13", "DWELLINGS", 2023, 1100000),
              ("DEP-13", "DWELLINGS_OCS_DW_VAC", 2023, 80000), ("DEP-13", "DWELLINGS_OCS_DW_SEC_DW_OCC", 2023, 40000),
              ("DEP-13", "UNIT_LOC", 2023, 250000), ("FRANCE-1", "POP", 2023, 68000000), ("FRANCE-1", "MED_SL", 2023, 23500)]
    con.execute("create table fct_indicateurs (id_territoire varchar, code_indicateur varchar, annee integer, valeur double, unite varchar, jeu_de_donnees varchar)")
    con.executemany("insert into fct_indicateurs values (?, ?, ?, ?, null, null)", lignes)
    con.execute("""create table mart_communes_indicateurs as select id_territoire, code_territoire code_commune, nom, departement, lon, lat,
        p.valeur population, a.valeur population_avant, 2017 annee_avant, a.valeur * 0 + 22000.0 niveau_vie_median, 15.0 taux_pauvrete,
        0.07 part_logements_vacants, 0.03 part_residences_secondaires, 3000.0 densite, p.valeur / a.valeur - 1 evolution_population
        from dim_territoire t join fct_indicateurs p using (id_territoire) join fct_indicateurs a using (id_territoire)
        where t.niveau = 'COM' and p.code_indicateur = 'POP' and p.annee = 2023 and a.code_indicateur = 'POP' and a.annee = 2017""")
    con.close()
    for nom in ("EXPORT", "OUT", "DOCS"):
        monkeypatch.setattr(exporter, nom, tmp_path / nom.lower())
    return db


def test_export(entrepot, tmp_path):
    resume = exporter.exporter(entrepot)
    assert resume["population_france"] == 68_000_000
    assert resume["communes"] == 2
    assert (tmp_path / "export" / "fct_indicateurs.parquet").exists()
    html = (tmp_path / "docs" / "index.html").read_text(encoding="utf-8")
    assert "/*__DONNEES__*/" not in html and "Marseille" in html
    dep = (tmp_path / "out" / "departements.csv").read_text()
    assert "13" in dep
