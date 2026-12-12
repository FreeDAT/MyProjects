"""Données synthétiques pour faire tourner la chaîne hors ligne (le LiDAR et l'Insee ne sont joignables que dans le CI)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import donnees as D  # noqa: E402


def main() -> None:
    rng = np.random.default_rng(1)
    D.DATA.mkdir(exist_ok=True)
    D.TUILES.mkdir(exist_ok=True)
    h = pd.read_csv(Path(__file__).resolve().parents[2] / "ilots-de-chaleur-marseille" / "outputs" / "carreaux.csv.gz")
    h = h[h.commune.between(13201, 13216)].reset_index(drop=True)
    n = len(h)
    c = pd.DataFrame({"idcar_200m": [f"CRS3035RES200mN{int(y - 100)}E{int(x - 100)}" for x, y in zip(h.x, h.y)],
                      "idcar_1km": [f"CRS3035RES1000mN{int((y - 100) // 1000 * 1000)}E{int((x - 100) // 1000 * 1000)}" for x, y in zip(h.x, h.y)],
                      "i_est_200": (rng.random(n) < 0.1).astype(int), "lcog_geo": h.commune.astype(str), "ind": h["pop"].round(1)})
    c["men"] = (c.ind / 2.2).round(1)
    c["men_pauv"] = (c.men * rng.beta(2, 6, n)).round(1)
    c["ind_snv"] = c.ind * h.niveau_vie.fillna(20000)
    for k, p in {"men_1ind": 0.35, "men_prop": 0.4, "men_coll": 0.8, "men_mais": 0.2}.items():
        c[k] = (c.men * np.clip(p + rng.normal(0, 0.15, n), 0, 1)).round(1)
    for k in ["log_av45", "log_45_70", "log_70_90", "log_ap90"]:
        c[k] = (c.men * rng.uniform(0.1, 0.4, n)).round(1)
    c["log_inc"], c["log_soc"], c["men_surf"] = 0.0, (c.men * 0.2).round(1), c.men * 65
    ages = ["ind_0_3", "ind_4_5", "ind_6_10", "ind_11_17", "ind_18_24", "ind_25_39", "ind_40_54", "ind_55_64", "ind_65_79", "ind_80p"]
    part = rng.dirichlet(np.ones(10) * 5, n)
    for j, k in enumerate(ages):
        c[k] = (c.ind * part[:, j]).round(1)
    c["x3035"], c["y3035"] = h.x - 100, h.y - 100
    c["arrondissement"] = c.lcog_geo.str[:5]
    c.to_parquet(D.DATA / "carreaux.parquet", index=False)

    can = np.clip(h.ndvi.fillna(0.3) * 0.6 + rng.normal(0, 0.05, n), 0, 0.9)
    bati = np.clip(0.45 - can * 0.4 + rng.normal(0, 0.08, n), 0.01, 0.9)
    valides = np.full(n, 40_000.0)
    t = pd.DataFrame({"cle": (c.x3035.astype(np.int64) * 10_000_000 + c.y3035.astype(np.int64)), "px": 40_000.0, "valides": valides,
                      "bati": bati * valides, "arbre": can * valides, "bas": rng.uniform(0.02, 0.1, n) * valides})
    t["libre"] = valides - t.bati - t.arbre - t.bas
    t["bati_haut"] = t.bati * 0.95
    t["h_bati"] = t.bati_haut * rng.uniform(5, 25, n)
    t["h_arbre"] = t.arbre * rng.uniform(5, 12, n)
    t["tuile"] = "faux"
    t.to_parquet(D.TUILES / "0_0.parquet", index=False)
    b = pd.DataFrame({"cleabs": [f"B{i}" for i in range(5000)], "hauteur_bdtopo": rng.uniform(3, 40, 5000)})
    b["h_lidar"], b["px"], b["usage"], b["logements"] = b.hauteur_bdtopo + rng.normal(0, 2, 5000), 100, "Résidentiel", 4
    b.to_parquet(D.TUILES / "0_0_bat.parquet", index=False)
    x, y = D.VERS_2154.transform(c.x3035.to_numpy(), c.y3035.to_numpy())
    bbox = np.array([min(x) - 3000, min(y) - 3000, max(x) + 3000, max(y) + 3000])
    w, hh = int((bbox[2] - bbox[0]) / 25), int((bbox[3] - bbox[1]) / 25)
    yy = np.linspace(1, 0, hh)[:, None] * np.ones((1, w))
    z = (yy * 400 + rng.normal(0, 5, (hh, w))).astype(np.float32)
    z[yy < 0.2] = np.nan
    np.savez_compressed(D.DATA / "relief.npz", z=z, bbox=bbox)
    (D.DATA / "sources.json").write_text(json.dumps({"tuiles": 1, "echecs": []}))
    print(n, "carreaux synthétiques")


if __name__ == "__main__":
    main()
