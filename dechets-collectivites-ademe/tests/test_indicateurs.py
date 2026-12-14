import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import indicateurs as ind  # noqa: E402

FLUX = list(ind.FLUX)


def jeux(seed=0, n=60, annees=range(2009, 2024)):
    """Jeux SINOE synthétiques au format de l'API ADEME. Les années paires ne couvrent qu'un tiers des collectivités."""
    rng = np.random.default_rng(seed)
    typos = ["URBAIN", "RURAL dispersé", "Très TOURISTIQUE"]
    t, p, a = [], [], []
    for c in range(n):
        typo = typos[c % 3]
        pop = int(rng.integers(5_000, 300_000))
        base = {"URBAIN": 520, "RURAL dispersé": 560, "Très TOURISTIQUE": 900}[typo] * rng.uniform(.9, 1.1)
        for an in annees:
            if an % 2 == 0 and c % 3:
                continue
            kg = base * (1 - 0.01 * (an - 2009))                    # -1 % par an
            omr = kg * 0.45
            parts = {"dma": kg, "omr": omr, "verre": kg * .06, "papier": kg * .10, "biodechet": kg * .02,
                     "aut_cs_men": kg * .01, "dech": kg * .36}
            ligne = {"annee": an, "code_acteur": c, "libelle_acteur": f"Collectivité {c}", "code_departement": f"{c % 5 + 1:02d}",
                     "libelle_departement": f"Dép {c % 5 + 1}", "code_region": "93", "libelle_region": "Provence-Alpes-Côte d'Azur"}
            t.append(ligne | {f"tonnage_{f}_hg": v * pop / 1000 for f, v in parts.items()})
            p.append({"annee": an, "code_acteur": c} | {f"perf_{f}_hg": v for f, v in parts.items()})
            a.append({"annee": an, "code_acteur": c, "typa1": typo, "pop_adh_coll": pop})
    return pd.DataFrame(t), pd.DataFrame(p), pd.DataFrame(a)


def destination():
    lignes = []
    for an in range(2009, 2022, 2):
        for dep in ["01", "02"]:
            for f, v in [("Valorisation matière", 100 + an - 2009), ("Valorisation organique", 40), ("Stockage", 120 - 3 * (an - 2009)),
                         ("Incinération avec récupération d'énergie", 90)]:
                lignes.append({"ANNEE": an, "C_DEPT": dep, "N_DEPT": f"Dép {dep}", "L_TYP_REG_SERVICE": f, "TONNAGE_DMA": v * 1000})
    return pd.DataFrame(lignes)


def test_kg_par_habitant_et_part_triee():
    d = ind.table_collectivites(*jeux())
    r = d.iloc[0]
    assert r["kg_dma"] == pytest.approx(r["perf_dma"], rel=1e-9)
    assert r["part_tri"] == pytest.approx(0.55)
    assert d["ecart_perf"].abs().max() < 1e-9


def test_population_deduite_si_absente():
    t, p, a = jeux()
    a["pop_adh_coll"] = np.nan
    d = ind.table_collectivites(t, p, a)
    assert (d["population"] > 0).all() and d["kg_dma"].sub(d["perf_dma"]).abs().max() < 1e-6


def test_annees_partielles_detectees_sans_liste_en_dur():
    d = ind.table_collectivites(*jeux())
    assert ind.annees_completes(d) == list(range(2009, 2024, 2))


def test_valeurs_aberrantes_exclues_des_moyennes():
    t, p, a = jeux()
    t.loc[0, "tonnage_dma_hg"] *= 50
    d = ind.table_collectivites(t, p, a)
    assert d["aberrant"].sum() == 1
    n = ind.tendance_nationale(d)
    assert n["kg_dma"].max() < 1000


def test_trajectoire_et_objectif_2030():
    d = ind.table_collectivites(*jeux())
    traj = ind.trajectoire(ind.tendance_nationale(d))
    assert traj["base_reference"] == "moyenne 2009 et 2011"
    assert traj["cible_2030"] == pytest.approx(traj["reference_2010"] * 0.85)
    assert traj["pente_kg_par_an"] < 0 and traj["evolution_depuis_2010"] < 0
    # -1 % par an de 2010 : l'objectif de -15 % est atteint vers 2025
    assert 2023 <= traj["annee_cible_atteinte"] <= 2027


def test_comparaison_aux_pairs_de_meme_typologie():
    d = ind.table_collectivites(*jeux())
    typo, pos = ind.pairs(d, 2023)
    assert set(typo["typologie"]) == {"Urbain", "Rural dispersé", "Très touristique"}
    tour = typo.set_index("typologie").loc["Très touristique", "kg_dma_mediane"]
    urb = typo.set_index("typologie").loc["Urbain", "kg_dma_mediane"]
    assert tour > 1.5 * urb                      # un territoire touristique n'est pas comparé à une ville
    assert pos["kg_dma_rang_pairs"].between(0, 1).all()
    assert pos.groupby("typologie")["ecart_dma_pairs"].median().abs().max() < 0.05


def test_evolution_par_collectivite():
    d = ind.table_collectivites(*jeux())
    e = ind.evolution(d, ind.annees_completes(d))
    assert len(e) == 60 and e["evolution"].between(-0.16, -0.12).all()


def test_destination_parts():
    nat, dep = ind.destination(destination())
    parts = nat.drop(columns=["annee", "tonnes_stockage"]).sum(axis=1)
    assert np.allclose(parts, 1)
    assert nat["tonnes_stockage"].is_monotonic_decreasing
    r = dep.iloc[0]
    assert r["valorisation_matiere_organique"] + r["incineration"] + r["stockage"] == pytest.approx(1)


def test_chaine_complete(tmp_path, monkeypatch):
    t, p, a = jeux()
    for nom, x in [("tonnage", t), ("performance", p), ("acteurs", a), ("destination", destination())]:
        x.to_csv(tmp_path / f"{nom}.csv.gz", index=False)
    monkeypatch.setattr(ind, "DATA", tmp_path)
    monkeypatch.setattr(ind, "OUT", tmp_path / "out")
    monkeypatch.setattr(ind, "DOCS", tmp_path / "docs")
    ind.main()
    r = json.loads((tmp_path / "docs" / "donnees.json").read_text())
    assert len(r["collectivites"]) == 60 and r["annee_comparaison"] == 2023
    assert r["collectivites"][0]["serie"] and r["departements"]


def test_flux_incomplets_exclus():
    t, p, a = jeux()
    t.loc[t["annee"] == 2009, "tonnage_omr_hg"] = 0          # OMR non déclarées par la collectivité
    d = ind.table_collectivites(t, p, a)
    assert d.loc[d["annee"] == 2009, "flux_incomplets"].all() and d.loc[d["annee"] == 2009, "aberrant"].all()
    assert d.loc[d["annee"] > 2009, "flux_incomplets"].sum() == 0


def test_cible_lointaine_non_extrapolee():
    assert ind.annee_cible(400, -0.3, 1100) is None and ind.annee_cible(400, -5, 10_500) == 2020
