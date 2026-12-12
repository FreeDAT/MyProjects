"""Capture des flux temps réel GTFS-RT du réseau TBM (Bordeaux) : positions des véhicules et prévisions de passage.

Toutes les 30 secondes, pendant la durée demandée :
- positions (VehiclePositions) : chaque véhicule, sa course, sa position, son prochain arrêt ;
- prévisions (TripUpdates) : pour chaque course, l'heure prévue à chacun de ses prochains arrêts.

Pour chaque course en cours, le flux de TBM donne l'heure de passage à tous ses arrêts : prévue pour les arrêts à
venir, réalisée pour les arrêts déjà desservis. On garde la dernière valeur de chaque (course, arrêt) ; les analyses
retiennent celles qui étaient déjà dans le passé lors de leur dernière apparition. Les courses supprimées sont notées.

Usage : python src/flux.py --minutes 180
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
from google.transit import gtfs_realtime_pb2

ROOT = Path(__file__).resolve().parents[1]
CAPTURES = ROOT / "data" / "captures"
URL_PREVISIONS = "https://www.data.gouv.fr/api/1/datasets/r/bd01907f-4756-43f4-8eb3-6a9650d6e4b5"
URL_POSITIONS = "https://www.data.gouv.fr/api/1/datasets/r/df0af5aa-7f1d-43b3-aa90-39469f8cc65e"
SUPPRIMEE = 3          # TripDescriptor.ScheduleRelationship.CANCELED
GARDER = 40            # nombre de captures conservées dans le cache


def lire_flux(contenu: bytes) -> gtfs_realtime_pb2.FeedMessage:
    m = gtfs_realtime_pb2.FeedMessage()
    m.ParseFromString(contenu)
    return m


def positions(m: gtfs_realtime_pb2.FeedMessage) -> list[dict]:
    t = m.header.timestamp
    out = []
    for e in m.entity:
        if not e.HasField("vehicle"):
            continue
        v = e.vehicle
        out.append({"t_flux": t, "t": v.timestamp or t, "vehicule": v.vehicle.id or e.id, "trip_id": v.trip.trip_id,
                    "route_id": v.trip.route_id, "sens": v.trip.direction_id, "lat": v.position.latitude,
                    "lon": v.position.longitude, "cap": v.position.bearing, "arret": v.stop_id,
                    "sequence": v.current_stop_sequence, "statut": v.current_status})
    return out


class Passages:
    """Dernière heure annoncée de chaque (course, arrêt)."""

    def __init__(self):
        self.vus: dict[tuple, dict] = {}
        self.supprimees: dict[tuple, int] = {}

    def maj(self, m: gtfs_realtime_pb2.FeedMessage) -> int:
        t = m.header.timestamp
        n = 0
        for e in m.entity:
            if not e.HasField("trip_update"):
                continue
            u = e.trip_update
            cle_course = (u.trip.trip_id, u.trip.start_date)
            if u.trip.schedule_relationship == SUPPRIMEE:
                self.supprimees.setdefault(cle_course, t)
                continue
            for s in u.stop_time_update:
                arr = s.arrival if s.HasField("arrival") else None
                dep = s.departure if s.HasField("departure") else None
                self.vus[cle_course + (s.stop_sequence,)] = {
                    "trip_id": u.trip.trip_id, "date": u.trip.start_date, "route_id": u.trip.route_id,
                    "sens": u.trip.direction_id, "stop_sequence": s.stop_sequence, "stop_id": s.stop_id,
                    "arr_heure": arr.time if arr is not None and arr.time else None,
                    "arr_retard": arr.delay if arr is not None and arr.HasField("delay") else None,
                    "dep_heure": dep.time if dep is not None and dep.time else None,
                    "dep_retard": dep.delay if dep is not None and dep.HasField("delay") else None,
                    "premiere_vue": self.vus.get(cle_course + (s.stop_sequence,), {}).get("premiere_vue", t),
                    "derniere_vue": t, "supprime_arret": s.schedule_relationship == 1}
                n += 1
        return n

    def tableau(self) -> pd.DataFrame:
        return pd.DataFrame(list(self.vus.values()))


def url_finale(url: str) -> str:
    """Les adresses data.gouv.fr redirigent vers le producteur : on résout une fois pour ne pas solliciter la redirection."""
    try:
        return requests.head(url, allow_redirects=True, timeout=30).url
    except requests.RequestException:
        return url


def capturer(minutes: float, pas: float = 30) -> Path:
    debut = datetime.now().astimezone()
    dossier = CAPTURES / debut.strftime("%Y%m%d_%H%M")
    dossier.mkdir(parents=True, exist_ok=True)
    u_prev, u_pos = url_finale(URL_PREVISIONS), url_finale(URL_POSITIONS)
    session = requests.Session()
    passages, lignes_pos, n_ok, n_err = Passages(), [], 0, 0
    fin = time.time() + minutes * 60
    while time.time() < fin:
        t0 = time.time()
        try:
            mp = lire_flux(session.get(u_pos, timeout=20).content)
            mt = lire_flux(session.get(u_prev, timeout=20).content)
            lignes_pos += positions(mp)
            passages.maj(mt)
            n_ok += 1
        except Exception as e:  # un appel raté ne doit pas arrêter trois heures de capture
            n_err += 1
            print("erreur :", type(e).__name__, str(e)[:120], flush=True)
        if n_ok and n_ok % 20 == 0:
            print(f"{datetime.now():%H:%M:%S} {n_ok} relevés, {len(lignes_pos)} positions, {len(passages.vus)} passages", flush=True)
        time.sleep(max(0.0, pas - (time.time() - t0)))
    pos = pd.DataFrame(lignes_pos)
    pas_df = passages.tableau()
    pos.to_parquet(dossier / "positions.parquet", index=False)
    pas_df.to_parquet(dossier / "passages.parquet", index=False)
    pd.DataFrame([{"trip_id": k[0], "date": k[1], "t": v} for k, v in passages.supprimees.items()]).to_parquet(dossier / "supprimees.parquet", index=False)
    meta = {"debut": debut.isoformat(), "fin": datetime.now().astimezone().isoformat(), "releves": n_ok, "erreurs": n_err,
            "positions": len(pos), "passages": len(pas_df), "courses_supprimees": len(passages.supprimees)}
    (dossier / "meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta))
    for vieux in sorted(CAPTURES.iterdir())[:-GARDER]:
        for f in vieux.iterdir():
            f.unlink()
        vieux.rmdir()
    return dossier


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=180)
    ap.add_argument("--pas", type=float, default=30)
    a = ap.parse_args()
    capturer(a.minutes, a.pas)
