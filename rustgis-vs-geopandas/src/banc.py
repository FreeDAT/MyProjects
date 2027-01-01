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
import gc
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
from moteurs import LIBELLES, OPERATIONS, Entrees, MoteurGeoPandas, MoteurRustGIS  # noqa: E402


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


def lancer(entrees: Entrees, repetitions: int = 3, source: str = "") -> dict:
    """Fait tourner la chaîne et rend le rapport complet (dictionnaire sérialisable)."""
    gp = MoteurGeoPandas(entrees)
    rg1 = MoteurRustGIS(entrees, threads=1)
    resultats = {"geopandas": {}, "rustgis_1": {}, "rustgis": {}}
    for op in OPERATIONS:
        resultats["geopandas"][op] = gp.mesurer(op, repetitions)
        resultats["rustgis_1"][op] = rg1.mesurer(op, repetitions)
    avis_rg = [t for t, erreur in rg1.session.notices()]
    rg1.session.run("gp.threads", threads=None)
    rg1.fermer()
    del rg1
    gc.collect()
    rgn = MoteurRustGIS(entrees)
    for op in OPERATIONS:
        resultats["rustgis"][op] = rgn.mesurer(op, repetitions)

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
                "rustgis_stable": len(r1.resultat) == len(rn.resultat),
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
        "geometries_invalides": gp.invalides(),
        "avis_rustgis": avis_rg[:40],
    }


def ecrire(rapport: dict) -> None:
    texte = json.dumps(rapport, ensure_ascii=False, indent=1, default=float)
    for chemin in (RACINE / "outputs" / "resultats.json", RACINE / "docs" / "donnees.json"):
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(texte, encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--synthetique", action="store_true", help="petit jeu fictif, sans réseau")
    p.add_argument("--repetitions", type=int, default=3)
    a = p.parse_args()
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
