import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import simulation as sim  # noqa: E402


def ville(n=120, seed=0):
    rng = np.random.default_rng(seed)
    p = pd.DataFrame({"lon": rng.uniform(2.25, 2.42, n), "lat": rng.uniform(48.82, 48.90, n)})
    p["kg_par_jour"] = rng.gamma(2, 25, n)
    xy = np.c_[np.r_[2.37, p["lon"]] * 73000, np.r_[48.899, p["lat"]] * 111000]
    dist = np.linalg.norm(xy[:, None] - xy[None, :], axis=2) * 1.3
    return p, dist / 6, dist                                    # 6 m/s en ville


def test_tournees_respectent_la_capacite_et_visitent_tout():
    p, duree, dist = ville()
    noeuds = list(range(1, 61))
    dem = [900.0] * 60
    routes, cout = sim.tournees(duree, noeuds, dem, limite_s=1)
    assert sorted(i for r in routes for i in r) == noeuds
    assert all(len(r) * 900 <= sim.CAPACITE_CAMION for r in routes) and cout > 0


def test_frequences_equilibrees():
    taux = np.array([10.0, 50.0, 200.0, 50.0])
    intervalle, decalage = sim.frequences(taux)
    assert intervalle[0] > intervalle[1] > intervalle[2] >= 1
    assert all(0 <= decalage[i] < intervalle[i] for i in range(4))


def test_la_demande_vide_des_points_plus_pleins_et_deborde_moins():
    p, duree, dist = ville(80)
    depots, init = sim.scenario_depots(p)
    sim.JOURS = 21
    a, _ = sim.simuler(p, duree, dist, "A", depots, init, limite_s=1)
    c, _ = sim.simuler(p, duree, dist, "C", depots, init, limite_s=1)
    ra, rc = sim.resume(a), sim.resume(c)
    assert rc["remplissage_moyen_au_vidage"] > ra["remplissage_moyen_au_vidage"]
    assert rc["verre_deborde_kg_par_semaine"] <= ra["verre_deborde_kg_par_semaine"] + 1


def test_polyline_exemple_google():
    import distances
    assert distances.polyline([(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def test_rattachement_des_habitants():
    pytest.importorskip("pyproj")
    import donnees
    pts = pd.DataFrame({"lon": [2.30, 2.40], "lat": [48.85, 48.85]})
    car = pd.DataFrame({"lon": [2.301, 2.399, 2.398], "lat": [48.85, 48.85, 48.851], "habitants": [100, 50, 25]})
    assert donnees.rattacher(pts, car).tolist() == [100, 75]           # points éloignés : le plus proche
    proches = pd.DataFrame({"lon": [2.3000, 2.3020], "lat": [48.85, 48.85]})   # 150 m d'écart
    r = donnees.rattacher(proches, pd.DataFrame({"lon": [2.3001], "lat": [48.85], "habitants": [100]}))
    assert abs(r.sum() - 100) < 1e-9 and r.iloc[0] > r.iloc[1] > 0     # partagés, davantage au plus proche
