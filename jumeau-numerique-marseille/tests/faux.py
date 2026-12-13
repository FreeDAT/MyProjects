"""Petit monde de synthèse pour faire tourner toute la chaîne hors ligne : quatre tuiles d'un kilomètre autour de
Saint-Mauront (3e arrondissement), avec les vraies emprises de bâtiments du jumeau détaillé et un relief, des arbres,
une météo, un réseau de transport et des emplois inventés. Les services de l'IGN, de l'Insee et de PVGIS ne sont
joignables que dans GitHub Actions.

Usage : python tests/faux.py
"""
import gzip
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw
from shapely.geometry import shape


def ndimage_zoom(a, k):
    return np.kron(a, np.ones((k, k), bool))

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import donnees as D  # noqa: E402
from batiments import position_soleil  # noqa: E402

RACINE = Path(__file__).resolve().parents[2]
X0, Y0, X1, Y1 = 892_000, 6_248_000, 894_000, 6_250_000          # quatre tuiles
VERS_3035 = D.Transformer.from_crs("EPSG:2154", "EPSG:3035", always_xy=True)
VERS_L93_DE_3035 = D.Transformer.from_crs("EPSG:3035", "EPSG:2154", always_xy=True)


def rect_wgs(x0, y0, x1, y1):
    lo, la = D.VERS_WGS.transform([x0, x1, x1, x0, x0], [y0, y0, y1, y1, y0])
    return [[round(a, 6), round(b, 6)] for a, b in zip(lo, la)]


def main() -> None:
    rng = np.random.default_rng(3)
    for d in (D.SOURCES, D.RASTERS, D.BATI):
        d.mkdir(parents=True, exist_ok=True)
    (D.DATA / "commune.geojson").write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": {
        "type": "Polygon", "coordinates": [rect_wgs(X0 + 100, Y0 + 100, X1 - 50, Y1 - 50)]}}))
    (D.SOURCES / "arrondissements.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"code": "13203"}, "geometry": {"type": "Polygon", "coordinates": [rect_wgs(X0, Y0, 893_100, Y1)]}},
        {"type": "Feature", "properties": {"code": "13214"}, "geometry": {"type": "Polygon", "coordinates": [rect_wgs(893_100, Y0, X1, Y1)]}}]}))

    # bâtiments réels du jumeau détaillé, ramenés en Lambert-93
    reels = json.loads((RACINE / "jumeau-soleil-chaleur-marseille" / "docs" / "batiments.geojson").read_text())["features"]
    feats = []
    usages = ["Résidentiel"] * 7 + ["Commercial et services", "Industriel", "Indifférencié"]
    for k, f in enumerate(reels):
        g = D.vers_l93(shape(f["geometry"]))
        polys = [[[[round(x, 2), round(y, 2)] for x, y in p.exterior.coords]] for p in (g.geoms if hasattr(g, "geoms") else [g])]
        u = usages[rng.integers(len(usages))]
        log = int(max(1, f["properties"]["s"] * f["properties"]["h"] / 300)) if u == "Résidentiel" and rng.random() < 0.8 else None
        feats.append({"p": {"cleabs": f"BATIMENT{k:010d}", "nature": "Indifférenciée", "usage_1": u, "usage_2": None, "construction_legere": False,
                            "etat_de_l_objet": "En service", "date_d_apparition": f"{int(rng.integers(1880, 2020))}-01-01", "nombre_de_logements": log,
                            "nombre_d_etages": int(max(1, f["properties"]["h"] // 3)), "materiaux_de_la_toiture": "10", "hauteur": f["properties"]["h"],
                            "altitude_minimale_sol": 20.0, "altitude_maximale_toit": 20.0 + f["properties"]["h"]}, "g": polys})

    # monde à 1 m : relief en pente douce, bâtiments à toit plat, arbres en disques
    marge = D.HALO
    w, h = X1 - X0 + 2 * marge, Y1 - Y0 + 2 * marge
    xx = X0 - marge + np.arange(w) + 0.5
    yy = Y1 + marge - np.arange(h) - 0.5
    sol = (20 + 0.01 * (xx[None, :] - X0) + 0.02 * (yy[:, None] - Y0)).astype(np.float32)
    img = Image.new("F", (w, h), 0.0)
    dr = ImageDraw.Draw(img)
    for f in feats:
        for poly in f["g"]:
            dr.polygon([(x - (X0 - marge), (Y1 + marge) - y) for x, y in poly[0]], fill=float(f["p"]["hauteur"]))
    mnh = np.asarray(img, dtype=np.float32).copy()
    bati = mnh > 0
    arbres = Image.new("F", (w, h), 0.0)
    da = ImageDraw.Draw(arbres)
    for _ in range(9000):
        cx, cy, r = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(2, 5)
        da.ellipse([cx - r, cy - r, cx + r, cy + r], fill=float(rng.uniform(3.5, 14)))
    a = np.asarray(arbres, dtype=np.float32)
    mnh = np.where(bati, mnh, a)
    mnh += np.where(~bati & (a == 0) & (rng.random((h, w)) < 0.08), rng.uniform(0.6, 2.0, (h, w)), 0).astype(np.float32)
    # deux parkings de surface, vidés de leurs arbres, avec des voitures garées en files (2 × 5 m, 0,5 m d'écart)
    parkings = [(892_300, 6_248_300, 892_380, 6_248_350, 120), (893_620, 6_248_420, 893_680, 6_248_460, 60)]
    for px0, py0, px1, py1, cap in parkings:
        r0, r1 = int((Y1 + marge) - py1), int((Y1 + marge) - py0)
        q0, q1 = int(px0 - (X0 - marge)), int(px1 - (X0 - marge))
        mnh[r0:r1, q0:q1] = np.where(bati[r0:r1, q0:q1], mnh[r0:r1, q0:q1], 0.0)
        for rr in range(r0 + 3, r1 - 5, 12):
            for cc in range(q0 + 2, q1 - 2, 3):
                if rng.random() < 0.7 and not bati[rr:rr + 5, cc:cc + 2].any():
                    mnh[rr:rr + 5, cc:cc + 2] = 1.5
    mns = sol + mnh
    # indice de végétation de l'orthophoto infrarouge : arbres et pelouses verts, toits et bitume non ; quelques mâts de 9 m
    herbe = ndimage_zoom(rng.random((h // 40 + 1, w // 40 + 1)) < 0.3, 40)[:h, :w]
    for _ in range(300):
        cx, cy = int(rng.uniform(5, w - 5)), int(rng.uniform(5, h - 5))
        if not bati[cy - 3:cy + 4, cx - 3:cx + 4].any():
            mnh[cy - 1:cy + 2, cx - 1:cx + 2] = 9.0
            a = a.copy(); a[cy - 1:cy + 2, cx - 1:cx + 2] = -1.0
    ndvi = np.where(bati, 4, np.where(a > 0, 55, np.where(a < 0, 2, np.where(herbe, 45, 3)))) + rng.normal(0, 6, (h, w))
    ndvi = np.clip(np.round(ndvi), -100, 100).astype(np.int8)
    mns = sol + mnh
    for i in range(X0 // 1000, X1 // 1000):
        for j in range(Y0 // 1000, Y1 // 1000):
            bx = D.boite_tuile(i, j)
            c0, r0 = int(bx[0] - (X0 - marge)), int((Y1 + marge) - bx[3])
            np.savez_compressed(D.RASTERS / f"{i}_{j}.npz", mnh=D.coder(mnh[r0:r0 + D.N, c0:c0 + D.N]), mns=D.coder(mns[r0:r0 + D.N, c0:c0 + D.N], 100.0))
            np.savez_compressed(D.RASTERS / f"{i}_{j}_irc.npz", ndvi=ndvi[r0:r0 + D.N, c0:c0 + D.N])
            dedans = [f for f in feats if any(bx[0] <= x <= bx[2] and bx[1] <= y <= bx[3] for x, y in f["g"][0][0])]
            with gzip.open(D.BATI / f"{i}_{j}.json.gz", "wt") as f:
                json.dump(dedans, f)

    # relief lointain à 50 m, avec une colline au nord
    bb = np.array([X0 - 15_000, Y0 - 15_000, X1 + 15_000, Y1 + 15_000], float)
    n = int((bb[2] - bb[0]) / 50)
    gx, gy = np.meshgrid(bb[0] + 50 * (np.arange(n) + 0.5), bb[3] - 50 * (np.arange(n) + 0.5))
    z = 20 + 0.01 * (gx - X0) + 0.02 * np.clip(gy - Y0, -2000, 4000) + 350 * np.exp(-((gx - 893_000) ** 2 + (gy - 6_256_000) ** 2) / 2500 ** 2)
    z[gy < 6_240_000] = 0
    np.savez_compressed(D.SOURCES / "relief.npz", z=z.astype(np.float32), bbox=bb, mer=gy < 6_240_000)

    # année type : ciel clair atténué au hasard
    t = pd.date_range("2025-01-01 00:30", "2025-12-31 23:30", freq="h", tz="UTC")
    az, el = position_soleil(pd.DatetimeIndex(t), *D.CENTRE)
    s = np.sin(np.radians(np.maximum(el, 0)))
    ciel = rng.choice([1.0, 0.75, 0.3], size=len(t), p=[0.6, 0.25, 0.15])
    dni = np.where(el > 0, 900 * s ** 0.25 * ciel, 0)
    dhi = np.where(el > 0, 60 + 140 * s * (1.3 - ciel), 0) * (el > 0)
    pd.DataFrame({"time(UTC)": t.strftime("%Y%m%d:%H%M"), "G(h)": dni * s + dhi, "Gb(n)": dni, "Gd(h)": dhi}).to_csv(D.SOURCES / "tmy.csv", index=False)
    (D.SOURCES / "pvgis_reference.json").write_text(json.dumps({"horizontal": {"E_y": 1290.0, "H(i)_y": 1691.25}}))

    # carreaux de l'Insee
    ex, ny = VERS_3035.transform([X0, X1, X0, X1], [Y0, Y0, Y1, Y1])
    lignes = []
    for x in np.arange(np.floor(min(ex) / 200) * 200, max(ex), 200):
        for y in np.arange(np.floor(min(ny) / 200) * 200, max(ny), 200):
            lx, ly = VERS_L93_DE_3035.transform(x + 100, y + 100)
            if not (X0 + 100 <= lx <= X1 - 50 and Y0 + 100 <= ly <= Y1 - 50) or rng.random() < 0.12:
                continue
            ind = float(rng.integers(15, 900))
            men = ind / 2.2
            ages = rng.dirichlet(np.ones(10) * 4) * ind
            lignes.append({"idcar_200m": f"CRS3035RES200mN{int(y)}E{int(x)}", "idcar_1km": f"CRS3035RES1000mN{int(y // 1000 * 1000)}E{int(x // 1000 * 1000)}",
                           "i_est_200": int(rng.random() < 0.1), "lcog_geo": "13203" if lx < 893_100 else "13214", "ind": ind, "men": men,
                           "men_pauv": men * rng.beta(2, 5), "men_1ind": men * 0.4, "men_5ind": men * 0.05, "men_prop": men * rng.uniform(0.1, 0.7),
                           "men_fmp": men * 0.1, "ind_snv": ind * rng.uniform(12_000, 30_000), "men_surf": men * 60, "men_coll": men * rng.uniform(0.5, 1),
                           "men_mais": men * 0.1, "log_av45": men * rng.uniform(0.1, 0.7), "log_45_70": men * 0.2, "log_70_90": men * 0.2,
                           "log_ap90": men * 0.1, "log_inc": 0.0, "log_soc": men * rng.uniform(0, 0.5),
                           **{k: v for k, v in zip(["ind_0_3", "ind_4_5", "ind_6_10", "ind_11_17", "ind_18_24", "ind_25_39", "ind_40_54", "ind_55_64",
                                                    "ind_65_79", "ind_80p"], ages)}, "x3035": float(x), "y3035": float(y)})
    c = pd.DataFrame(lignes)
    c["arrondissement"] = c["lcog_geo"]
    c.to_parquet(D.SOURCES / "carreaux.parquet", index=False)

    # température de surface : champ lisse à 30 m
    bx = (X0 - 600, Y0 - 600, X1 + 600, Y1 + 600)
    nl = int((bx[2] - bx[0]) / 30)
    gx, gy = np.meshgrid(bx[0] + 30 * (np.arange(nl) + 0.5), bx[3] - 30 * (np.arange(nl) + 0.5))
    lst = 2.5 * np.sin((gx - X0) / 700) + 1.5 * np.cos((gy - Y0) / 500) + rng.normal(0, 0.3, gx.shape)
    np.savez_compressed(D.SOURCES / "lst.npz", ecart=lst.astype(np.float32), bbox=np.array(bx, float), scenes=12, dates=np.array(["2024-07-14"]))

    # espaces verts
    parc = {"type": "Polygon", "coordinates": [[[892_900, 6_249_000], [893_050, 6_249_000], [893_050, 6_249_120], [892_900, 6_249_120], [892_900, 6_249_000]]]}
    bois = {"type": "Polygon", "coordinates": [[[893_500, 6_249_600], [893_900, 6_249_600], [893_900, 6_249_900], [893_500, 6_249_900], [893_500, 6_249_600]]]}
    (D.SOURCES / D.FICHIER_EV).write_text(json.dumps({"source": "synthèse", "date": "2026-01-01", "parcs": [parc], "nature": [bois]}))

    # emplois
    ne = 400
    tr = rng.choice(list(D.TRANCHES), size=ne, p=np.array([40, 25, 12, 9, 7, 3, 2, 0.8, 0.6, 0.3, 0.15, 0.1, 0.03, 0.02]) / 100)
    e = pd.DataFrame({"siret": [f"{k:014d}" for k in range(ne)], "tranche": tr, "commune": "13203", "naf": "47.11B",
                      "x": rng.normal(893_000, 450, ne).clip(X0 + 150, X1 - 150), "y": rng.normal(6_249_000, 450, ne).clip(Y0 + 150, Y1 - 150)})
    e["bas"], e["haut"] = e["tranche"].map(lambda v: D.TRANCHES[v][0]), e["tranche"].map(lambda v: D.TRANCHES[v][1])
    e["milieu"] = (e["bas"] + e["haut"]) / 2
    e.to_parquet(D.SOURCES / "emplois.parquet", index=False)

    # réseau de transport : un métro est-ouest, un tram nord-sud, un bus en diagonale
    arrets, st, trips, routes = [], [], [], []
    lignes_tc = {"M1": (1, [(X0 + 150 + 350 * k, 6_249_000) for k in range(6)], 240), "T2": (0, [(893_000, Y0 + 200 + 300 * k) for k in range(6)], 360),
                 "B31": (3, [(X0 + 200 + 280 * k, Y0 + 250 + 280 * k) for k in range(6)], 600)}
    for nom, (mode, pts, intervalle) in lignes_tc.items():
        routes.append({"route_id": nom, "route_short_name": nom, "route_type": mode})
        for k, (x, y) in enumerate(pts):
            lo, la = D.VERS_WGS.transform(x, y)
            arrets.append({"stop_id": f"{nom}_{k}", "stop_name": f"{nom} arrêt {k}", "stop_lat": la, "stop_lon": lo, "location_type": 0})
        for sens in (0, 1):
            ordre = list(range(len(pts)))[::1 if sens == 0 else -1]
            for dep in range(6 * 3600, 10 * 3600, intervalle):
                tid = f"{nom}_{sens}_{dep}"
                trips.append({"route_id": nom, "service_id": "SEM", "trip_id": tid, "direction_id": sens})
                for rang, k in enumerate(ordre):
                    tt = dep + rang * (60 if mode == 1 else 100)
                    hh = f"{tt // 3600:02d}:{tt % 3600 // 60:02d}:{tt % 60:02d}"
                    st.append({"trip_id": tid, "arrival_time": hh, "departure_time": hh, "stop_id": f"{nom}_{k}", "stop_sequence": rang})
    cal = pd.DataFrame([{"service_id": "SEM", "monday": 1, "tuesday": 1, "wednesday": 1, "thursday": 1, "friday": 1, "saturday": 0, "sunday": 0,
                         "start_date": "20260101", "end_date": "20271231"}])
    with zipfile.ZipFile(D.SOURCES / "rtm_gtfs.zip", "w") as z:
        for nom, d in (("stops.txt", pd.DataFrame(arrets)), ("routes.txt", pd.DataFrame(routes)), ("trips.txt", pd.DataFrame(trips)),
                       ("stop_times.txt", pd.DataFrame(st)), ("calendar.txt", cal)):
            tampon = io.StringIO()
            d.to_csv(tampon, index=False)
            z.writestr(nom, tampon.getvalue())
    # volet territoires : parkings, plans inclinés de PVGIS, zonage du débroussaillement, cours d'eau, occupation du sol
    D.ecrire_geojson([{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[a, b], [c_, b], [c_, d], [a, d], [a, b]]]},
                       "properties": {"osm": f"w{k}", "capacity": str(cap), "parking": "surface", "access": "yes", "name": f"Parking {k}"}}
                      for k, (a, b, c_, d, cap) in enumerate(parkings)], D.SOURCES / "parkings.geojson")
    (D.SOURCES / "pvgis_incline.json").write_text(json.dumps({"sud_30": {"E_y": 1520.0, "H(i)_y": 1990.0}, "est_30": {"E_y": 1230.0, "H(i)_y": 1610.0},
                                                             "ouest_30": {"E_y": 1240.0, "H(i)_y": 1620.0}}))
    zone = shape(bois).buffer(200)
    D.ecrire_geojson([{"type": "Feature", "geometry": json.loads(json.dumps(zone.__geo_interface__)), "properties": {"type_zonage": "massif + 200 m"}}],
                     D.SOURCES / "zonage_old.geojson")
    D.ecrire_geojson([{"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[893_950, 6_249_950], [893_000, 6_249_000], [892_050, 6_248_050]]},
                       "properties": {"nature": "Ruisseau", "persistance": "Intermittent", "fictif": False}}], D.SOURCES / "hydrographie.geojson")
    ob = D.boite_commune(200.0)
    ow, oh = int(np.ceil((ob[2] - ob[0]) / 10)), int(np.ceil((ob[3] - ob[1]) / 10))
    base = np.where(rng.random((oh, ow)) < 0.6, 7, 11).astype(np.uint8)
    couches = []
    for k in range(7):
        base = np.where((base == 11) & (rng.random((oh, ow)) < 0.01), 7, base)
        couches.append(base.copy())
    np.savez_compressed(D.SOURCES / "occupation_annuelle.npz", classes=np.array(couches), annees=np.arange(2017, 2024),
                        bbox=np.array([ob[0], ob[1], ob[0] + 10 * ow, ob[1] + 10 * oh]))
    (D.SOURCES / "conso_enaf.json").write_text(json.dumps({"idcom": "13055", **{f"naf{a % 100:02d}art{(a + 1) % 100:02d}": str(30000 + 1000 * k)
                                                                              for k, a in enumerate(range(2011, 2024))}}))
    # nuages de points classés des dalles qui touchent le zonage : sol, bâti, houppiers et broussailles sous les arbres
    import laspy
    laz = D.DATA / "laz"
    laz.mkdir(exist_ok=True)
    for i in range(X0 // 1000, X1 // 1000):
        for j in range(Y0 // 1000, Y1 // 1000):
            if not zone.buffer(50).intersects(shape({"type": "Polygon", "coordinates": [[[i * 1000, j * 1000], [i * 1000 + 1000, j * 1000],
                                                                                        [i * 1000 + 1000, j * 1000 + 1000], [i * 1000, j * 1000 + 1000], [i * 1000, j * 1000]]]})):
                continue
            r0, q0 = int((Y1 + marge) - (j * 1000 + 1000)), int(i * 1000 - (X0 - marge))
            hz, sl, bt = mnh[r0:r0 + 1000, q0:q0 + 1000], sol[r0:r0 + 1000, q0:q0 + 1000], bati[r0:r0 + 1000, q0:q0 + 1000]
            rr, cc = np.mgrid[0:1000, 0:1000]
            xs, ys = i * 1000 + cc + 0.5, j * 1000 + 1000 - rr - 0.5
            arbre_px = ~bt & (hz >= 3)
            sous_bois = arbre_px & (rng.random(hz.shape) < 0.35)        # broussailles sous un tiers des arbres
            px_ = [(xs[~bt], ys[~bt], sl[~bt], 2), (xs[bt], ys[bt], (sl + hz)[bt], 6), (xs[arbre_px], ys[arbre_px], (sl + hz)[arbre_px], 5),
                   (xs[sous_bois], ys[sous_bois], (sl + 1.2)[sous_bois], 4)]
            X = np.concatenate([p[0] for p in px_]); Y = np.concatenate([p[1] for p in px_]); Z = np.concatenate([p[2] for p in px_])
            C = np.concatenate([np.full(len(p[0]), p[3], np.uint8) for p in px_])
            entete = laspy.LasHeader(point_format=6, version="1.4")
            entete.scales = np.array([0.01, 0.01, 0.01]); entete.offsets = np.array([i * 1000.0, j * 1000.0, 0.0])
            nuage = laspy.LasData(entete)
            nuage.x, nuage.y, nuage.z, nuage.classification = X, Y, Z, C
            nuage.write(laz / f"{i}_{j}.laz")
    (D.SOURCES / "etat.json").write_text(json.dumps({"synthese": "ok"}))
    (D.RASTERS / "tuiles.json").write_text(json.dumps({"tuiles": 4, "telechargees": 4, "echecs": [], "date": "2026-01-01", "infrarouge": 4}))
    print(f"{len(feats)} bâtiments, {len(c)} carreaux, {len(e)} établissements, {len(st)} passages d'horaires")


if __name__ == "__main__":
    main()
