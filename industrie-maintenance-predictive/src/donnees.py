"""Données : simulation NASA C-MAPSS de la dégradation de turboréacteurs (Saxena et al., 2008).

Quatre jeux, de 1 ou 6 régimes de vol et 1 ou 2 modes de panne : 709 moteurs suivis cycle par cycle jusqu'à la panne
(apprentissage) et 707 moteurs interrompus avant la panne, dont la durée de vie restante réelle est publiée (test).
Trois réglages de vol et 21 capteurs par cycle.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SOURCE = "https://raw.githubusercontent.com/hankroark/Turbofan-Engine-Degradation/master/CMAPSSData/{}"
JEUX = ["FD001", "FD002", "FD003", "FD004"]
COLONNES = ["moteur", "cycle", "reglage1", "reglage2", "reglage3"] + [f"s{i}" for i in range(1, 22)]


def telecharger(nom: str) -> Path:
    DATA.mkdir(exist_ok=True)
    chemin = DATA / nom
    if chemin.exists() and chemin.stat().st_size > 100:
        return chemin
    for essai in range(5):
        try:
            r = requests.get(SOURCE.format(nom), timeout=120)
            r.raise_for_status()
            chemin.write_bytes(r.content)
            return chemin
        except requests.RequestException:
            if essai == 4:
                raise
            time.sleep(5 * (essai + 1))
    return chemin


def lire(nom: str, colonnes=COLONNES) -> pd.DataFrame:
    df = pd.read_csv(telecharger(nom), sep=r"\s+", header=None)
    return df.iloc[:, : len(colonnes)].set_axis(colonnes, axis=1)


def charger() -> tuple[pd.DataFrame, pd.DataFrame]:
    app, test = [], []
    for j in JEUX:
        a, t = lire(f"train_{j}.txt"), lire(f"test_{j}.txt")
        rul = lire(f"RUL_{j}.txt", ["rul_finale"])
        a["rul"] = a.groupby("moteur").cycle.transform("max") - a.cycle
        t = t.merge(rul.assign(moteur=range(1, len(rul) + 1)), on="moteur")
        t["rul"] = t.groupby("moteur").cycle.transform("max") - t.cycle + t.rul_finale
        app.append(a.assign(jeu=j))
        test.append(t.drop(columns="rul_finale").assign(jeu=j))
    return pd.concat(app, ignore_index=True), pd.concat(test, ignore_index=True)


def controles(app: pd.DataFrame, test: pd.DataFrame) -> dict:
    cles = lambda d: d.groupby(["jeu", "moteur"]).cycle  # noqa: E731
    return {"cycles_apprentissage": int(len(app)), "cycles_test": int(len(test)),
            "moteurs_apprentissage": int(app.groupby(["jeu", "moteur"]).ngroups), "moteurs_test": int(test.groupby(["jeu", "moteur"]).ngroups),
            "valeurs_manquantes": int(app.isna().sum().sum() + test.isna().sum().sum()),
            "cycles_non_consecutifs": int((cles(app).diff().dropna() != 1).sum() + (cles(test).diff().dropna() != 1).sum()),
            "duree_de_vie_min": int(app.groupby(["jeu", "moteur"]).cycle.max().min()),
            "duree_de_vie_max": int(app.groupby(["jeu", "moteur"]).cycle.max().max())}


def main() -> None:
    app, test = charger()
    c = controles(app, test)
    if c["valeurs_manquantes"] or c["cycles_non_consecutifs"]:
        raise SystemExit(f"Contrôles en échec : {c}")
    app.to_parquet(DATA / "apprentissage.parquet", index=False)
    test.to_parquet(DATA / "test.parquet", index=False)
    (DATA / "controles.json").write_text(json.dumps(c, indent=1))
    print(c)


if __name__ == "__main__":
    main()
