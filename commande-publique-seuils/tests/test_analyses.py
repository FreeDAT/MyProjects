import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import analyses as a  # noqa: E402


def marches_simules(n_par_periode=40000, tri=0.3, seed=0):
    """Montants log-normaux avec arrondi aux 10 000 € (pour 10 %) et, pour une fraction `tri` des marchés situés
    juste au-dessus du seuil en vigueur, un montant ramené juste en dessous."""
    rng = np.random.default_rng(seed)
    lignes = []
    for p, (debut, fin, seuil) in a.PERIODES.items():
        m = rng.lognormal(np.log(150_000), 0.6, n_par_periode)
        arrondi = rng.random(n_par_periode) < 0.1
        m[arrondi] = np.round(m[arrondi], -4)
        dessus = (m >= seuil) & (m < seuil + 15_000) & (rng.random(n_par_periode) < tri)
        m[dessus] = rng.uniform(seuil - 3_000, seuil - 1, dessus.sum())
        dates = pd.to_datetime(debut) + pd.to_timedelta(rng.integers(0, 365, n_par_periode), "D")
        offres = np.where(m >= seuil, rng.poisson(4, n_par_periode) + 1, rng.poisson(2, n_par_periode) + 1)
        lignes.append(pd.DataFrame({"montant": m, "date": dates, "acheteur_id": rng.integers(0, 300, n_par_periode).astype(str),
                                    "offres": offres, "procedure": np.where(m >= seuil, "Appel d'offres ouvert", "Procédure adaptée")}))
    d = pd.concat(lignes, ignore_index=True)
    d["periode"], d["seuil"] = a.periode(d["date"]), a.seuil_en_vigueur(d["date"])
    return d


def test_seuils_par_periode():
    d = pd.Series(pd.to_datetime(["2021-06-01", "2023-01-01", "2025-12-31", "2026-05-01", "2019-06-01"]))
    assert a.seuil_en_vigueur(d).tolist()[:4] == [214000, 215000, 221000, 216000] and pd.isna(a.seuil_en_vigueur(d).iloc[4])


def test_seuil_mobile_fait_ressortir_la_diagonale():
    d = marches_simules()
    _, ex = a.seuil_mobile(d)
    for p, (_, _, s) in a.PERIODES.items():
        assert ex.loc[p, s] > 0.5                                        # forte concentration sous le seuil en vigueur
    assert abs(ex.loc["2020-2021", 221000]) < 0.3                         # pas sous un seuil qui n'est pas en vigueur


def test_sans_tri_pas_d_exces():
    _, ex = a.seuil_mobile(marches_simules(tri=0.0))
    assert max(abs(ex.loc[p, s]) for p, (_, _, s) in a.PERIODES.items()) < 0.2


def test_ratio_sous_dessus():
    r = a.ratio_sous_dessus(np.array([87_500, 88_000, 89_999, 90_000, 91_000]), 90_000)
    assert r["sous"] == 3 and r["dessus"] == 2


def test_concurrence_saut_au_seuil():
    r = a.concurrence(marches_simules(tri=0.0))
    assert r["nombre_offres"]["saut"] == pytest.approx(2, abs=0.3) and r["offre_unique"]["saut"] < 0


def test_acheteurs_un_tricheur_detecte():
    d = marches_simules(tri=0.0)
    rng = np.random.default_rng(1)
    triche = pd.DataFrame({"montant": rng.uniform(218_000, 220_999, 40), "date": pd.Timestamp("2024-06-01"), "acheteur_id": "X",
                           "offres": 1, "procedure": "Procédure adaptée"})
    triche["periode"], triche["seuil"] = a.periode(triche["date"]), a.seuil_en_vigueur(triche["date"])
    r = a.acheteurs(pd.concat([d, triche], ignore_index=True))
    assert r["acheteurs_signales"] >= 1 and r["acheteurs_testes"] > 100
