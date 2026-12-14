import pytest

from semantique import CoucheSemantique, Requete, RequeteInvalide

C = CoucheSemantique()


def test_noms_inconnus_refuses():
    for r in [Requete(["prix_moyen"]), Requete(["prix_m2_median"], ["quartier"]), Requete(["prix_m2_median"], filtres={"rue": "x"}),
              Requete(["prix_m2_median"], tri="drop table"), Requete(["prix_m2_median"], filtres={"type_local": "Château"})]:
        with pytest.raises(RequeteInvalide):
            C.compiler(r)


def test_valeurs_passees_en_parametres():
    sql, params = C.compiler(Requete(["prix_m2_median"], filtres={"ville": "Marseille'; drop table x; --"}))
    assert "drop table" not in sql and params == ["Marseille'; drop table x; --"]


def test_prix_m2_conforme_au_calcul_direct(con):
    df = C.executer(con, Requete(["prix_m2_median", "nombre_ventes"], filtres={"ville": "Bordeaux", "annee": 2023}))
    direct = con.execute("select median(valeur / surface), count(*) from fct_ventes_logements "
                         "where ville = 'Bordeaux' and annee = 2023").fetchone()
    assert df.loc[0, "prix_m2_median"] == pytest.approx(direct[0]) and df.loc[0, "nombre_ventes"] == direct[1]


def test_seuil_de_ventes_masque_les_petits_groupes(con):
    df = C.executer(con, Requete(["prix_m2_median"], ["ville"], {"annee": 2024}))
    cahors = df[df["ville"] == "Cahors"].iloc[0]
    assert cahors["nombre_ventes"] < C.seuil and cahors["prix_m2_median"] != cahors["prix_m2_median"]  # NaN


def test_variation_annuelle(con):
    df = C.executer(con, Requete(["variation_prix_m2", "prix_m2_median"], ["ville"], {"annee": 2024, "ville": ["Bordeaux", "Lyon"]}))
    assert set(df["annee"]) == {2024} and len(df) == 2
    for _, r in df.iterrows():
        avant = C.executer(con, Requete(["prix_m2_median"], filtres={"annee": 2023, "ville": r["ville"]})).loc[0, "prix_m2_median"]
        assert r["variation_prix_m2"] == pytest.approx(r["prix_m2_median"] / avant - 1)


def test_variation_sans_annee_precedente(con):
    df = C.executer(con, Requete(["variation_prix_m2"], ["annee"], {"ville": "Bordeaux"}))
    assert df.iloc[0]["annee"] == 2021 and df.iloc[0]["variation_prix_m2"] != df.iloc[0]["variation_prix_m2"]


def test_classement_et_min_ventes(con):
    df = C.executer(con, Requete(["prix_m2_median"], ["ville"], {"annee": 2024}, tri="prix_m2_median", limite=3, min_ventes=100))
    assert len(df) == 3 and df["prix_m2_median"].is_monotonic_decreasing and (df["nombre_ventes"] >= 100).all()
