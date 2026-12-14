"""Nuages de points LiDAR HD classés, dalle par dalle, pour le débroussaillement obligatoire.

Le modèle de hauteur ne voit que le dessus des arbres. Le nuage de points, lui, garde les échos qui traversent le
feuillage : broussailles sous les arbres, branches basses, végétation qui surplombe les toits. Ce sont exactement les
éléments que l'arrêté préfectoral des Bouches-du-Rhône du 15 octobre 2025 demande de supprimer dans les 50 m autour des
constructions.

Seules les dalles d'un kilomètre qui touchent la bande de 50 m autour des bâtiments situés dans le zonage des obligations
de débroussaillement sont lues. Chaque dalle (0,5 à 2 Go) est téléchargée, réduite à quelques grilles de comptage au
mètre, puis effacée.

Usage : python src/nuages.py
"""
from __future__ import annotations

import gzip
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests
from shapely.geometry import Point, box, shape
from shapely.strtree import STRtree

from donnees import BATI, COTE, DATA, ENTETES, HALO, RASTERS, RES, SOURCES, couches_wfs, decoder, lire_rasters

NUAGES = DATA / "nuages"
LAZ_LOCAUX = DATA / "laz"                 # dalles déjà présentes (tests hors ligne) : pas de téléchargement
BANDE = 50.0                              # m autour des constructions (article 1.1 de l'arrêté)
CLASSES_VEG = (3, 4, 5)                   # végétation basse, moyenne, haute
CLASSE_SOL, CLASSE_BATI = 2, 6
BRUIT = (7, 18)


def batiments_en_zone() -> list:
    """Emprises des bâtiments dont une partie est dans le zonage des obligations de débroussaillement (massifs et bande de
    200 m)."""
    zon = [shape(f["geometry"]) for f in json.loads((SOURCES / "zonage_old.geojson").read_text())["features"]]
    zon = [g.buffer(0) for g in zon if not g.is_empty]
    arbre = STRtree(zon)
    out = []
    for f in sorted(BATI.glob("*.json.gz")):
        with gzip.open(f, "rt") as fh:
            for b in json.load(fh):
                for poly in b["g"]:
                    if len(poly[0]) < 4:
                        continue
                    xs, ys = zip(*poly[0])
                    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)

                    if len(arbre.query(Point(cx, cy), predicate="intersects")):
                        out.append((b["p"].get("cleabs"), min(xs), min(ys), max(xs), max(ys)))
                    break
    uniques = {o[0]: o for o in out}
    return list(uniques.values())


def dalles_utiles(bats: list) -> list[tuple[int, int]]:
    dalles = set()
    for _, x0, y0, x1, y1 in bats:
        for i in range(int((x0 - BANDE) // COTE), int((x1 + BANDE) // COTE) + 1):
            for j in range(int((y0 - BANDE) // COTE), int((y1 + BANDE) // COTE) + 1):
                dalles.add((i, j))
    return sorted(d for d in dalles if (RASTERS / f"{d[0]}_{d[1]}.npz").exists())


def requete_dalles(couche: str, bbox: tuple) -> list[dict]:
    """Interroge le WFS des dalles de plusieurs façons (version, système de coordonnées, ordre des axes) : la première
    qui répond est retenue ; les autres échecs sont affichés une fois pour le diagnostic."""
    import requests as rq
    from donnees import VERS_WGS, WFS
    x0, y0, x1, y1 = bbox
    lo0, la0 = VERS_WGS.transform(x0, y0)
    lo1, la1 = VERS_WGS.transform(x1, y1)
    essais = [
        {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": couche, "outputFormat": "application/json",
         "srsName": "EPSG:2154", "BBOX": f"{x0},{y0},{x1},{y1},EPSG:2154", "count": 50},
        {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": couche, "outputFormat": "application/json",
         "BBOX": f"{la0},{lo0},{la1},{lo1},urn:ogc:def:crs:EPSG::4326", "count": 50},
        {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": couche, "outputFormat": "application/json",
         "BBOX": f"{lo0},{la0},{lo1},{la1},CRS:84", "count": 50},
        {"SERVICE": "WFS", "VERSION": "1.1.0", "REQUEST": "GetFeature", "TYPENAME": couche, "outputFormat": "application/json",
         "BBOX": f"{x0},{y0},{x1},{y1},EPSG:2154", "maxFeatures": 50},
    ]
    for k, par in enumerate(essais):
        try:
            r = rq.get(WFS, params=par, timeout=120, headers=ENTETES)
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                return r.json().get("features", [])
            if not getattr(requete_dalles, "vu", False):
                import re as _re
                msg = " | ".join(_re.findall(r"<ows:ExceptionText>(.*?)</ows:ExceptionText>", r.text, _re.S)) or r.text[:200]
                print(f"WFS {couche} variante {k} : {r.status_code} {msg[:300]}", flush=True)
        except Exception as e:
            if not getattr(requete_dalles, "vu", False):
                print(f"WFS variante {k} : {type(e).__name__}", flush=True)
    requete_dalles.vu = True
    return []


def adresses_dalles(dalles: list[tuple[int, int]]) -> dict:
    """Adresse de téléchargement de chaque dalle, lue dans le WFS de la Géoplateforme (le nom de la couche et de
    l'attribut varient : on prend la première valeur qui finit par .laz)."""
    # nom publié par la Géoplateforme (data.gouv.fr), complété par ce que le service annonce
    # l'IGN recommande la couche de métadonnées : tableau d'assemblage et liens vers les nuages (.copc.laz)
    couches = ["IGNF_LIDAR-HD_METADONNEE:metadata", "IGNF_NUAGES-DE-POINTS-LIDAR-HD:dalle"]
    try:
        couches += [c for c in couches_wfs("LIDAR") if c not in couches and ("DALLE" in c.upper() or "NUAGE" in c.upper())]
    except Exception as e:
        print("capacités WFS illisibles :", type(e).__name__)
    print("couches WFS des nuages de points :", couches)
    out = {}
    for c in couches:
        requete_dalles.vu = False
        vides = 0
        for i, j in dalles:
            if (i, j) in out:
                continue
            fs = requete_dalles(c, (i * COTE + 100, j * COTE + 100, i * COTE + COTE - 100, j * COTE + COTE - 100))
            vides = vides + 1 if not fs else 0
            if vides >= 3 and not out:                     # la couche ne répond pas : on passe à la suivante
                break
            if fs and not out:
                print("exemple de dalle :", {k: str(v)[:120] for k, v in fs[0]["properties"].items()})
            for ft in fs:
                url = next((v for v in ft["properties"].values() if isinstance(v, str) and v.lower().split("?")[0].endswith(".laz")), None)
                if not url:
                    continue
                g = shape(ft["geometry"]).centroid
                if abs(g.x) < 180:                                 # réponse en degrés : on repasse en Lambert-93
                    from donnees import VERS_L93
                    gx, gy = VERS_L93.transform(g.x, g.y) if abs(g.y) < 90 and abs(g.x) < 20 else VERS_L93.transform(g.y, g.x)
                else:
                    gx, gy = g.x, g.y
                nom = url.split("/")[-1]
                attendu = f"_{i:04d}_{j:04d}_"
                if attendu in nom or (int(gx // COTE) == i and int(gy // COTE) == j):
                    out[(i, j)] = url
                    break
        if len(out) == len(dalles):
            break
    if dalles and not out:
        print("exemple d'objet :", fs[:1] if 'fs' in locals() else None)
    return out


def sol_tuile(i: int, j: int) -> np.ndarray:
    mnh, mns = lire_rasters(i, j)
    c0, n = int(HALO / RES), int(COTE / RES)
    return (mns - np.nan_to_num(mnh, nan=0.0))[c0:c0 + n, c0:c0 + n]


def reduire(chemin: Path, i: int, j: int) -> dict:
    """Grilles de comptage au mètre (kilomètre de la dalle) : échos au sol, échos de végétation entre 0,5 et 2 m, entre 2
    et 3 m, au-dessus de 3 m, et échos de végétation au-dessus d'un bâtiment (classe bâtiment voisine sous l'écho)."""
    import laspy
    n = int(COTE / RES)
    sol = sol_tuile(i, j)
    x0, y1 = i * COTE, j * COTE + COTE
    g = {k: np.zeros(n * n, np.uint32) for k in ("sol", "v05_2", "v2_3", "v3", "bati", "veg_sur_bati", "tous", "nc1_3")}
    dates = set()
    with laspy.open(chemin) as f:
        try:
            dates.add(str(f.header.creation_date))
        except Exception:
            pass
        for morceau in f.chunk_iterator(5_000_000):
            x, y, z = np.asarray(morceau.x), np.asarray(morceau.y), np.asarray(morceau.z)
            cl = np.asarray(morceau.classification)
            c = ((x - x0) / RES).astype(np.int64)
            r = ((y1 - y) / RES).astype(np.int64)
            ok = (c >= 0) & (c < n) & (r >= 0) & (r < n) & ~np.isin(cl, BRUIT)
            c, r, z, cl = c[ok], r[ok], z[ok], cl[ok]
            k = r * n + c
            hs = z - sol.ravel()[k]
            veg = np.isin(cl, CLASSES_VEG)
            for nom, m in (("tous", np.ones_like(veg)), ("sol", cl == CLASSE_SOL), ("bati", cl == CLASSE_BATI),
                           ("v05_2", veg & (hs >= 0.5) & (hs < 2)), ("v2_3", veg & (hs >= 2) & (hs < 3)), ("v3", veg & (hs >= 3)),
                           # échos non classés de 1 à 2,8 m : surtout des véhicules (ils sont exclus des modèles de surface de l'IGN)
                           ("nc1_3", (cl == 1) & (hs >= 1.0) & (hs < 2.8))):
                g[nom] += np.bincount(k[m], minlength=n * n).astype(np.uint32)
    # végétation au-dessus d'un toit : un pixel où le LiDAR voit à la fois du bâti et de la végétation haute
    g["veg_sur_bati"] = np.where((g["bati"] > 0) & (g["v3"] > 0), g["v3"], 0).astype(np.uint32)
    out = {k: np.minimum(v, 65535).astype(np.uint16).reshape(n, n) for k, v in g.items()}
    out["date"] = np.array(sorted(dates))
    return out


def traiter_dalle(i: int, j: int, url: str | None) -> str:
    cible = NUAGES / f"{i}_{j}.npz"
    if cible.exists():
        with np.load(cible) as d:
            if "nc1_3" in d.files:
                return "déjà fait"
    local = LAZ_LOCAUX / f"{i}_{j}.laz"
    tmp = NUAGES / f"{i}_{j}.laz.tmp"
    try:
        if local.exists():
            chemin = local
        else:
            if not url:
                return "adresse inconnue"
            for essai in range(4):
                try:
                    with requests.get(url, stream=True, timeout=900, headers=ENTETES) as r:
                        r.raise_for_status()
                        with open(tmp, "wb") as fh:
                            shutil.copyfileobj(r.raw, fh, 1 << 22)
                    break
                except requests.RequestException as e:
                    if essai == 3:
                        raise
                    time.sleep(15 * (essai + 1))
            chemin = tmp
        taille = chemin.stat().st_size
        grilles = reduire(chemin, i, j)
        np.savez_compressed(cible, **grilles)
        return f"{taille / 1e9:.2f} Go, {int(grilles['tous'].sum()) / 1e6:.0f} M d'échos"
    finally:
        tmp.unlink(missing_ok=True)


def main() -> None:
    NUAGES.mkdir(parents=True, exist_ok=True)
    if not (SOURCES / "zonage_old.geojson").exists():
        print("zonage des obligations de débroussaillement absent : rien à faire")
        return
    bats = batiments_en_zone()
    dalles = dalles_utiles(bats)
    print(f"{len(bats):,} bâtiments dans le zonage ; {len(dalles)} dalles LiDAR à lire", flush=True)
    def faite(d):
        f = NUAGES / f"{d[0]}_{d[1]}.npz"
        if not f.exists():
            return False
        with np.load(f) as z:
            return "nc1_3" in z.files
    a_faire = [d for d in dalles if not faite(d)]
    distantes = [d for d in a_faire if not (LAZ_LOCAUX / f"{d[0]}_{d[1]}.laz").exists()]
    adresses = adresses_dalles(distantes) if distantes else {}
    t0, echecs = time.time(), []
    with ThreadPoolExecutor(3) as ex:
        futurs = {ex.submit(traiter_dalle, i, j, adresses.get((i, j))): (i, j) for i, j in a_faire}
        for k, fu in enumerate(futurs, 1):
            i, j = futurs[fu]
            try:
                msg = fu.result()
            except Exception as e:
                msg = f"échec : {type(e).__name__} : {str(e)[:120]}"
                echecs.append([i, j])
            if k % 10 == 0 or k == len(futurs) or "échec" in msg:
                print(f"{k}/{len(futurs)} ({i}, {j}) {msg} ({(time.time() - t0) / 60:.1f} min)", flush=True)
    faites = sorted(p.stem for p in NUAGES.glob("*.npz"))
    (NUAGES / "nuages.json").write_text(json.dumps({"dalles_utiles": len(dalles), "lues": len(faites), "echecs": echecs,
                                                    "batiments_en_zone": len(bats), "date": time.strftime("%Y-%m-%d")}))
    (DATA / "manifeste_nuages.txt").write_text("\n".join(f"{p.name} {p.stat().st_size}" for p in sorted(NUAGES.glob("*.npz"))))


if __name__ == "__main__":
    main()
