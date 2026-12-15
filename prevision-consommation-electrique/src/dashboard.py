"""Génère le tableau de bord interactif docs/index.html à partir des prévisions du backtest.

Usage : python src/dashboard.py   (après src/prevision.py)
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


def main() -> None:
    r = pd.read_csv(OUT / "previsions_backtest.csv.gz", index_col=0)
    r.index = pd.to_datetime(r.index, utc=True).tz_convert("Europe/Paris")
    r = r.dropna().tz_convert("UTC")
    r = r[~r.index.duplicated()].reindex(pd.date_range(r.index[0], r.index[-1], freq="h"))
    conv = lambda s: [None if pd.isna(v) else int(round(v / 10)) for v in s]
    cles = json.loads((OUT / "indicateurs.json").read_text(encoding="utf-8"))
    payload = {
        "debut_ms": int(r.index[0].timestamp() * 1000), "n": len(r),
        "reel": conv(r["consommation"]), "rte": conv(r["prevision_j1"]), "modele": conv(r["prevision_modele"]),
        "mape": cles["mape_par_annee"], "thermo": cles["thermosensibilite_hiver"],
        "pointes": cles["pointe_annuelle_MW"], "prix": cles["hypothese_prix_ecart_eur_mwh"],
    }
    html = (ROOT / "src" / "dashboard_template.html").read_text(encoding="utf-8")
    (ROOT / "docs").mkdir(exist_ok=True)
    sortie = ROOT / "docs" / "index.html"
    sortie.write_text(html.replace("/*__DONNEES__*/null", json.dumps(payload, ensure_ascii=False)), encoding="utf-8")
    print("Tableau de bord :", sortie, f"({sortie.stat().st_size / 1e6:.1f} Mo)")


if __name__ == "__main__":
    main()
