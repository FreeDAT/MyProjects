"""Tests sans base de données : contrat d'interface, normalisation du fichier, découpage des scripts."""
from pathlib import Path

import pytest

from pipeline import db, extraire


def test_contrat_couvre_le_staging():
    sql = (Path(__file__).resolve().parents[1] / "sql" / "01_schemas_staging.sql").read_text(encoding="utf-8")
    debut = sql.index("CREATE TABLE stg.rpls_extraction")
    bloc = sql[debut:sql.index(");", debut)]
    colonnes_sql = [l.split()[0] for l in bloc.splitlines()[1:] if l.strip()]
    assert colonnes_sql == extraire.colonnes_staging()


def test_schema_signale_les_colonnes_obligatoires_manquantes():
    entete = [c["source"] for c in extraire.contrat()["colonnes"] if c["source"] != "SURFHAB"] + ["COLONNE_EN_PLUS"]
    s = extraire.controler_schema(entete)
    assert s["manquantes_obligatoires"] == ["SURFHAB"]
    assert s["colonnes_non_reprises"] == 1


def test_normalisation_utf16_et_ordre_des_colonnes(tmp_path, monkeypatch):
    monkeypatch.setattr(extraire, "BULK", tmp_path)
    sources = [c["source"] for c in extraire.contrat()["colonnes"]]
    entete = list(reversed(sources)) + ["AUTRE"]
    valeurs = {c: c.lower() for c in sources}
    valeurs["NOMVOIE"] = "Rue\tde la Paix\n"
    valeurs["DEPCOM_LIBELLE"] = "Aix-en-Provence ; centre"
    brut = tmp_path / "brut.csv"
    ligne = ";".join(f'"{valeurs[c]}"' for c in reversed(sources)) + ';"x"'
    brut.write_text(";".join(f'"{c}"' for c in entete) + "\n" + ligne + "\n", encoding="utf-8")
    fichier, n, schema = extraire.normaliser(brut, "2025-01")
    assert n == 1 and not schema["manquantes_obligatoires"]
    contenu = fichier.read_bytes()
    assert contenu[:2] == b"\xff\xfe"  # UTF-16 petit-boutiste, attendu par DATAFILETYPE = 'widechar'
    lignes = contenu.decode("utf-16").split("\r\n")
    assert lignes[0].split("\t") == extraire.colonnes_staging()
    champs = lignes[1].split("\t")
    assert champs[:2] == ["2025-01", "1"]
    assert champs[2:] == [valeurs[c].replace("\t", " ").replace("\n", " ").strip() for c in sources]


def test_lots_go():
    script = "CREATE TABLE a (x int);\nGO\n\nCREATE VIEW v AS SELECT 1 AS x;\n  go  \nSELECT 'GO' AS mot;\n"
    assert db.lots(script) == ["CREATE TABLE a (x int);", "CREATE VIEW v AS SELECT 1 AS x;", "SELECT 'GO' AS mot;"]


def test_alias_du_millesime_2025():
    sources = [c["source"] for c in extraire.contrat()["colonnes"]]
    entete = [{"DEPCOM_CODE": "DEPCOM", "DEPCOM_LIBELLE": "LIBCOM"}.get(c, c) for c in sources]
    s = extraire.controler_schema(entete)
    assert s["manquantes_obligatoires"] == []
    assert s["renommees"] == {"DEPCOM_CODE": "DEPCOM", "DEPCOM_LIBELLE": "LIBCOM"}
