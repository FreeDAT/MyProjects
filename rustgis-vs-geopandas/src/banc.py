"""Le banc d'essai : la chaîne complète avec les deux moteurs, comparée et chronométrée.

    python src/banc.py                 # données de Marseille (après src/donnees.py)
    python src/banc.py --synthetique   # petit jeu fictif, sans réseau

Chaque opération tourne `--repetitions` fois par moteur ; on garde la médiane. RustGIS tourne
deux fois : sur un seul cœur, pour comparer à GeoPandas qui n'en utilise qu'un, puis avec
tous les cœurs de la machine, son réglage par défaut.

Sortie : outputs/resultats.json et docs/donnees.json (le même contenu, lu par le tableau de bord).
"""

from __future__ import annotations

import argparse
import pickle
import resource
import zlib
import subprocess
import json
import os
import platform
import statistics
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from comparer import comparer  # noqa: E402
from moteurs import LIBELLES, OPERATIONS, Entrees, Mesure, MoteurGeoPandas, MoteurRustGIS  # noqa: E402


def versions() -> dict:
    import geopandas
    import pyogrio
    import rustgis
    import shapely

    return {
        "rustgis": rustgis.__version__,
        "geopandas": geopandas.__version__,
        "shapely": shapely.__version__,
        "geos": shapely.geos_version_string,
        "pyogrio": pyogrio.__version__,
        "gdal": pyogrio.__gdal_version_string__,
        "python": platform.python_version(),
    }


def machine() -> dict:
    return {"systeme": platform.platform(), "processeur": platform.processor() or platform.machine(), "coeurs": os.cpu_count()}


MOTEURS = {"geopandas": "GeoPandas", "rustgis_1": "RustGIS sur 1 cœur", "rustgis": "RustGIS sur tous les cœurs"}


def _fabriquer(cle: str, entrees: Entrees):
    if cle == "geopandas":
        return MoteurGeoPandas(entrees)
    return MoteurRustGIS(entrees, threads=1 if cle == "rustgis_1" else None)


def _dans_echantillon(cle: str, taux: int = 100) -> bool:
    """Un échantillon déterministe d'environ 1 % des clés, le même pour les deux moteurs."""
    return zlib.crc32(cle.encode("utf-8")) % taux == 0


def alleger(op: str, resultat):
    """Ne garde des géométries que celles de l'échantillon : les comparaisons de surface portent
    sur toutes les entités, le recouvrement (IoU) sur l'échantillon. Sans cela, des centaines de
    milliers de polygones passeraient d'un processus à l'autre."""
    if not hasattr(resultat, "geometry") or op == "fusion":
        return resultat
    cles = ["id", "code"] if op == "intersection" else ["id"]
    if len(resultat) <= 5000:
        return resultat
    garder = resultat[cles].astype(str).agg("|".join, axis=1).map(_dans_echantillon)
    r = resultat[cles + ["surface_m2"]].copy()
    r["geometry"] = resultat.geometry.where(garder, None).values
    return r


def mesurer_moteur(cle: str, entrees: Entrees, repetitions: int) -> dict:
    """Toute la chaîne avec un moteur : {op: (résultat, temps)} et ce que le moteur a signalé."""
    m = _fabriquer(cle, entrees)
    sortie = {"operations": {}}
    for op in OPERATIONS:
        mesure = m.mesurer(op, repetitions)
        # Le passage sur tous les cœurs ne sert qu'aux temps : on n'en garde que la taille.
        resultat = alleger(op, mesure.resultat) if cle != "rustgis" else len(mesure.resultat)
        sortie["operations"][op] = (resultat, mesure.temps)
    # Mémoire maximale du processus (Linux : en kio), chargement des données compris.
    sortie["memoire_max_mo"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    if cle == "geopandas":
        sortie["invalides"] = m.invalides()
    else:
        sortie["avis"] = [t for t, erreur in m.session.notices()]
    return sortie


def _dans_un_processus(cle: str, entrees: Entrees, repetitions: int) -> dict:
    """Lance un moteur dans un processus Python à lui : aucun ne hérite de la mémoire d'un autre.

    RustGIS règle la mémoire permise à un tampon sur ce que le processus tient déjà : dans un
    même processus, les tableaux de GeoPandas et d'un premier passage lui en retiraient."""
    with tempfile.TemporaryDirectory() as d:
        sortie = Path(d) / "resultat.pkl"
        chemins = json.dumps({k: str(v) for k, v in vars(entrees).items()})
        subprocess.run([sys.executable, __file__, "--moteur", cle, "--entrees", chemins, "--repetitions", str(repetitions), "--pickle", str(sortie)], check=True)
        with sortie.open("rb") as f:
            return pickle.load(f)


def lancer(entrees: Entrees, repetitions: int = 3, source: str = "", isoler: bool = True) -> dict:
    """Fait tourner la chaîne avec chaque moteur et rend le rapport complet (sérialisable)."""
    bruts = {cle: (_dans_un_processus if isoler else mesurer_moteur)(cle, entrees, repetitions) for cle in MOTEURS}
    resultats = {cle: {op: Mesure(*bruts[cle]["operations"][op]) for op in OPERATIONS} for cle in MOTEURS}
    avis_rg = bruts["rustgis_1"]["avis"]

    operations = []
    for op in OPERATIONS:
        g, r1, rn = (resultats[k][op] for k in ("geopandas", "rustgis_1", "rustgis"))
        tg, t1, tn = (statistics.median(m.temps) for m in (g, r1, rn))
        operations.append(
            {
                "id": op,
                "libelle": LIBELLES[op],
                "temps_s": {"geopandas": tg, "rustgis_1_coeur": t1, "rustgis_tous_coeurs": tn},
                "acceleration": {"1_coeur": tg / t1 if t1 else None, "tous_coeurs": tg / tn if tn else None},
                "comparaison": comparer(op, g.resultat, r1.resultat),
                # Les deux passages de RustGIS doivent rendre la même chose.
                "rustgis_stable": len(r1.resultat) == rn.resultat,
            }
        )
    volumes = {o["couche"]: int(o["entites"]) for o in resultats["geopandas"]["lecture"].resultat.to_dict("records")}
    total = {k: sum(statistics.median(resultats[k][op].temps) for op in OPERATIONS) for k in resultats}
    return {
        "genere_le": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "repetitions": repetitions,
        "versions": versions(),
        "machine": machine(),
        "volumes": volumes,
        "temps_total_s": {"geopandas": total["geopandas"], "rustgis_1_coeur": total["rustgis_1"], "rustgis_tous_coeurs": total["rustgis"]},
        "operations": operations,
        "geometries_invalides": bruts["geopandas"]["invalides"],
        "memoire_max_mo": {"geopandas": bruts["geopandas"]["memoire_max_mo"], "rustgis_1_coeur": bruts["rustgis_1"]["memoire_max_mo"], "rustgis_tous_coeurs": bruts["rustgis"]["memoire_max_mo"]},
        "avis_rustgis": avis_rg[:40],
    }


def _sans_nan(v):
    """JSON strict : NaN (absence de valeur côté pandas) devient null."""
    if isinstance(v, float) and v != v:
        return None
    if isinstance(v, dict):
        return {k: _sans_nan(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_sans_nan(x) for x in v]
    return v


def ecrire(rapport: dict) -> None:
    texte = json.dumps(_sans_nan(rapport), ensure_ascii=False, indent=1, default=float, allow_nan=False)
    for chemin in (RACINE / "outputs" / "resultats.json", RACINE / "docs" / "donnees.json"):
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(texte, encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--synthetique", action="store_true", help="petit jeu fictif, sans réseau")
    p.add_argument("--repetitions", type=int, default=3)
    p.add_argument("--moteur", choices=list(MOTEURS), help=argparse.SUPPRESS)
    p.add_argument("--entrees", help=argparse.SUPPRESS)
    p.add_argument("--pickle", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.moteur:  # un seul moteur, lancé par _dans_un_processus
        entrees = Entrees(**{k: Path(v) for k, v in json.loads(a.entrees).items()})
        with open(a.pickle, "wb") as f:
            pickle.dump(mesurer_moteur(a.moteur, entrees, a.repetitions), f)
        return
    if a.synthetique:
        from synthetique import fabriquer

        entrees = fabriquer(Path(tempfile.mkdtemp()))
        rapport = lancer(entrees, a.repetitions, source="Jeu fictif (src/synthetique.py)")
        print(json.dumps(rapport["temps_total_s"], indent=1))
        for o in rapport["operations"]:
            print(f"{o['id']:13s} {o['comparaison']['verdict']:11s} GeoPandas {o['temps_s']['geopandas']:.3f} s · RustGIS {o['temps_s']['rustgis_1_coeur']:.3f} s")
        return
    d = RACINE / "data"
    entrees = Entrees(d / "batiments.geojson", d / "parcelles.geojson", d / "adresses.geojson", d / "arrondissements.geojson")
    source = json.loads((d / "source.json").read_text(encoding="utf-8")) if (d / "source.json").exists() else {}
    rapport = lancer(entrees, a.repetitions, source=source)
    ecrire(rapport)
    for o in rapport["operations"]:
        print(f"{o['id']:13s} {o['comparaison']['verdict']:11s} GeoPandas {o['temps_s']['geopandas']:.2f} s · RustGIS 1 cœur {o['temps_s']['rustgis_1_coeur']:.2f} s · tous {o['temps_s']['rustgis_tous_coeurs']:.2f} s")


if __name__ == "__main__":
    main()
