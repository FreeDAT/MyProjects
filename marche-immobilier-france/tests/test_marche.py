"""Tests de l'agrégation des mutations, de l'ingestion par blocs et des indicateurs, sur un DVF simulé."""
import gzip
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import indicateurs  # noqa: E402
import ingestion  # noqa: E402


def ligne(mut, type_local, valeur=200_000, surface=60, date="2024-05-02", commune="13208", dep="13", nature="Vente"):
    return {"id_mutation": mut, "date_mutation": date, "nature_mutation": nature, "valeur_fonciere": valeur,
            "code_commune": commune, "nom_commune": "Marseille 8e", "code_departement": dep, "type_local": type_local,
            "surface_reelle_bati": surface, "nombre_pieces_principales": 3, "surface_terrain": np.nan,
            "longitude": 5.38, "latitude": 43.26}


def test_agreger_ne_compte_la_valeur_qu_une_fois():
    bloc = pd.DataFrame([ligne("m1", "Appartement"), ligne("m1", "Dépendance", surface=np.nan), ligne("m1", None, surface=np.nan)])
    m = ingestion.agreger(bloc)
    assert len(m) == 1
    assert m.loc[0, "valeur"] == 200_000          # et non 600 000
    assert m.loc[0, "surface"] == 60               # la dépendance ne compte pas dans la surface habitable
    assert m.loc[0, "n_appart"] == 1 and m.loc[0, "lignes"] == 3


@pytest.fixture
def base(tmp_path, monkeypatch):
    rng = np.random.default_rng(0)
    lignes = []
    for annee, n in ((2022, 300), (2023, 200)):
        for i in range(n):
            typ = "Appartement" if i % 2 else "Maison"
            surf = rng.uniform(30, 120)
            lignes.append(ligne(f"{annee}-{i}", typ, valeur=surf * rng.uniform(2500, 3500), surface=surf, date=f"{annee}-0{1 + i % 9}-10"))
            if i % 5 == 0:
                lignes.append(ligne(f"{annee}-{i}", "Dépendance", valeur=lignes[-1]["valeur_fonciere"], surface=np.nan, date=f"{annee}-0{1 + i % 9}-10"))
        lignes.append(ligne(f"{annee}-local", "Local industriel. commercial ou assimilé", date=f"{annee}-03-01"))
        lignes.append(ligne(f"{annee}-echange", "Appartement", nature="Echange", date=f"{annee}-03-01"))
    fichiers = []
    for annee in (2022, 2023):
        f = tmp_path / f"dvf-full-{annee}.csv.gz"
        with gzip.open(f, "wt") as fh:
            pd.DataFrame([l for l in lignes if l["date_mutation"].startswith(str(annee))]).to_csv(fh, index=False)
        fichiers.append(f)
    monkeypatch.setattr(ingestion, "DATA", tmp_path)
    monkeypatch.setattr(ingestion, "DB", tmp_path / "dvf.sqlite")
    stats = ingestion.charger(fichiers, taille_bloc=37)   # petits blocs : des ventes sont coupées entre deux blocs
    return sqlite3.connect(tmp_path / "dvf.sqlite"), stats


def test_ingestion_par_blocs_sans_doublon(base):
    con, stats = base
    assert stats["mutations"] == 504                  # 300 + 200 ventes, 2 locaux, 2 échanges
    n_dist = con.execute("SELECT COUNT(DISTINCT id_mutation) FROM mutations").fetchone()[0]
    assert n_dist == stats["mutations"]


def test_ventes_logement_exclut_locaux_et_echanges(base):
    con, _ = base
    ids = {r[0] for r in con.execute("SELECT id_mutation FROM ventes_logement")}
    assert len(ids) == 500
    assert not any(i.endswith(("local", "echange")) for i in ids)


def test_indicateurs(base):
    con, _ = base
    df = indicateurs.charger(con)
    nat = indicateurs.marche_national(df)
    assert nat.loc[(2022, "Maison"), "ventes"] == 150
    assert 2500 <= nat["prix_m2_median"].min() and nat["prix_m2_median"].max() <= 3500
    dep = indicateurs.departements(df, 2022, 2023)
    assert dep.loc["13", "evol_ventes_2022_2023"] == pytest.approx(200 / 300 - 1)
    assert dep["part_du_marche_2023"].sum() == pytest.approx(1)


def test_anomalies_repere_une_vente_aberrante(base):
    con, _ = base
    df = indicateurs.charger(con)
    intrus = df[df["annee"] == 2023].iloc[[0]].assign(id_mutation="intrus", prix_m2=250.0, valeur=60 * 250.0, surface=60.0)
    anom, _ = indicateurs.anomalies(pd.concat([df, intrus]), 2023, part=0.01)
    assert "intrus" in set(anom["id_mutation"])
