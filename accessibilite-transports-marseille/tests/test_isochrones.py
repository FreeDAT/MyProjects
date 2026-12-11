"""Tests de l'algorithme CSA et du calendrier GTFS sur un mini-réseau construit à la main."""
import io
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from isochrones import charger, csa, projeter, services_actifs, temps_grille  # noqa: E402

# Une ligne A -> B -> C vers l'est (environ 2 km entre arrêts), et un arrêt D isolé à 20 km
ARRETS = {"A": (43.30, 5.370), "B": (43.30, 5.395), "C": (43.30, 5.420), "D": (43.48, 5.370)}


def mini_gtfs(tmp_path, calendrier="WK,1,1,1,1,1,0,0,20260101,20271231"):
    stops = "stop_id,stop_name,stop_lat,stop_lon\n" + "\n".join(f"{k},{k},{v[0]},{v[1]}" for k, v in ARRETS.items())
    trips = "route_id,service_id,trip_id\nL1,WK,t1\nL1,WK,t2\n"
    st = ("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
          "t1,08:05:00,08:05:00,A,1\nt1,08:10:00,08:10:00,B,2\nt1,08:15:00,08:15:00,C,3\n"
          "t2,08:35:00,08:35:00,A,1\nt2,08:40:00,08:40:00,B,2\nt2,08:45:00,08:45:00,C,3\n")
    chemin = tmp_path / "gtfs.zip"
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("stops.txt", stops); z.writestr("trips.txt", trips); z.writestr("stop_times.txt", st)
        z.writestr("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" + calendrier)
        z.writestr("calendar_dates.txt", "service_id,date,exception_type\nWK,20260310,2\n")
    return chemin


def test_calendrier_jours_et_exceptions(tmp_path):
    with zipfile.ZipFile(mini_gtfs(tmp_path)) as z:
        assert services_actifs(z, date(2026, 3, 11)) == {"WK"}   # mercredi
        assert services_actifs(z, date(2026, 3, 14)) == set()    # samedi
        assert services_actifs(z, date(2026, 3, 10)) == set()    # mardi supprimé par calendar_dates


def test_charger_construit_les_connexions(tmp_path):
    stops, conn = charger(mini_gtfs(tmp_path), date(2026, 3, 11))
    assert len(stops) == 4
    assert len(conn) == 4                     # 2 courses x 2 tronçons
    assert conn["dep"].is_monotonic_increasing


def test_csa_temps_de_trajet(tmp_path):
    stops, conn = charger(mini_gtfs(tmp_path), date(2026, 3, 11))
    xy = projeter(stops["stop_lat"].to_numpy(), stops["stop_lon"].to_numpy())
    t = csa(stops, conn, xy, ARRETS["A"], 8 * 3600) / 60
    pos = {s: i for i, s in enumerate(stops["stop_id"])}
    assert t[pos["A"]] == pytest.approx(0, abs=0.1)
    assert t[pos["B"]] == pytest.approx(10, abs=0.1)   # attente jusqu'à 8 h 05 puis 5 min de trajet
    assert t[pos["C"]] == pytest.approx(15, abs=0.1)
    assert np.isinf(t[pos["D"]])                     # inatteignable


def test_csa_rate_le_bus_si_parti(tmp_path):
    stops, conn = charger(mini_gtfs(tmp_path), date(2026, 3, 11))
    xy = projeter(stops["stop_lat"].to_numpy(), stops["stop_lon"].to_numpy())
    t = csa(stops, conn, xy, ARRETS["A"], 8 * 3600 + 6 * 60) / 60   # départ 8 h 06 : bus suivant à 8 h 35
    pos = {s: i for i, s in enumerate(stops["stop_id"])}
    assert t[pos["C"]] == pytest.approx(39, abs=0.1)


def test_temps_grille_marche_directe(tmp_path):
    stops, conn = charger(mini_gtfs(tmp_path), date(2026, 3, 11))
    xy = projeter(stops["stop_lat"].to_numpy(), stops["stop_lon"].to_numpy())
    t_arrets = csa(stops, conn, xy, ARRETS["A"], 8 * 3600)
    point = projeter(np.array([43.30]), np.array([5.3745]))          # environ 360 m de A
    t = temps_grille(t_arrets, xy, point, ARRETS["A"])
    assert t[0] == pytest.approx(0.36 / 4.5 * 60, rel=0.1)          # environ 5 minutes à pied
