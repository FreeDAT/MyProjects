def test_grain_une_vente_par_mutation(con):
    n, distinct = con.execute("select count(*), count(distinct id_mutation) from fct_ventes_logements").fetchone()
    assert n == distinct > 0


def test_bruit_exclu(con):
    # ni local commercial, ni vente à 1 €, ni dépendance comptée comme logement
    assert con.execute("select count(*) from fct_ventes_logements where valeur < 1000").fetchone()[0] == 0
    lignes, mutations = con.execute("select (select count(*) from stg_dvf_lignes), (select count(*) from stg_mutations)").fetchone()
    assert lignes > mutations                         # les dépendances partagent la mutation du logement


def test_arrondissements_regroupes_en_ville(con):
    villes = {v for (v,) in con.execute("select distinct ville from fct_ventes_logements where code_departement in ('13', '69')").fetchall()}
    assert {"Marseille", "Lyon", "Aix en Provence", "Villeurbanne"} <= villes
    assert not any("Arrondissement" in v or v[-1].isdigit() for v in villes)


def test_regions_renseignees(con):
    assert con.execute("select count(*) from fct_ventes_logements where region is null").fetchone()[0] == 0
