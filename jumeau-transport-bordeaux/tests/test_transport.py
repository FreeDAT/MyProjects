import json
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from google.transit import gtfs_realtime_pb2  # noqa: E402

import analyses  # noqa: E402
import flux  # noqa: E402
from reseau import Acces, Itineraires, Reseau, minuit, projeter  # noqa: E402


def mini_gtfs(tmp_path: Path) -> Path:
    """Deux lignes : A (tram) de S1 à S3 par S2, B (bus) de S3 à S4 ; arrêts espacés d'environ 2 km."""
    f = tmp_path / "gtfs.zip"
    fichiers = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nS1,Porte de Bourgogne,44.80,-0.60\nS2,Stalingrad,44.80,-0.575\nS3,Trois,44.80,-0.55\nS4,Quatre,44.80,-0.525\n",
        "routes.txt": "route_id,route_short_name,route_type,route_color\nRA,A,0,880088\nRB,B,3,0088CC\n",
        "trips.txt": "trip_id,route_id,service_id,direction_id,shape_id\nTA1,RA,SEM,0,\nTB1,RB,SEM,0,\n",
        "stop_times.txt": ("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                           "TA1,08:00:00,08:00:00,S1,1\nTA1,08:05:00,08:05:00,S2,2\nTA1,08:10:00,08:10:00,S3,3\n"
                           "TB1,08:15:00,08:15:00,S3,1\nTB1,08:22:00,08:22:00,S4,2\n"),
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nSEM,1,1,1,1,1,0,0,20260101,20271231\n",
    }
    with zipfile.ZipFile(f, "w") as z:
        for nom, contenu in fichiers.items():
            z.writestr(nom, contenu)
    return f


def test_csa_avec_correspondance(tmp_path):
    r = Reseau(mini_gtfs(tmp_path), date(2026, 12, 15))
    it = Itineraires(r, r.connexions())
    xo = r.xy[r.index["S1"]]
    t = it.depuis(xo, 8 * 3600 - 60)
    assert t[r.index["S3"]] == 11 * 60          # tram de 8 h 00, arrivée à 8 h 10
    assert t[r.index["S4"]] == 23 * 60          # correspondance au bus de 8 h 15, arrivée à 8 h 22
    acces = Acces(r.xy, r.xy[[r.index["S4"]]] + np.array([[300.0, 0.0]]))
    assert abs(acces.temps(t, xo)[0] - (23 * 60 + 300 / (4.5 / 3.6))) < 1


def test_passages_observes_et_retards(tmp_path):
    r = Reseau(mini_gtfs(tmp_path), date(2026, 12, 15))
    base = minuit(date(2026, 12, 15))
    d = tmp_path / "capture"
    d.mkdir()
    fin = base + 9 * 3600
    (d / "meta.json").write_text(json.dumps({"fin": pd.Timestamp(fin, unit="s", tz="UTC").isoformat()}))
    lignes = [  # S1 passé avec 1 min de retard ; S2 encore à venir à la fin ; S3 prévision trop ancienne
        dict(trip_id="TA1", date="20261215", route_id="RA", sens=0, stop_sequence=1, stop_id="S1", arr_heure=base + 8 * 3600 + 60,
             arr_retard=60, dep_heure=None, dep_retard=None, premiere_vue=base, derniere_vue=base + 8 * 3600 + 30, supprime_arret=False),
        dict(trip_id="TA1", date="20261215", route_id="RA", sens=0, stop_sequence=2, stop_id="S2", arr_heure=base + 8 * 3600 + 400,
             arr_retard=100, dep_heure=None, dep_retard=None, premiere_vue=base, derniere_vue=fin - 10, supprime_arret=False),
        dict(trip_id="TA1", date="20261215", route_id="RA", sens=0, stop_sequence=3, stop_id="S3", arr_heure=base + 8 * 3600 + 3000,
             arr_retard=2400, dep_heure=None, dep_retard=None, premiere_vue=base, derniere_vue=base + 8 * 3600, supprime_arret=False),
    ]
    pd.DataFrame(lignes).to_parquet(d / "passages.parquet")
    p = analyses.enrichir(analyses.passages_observes(d), r)
    assert list(p["stop_id"]) == ["S1"]
    assert p["retard"].iloc[0] == 60


def test_horaires_observes_interpoles(tmp_path):
    r = Reseau(mini_gtfs(tmp_path), date(2026, 12, 15))
    p = pd.DataFrame({"trip_id": ["TA1", "TA1"], "stop_sequence": [1, 3], "retard": [60.0, 180.0]})
    st = analyses.horaires_observes(r, p, set()).set_index(["trip_id", "stop_sequence"])
    assert st.loc[("TA1", 2), "arr"] == 8 * 3600 + 5 * 60 + 120     # retard interpolé : 2 min
    assert st.loc[("TB1", 1), "arr"] == 8 * 3600 + 15 * 60          # course non observée : horaire théorique
    assert "TA1" not in set(analyses.horaires_observes(r, p, {"TA1"})["trip_id"])


def test_coupure_retire_le_troncon(tmp_path):
    r = Reseau(mini_gtfs(tmp_path), date(2026, 12, 15))
    conn, n = analyses.connexions_coupees(r, r.connexions(), r.ligne_de_course())
    assert n == 1 and len(conn) == 2


def test_attente_en_exces():
    regulier = np.full(10, 300.0)
    assert analyses.attente(regulier) == 150.0
    groupe = np.array([60, 540] * 5, float)               # trams par paquets de deux : même fréquence, attente plus longue
    assert analyses.attente(groupe) > 200


def test_capture_garde_la_derniere_prevision():
    def message(t, heure, supprimee=False):
        m = gtfs_realtime_pb2.FeedMessage()
        m.header.gtfs_realtime_version = "2.0"
        m.header.timestamp = t
        e = m.entity.add()
        e.id = "1"
        e.trip_update.trip.trip_id = "T1"
        e.trip_update.trip.start_date = "20261215"
        if supprimee:
            e.trip_update.trip.schedule_relationship = 3
        s = e.trip_update.stop_time_update.add()
        s.stop_sequence, s.stop_id = 4, "S9"
        s.arrival.time, s.arrival.delay = heure, heure - 1000
        return m
    suivi = flux.Passages()
    suivi.maj(message(100, 1300))
    suivi.maj(message(130, 1250))
    suivi.maj(message(160, 1200, supprimee=True))
    t = suivi.tableau()
    assert len(t) == 1 and t["arr_heure"].iloc[0] == 1250 and t["premiere_vue"].iloc[0] == 100 and t["derniere_vue"].iloc[0] == 130
    assert ("T1", "20261215") in suivi.supprimees
    assert projeter([44.8], [-0.6]).shape == (1, 2)
