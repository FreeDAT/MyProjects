"""Exploitation simulée : les 300 demandes de l'échantillon test passent par l'API réelle.

1. Migration de la base (Alembic), démarrage de l'API, envoi des demandes (latences mesurées).
2. Rejeu de chaque décision avec ses artefacts d'origine : tout doit être identique.
3. Simulation de la politique candidate v2 sur le journal : matrice de bascule.
4. Comparaison des deux politiques avec les issues réelles connues (bons et mauvais payeurs).

Usage : python src/simuler.py         (BASE_URL pour PostgreSQL, SQLite sinon)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from moteur import api, config  # noqa: E402
from moteur.decision import decider  # noqa: E402
from moteur.politique import Politique  # noqa: E402
from moteur.scorecard import Grille  # noqa: E402
from moteur.variables import CATEGORIES, LIBELLES  # noqa: E402

DEC = {"X-Cle-API": config.CLES["decision"]}
AUD = {"X-Cle-API": config.CLES["audit"]}


def bilan(issues: list[str], mauvais: np.ndarray) -> dict:
    i = np.array(issues)
    acc = i == "accord"
    return {"taux_accord": float(acc.mean()), "taux_etude": float((i == "etude").mean()), "taux_refus": float((i == "refus").mean()),
            "taux_defaut_accordes": float(mauvais[acc].mean()) if acc.any() else None,
            "mauvais_accordes": int((acc & (mauvais == 1)).sum()), "bons_non_accordes": int((~acc & (mauvais == 0)).sum()),
            "cout": int((acc & (mauvais == 1)).sum() * 5 + (~acc & (mauvais == 0)).sum())}


def main() -> None:
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient

    url = os.environ.get("BASE_URL") or f"sqlite:///{ROOT / 'data' / 'simulation.db'}"
    if url.startswith("sqlite"):
        Path(url.removeprefix("sqlite:///")).unlink(missing_ok=True)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["url"] = url
    command.upgrade(cfg, "head")
    api.demarrer(url)

    test = pd.read_csv(ROOT / "data" / "test.csv")
    mauvais = test["mauvais"].to_numpy()
    champs = list(api.Demande.model_fields)
    ids, latences, issues = [], [], []
    with TestClient(api.app) as c:
        for k, r in enumerate(test.to_dict(orient="records")):
            corps = {f: (CATEGORIES[f][r[f]] if f in CATEGORIES else r[f]) for f in champs if f in r}
            corps["reference_client"] = f"TEST-{k:04d}"
            t0 = time.perf_counter()
            rep = c.post("/decisions", json=corps, headers=DEC)
            latences.append((time.perf_counter() - t0) * 1000)
            rep.raise_for_status()
            ids.append(rep.json()["id"]); issues.append(rep.json()["issue"])
        rejeux = [c.post(f"/decisions/{i}/rejeu", headers=AUD).json()["identique"] for i in ids]
        sim = c.post("/simulations", json={"politique_candidate": "politique-v2"}, headers=AUD).json()
        stats = c.get("/statistiques", headers=AUD).json()
        k_ex = next((k for k, x in enumerate(issues) if x == "etude"), 0)      # une décision en étude montre score, motifs et règles
        exemple = c.get(f"/decisions/{ids[k_ex]}", headers=AUD).json()
        exemple["demande"] = {f: (CATEGORIES[f][v] if f in CATEGORIES else v) for f, v in test.iloc[k_ex].items() if f in champs}

    v2 = Politique(yaml.safe_load((ROOT / "politiques" / "politique-v2.yml").read_text()))
    grille = api.etat.grille
    issues_v2 = [decider({f: r[f] for f in champs if f in r}, grille, v2)["issue"] for r in test.to_dict(orient="records")]

    resultat = {
        "demandes": len(test), "rejeux_identiques": int(sum(rejeux)), "rejeux": len(rejeux),
        "latence_client_ms": {"p50": float(np.percentile(latences, 50)), "p95": float(np.percentile(latences, 95)), "max": float(np.max(latences))},
        "latence_serveur_ms": {"p50": stats["duree_ms_p50"], "p95": stats["duree_ms_p95"]},
        "base": "PostgreSQL" if url.startswith("postgresql") else "SQLite",
        "politiques": {"politique-v1": bilan(issues, mauvais), "politique-v2": bilan(issues_v2, mauvais)},
        "simulation_api": sim,
    }
    OUT = ROOT / "outputs"
    OUT.mkdir(exist_ok=True)
    (OUT / "simulation.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=1))
    carte = json.loads((OUT / "carte_modele.json").read_text())
    politiques = {p.stem: yaml.safe_load(p.read_text()) for p in sorted((ROOT / "politiques").glob("*.yml"))}
    docs = ROOT / "docs"
    (docs / "openapi.json").write_text(json.dumps(api.app.openapi(), ensure_ascii=False, indent=1))
    (docs / "donnees.json").write_text(json.dumps({
        "carte": carte, "simulation": resultat, "politiques": politiques, "exemple": exemple, "libelles": LIBELLES,
        "grille": {"version": grille.version, "empreinte": grille.empreinte, "echelle": grille.contenu["echelle"],
                   "variables": {v: [{"libelle": c["libelle"], "points": c["points"]} for c in d["classes"]] for v, d in grille.variables.items()}},
        "routes": [{"methode": m.upper(), "chemin": p, "resume": o.get("summary", "")} for p, ops in api.app.openapi()["paths"].items() for m, o in ops.items()],
    }, ensure_ascii=False, separators=(",", ":"), default=float))
    print(json.dumps({k: v for k, v in resultat.items() if k != "simulation_api"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
