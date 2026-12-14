"""Évaluation de l'agent sur le jeu annoté `evaluation/questions.yml`.

Pour chaque question : la requête produite est-elle exactement celle attendue (métriques, dimensions,
filtres, tri, ordre, limite) ? Les questions hors périmètre sont-elles refusées ? La requête s'exécute-t-elle ?

Usage : python src/evaluer.py      (après dbt build)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent import BASE, Agent, normaliser  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "evaluation" / "questions.yml"
DEFAUTS = {"dimensions": [], "filtres": {}, "tri": None, "ordre": "desc", "limite": None, "min_ventes": None}


def attendu_complet(a: dict, derniere: int) -> dict:
    r = DEFAUTS | a
    r["filtres"] = {k: (derniere if v == "DERNIERE" else v) for k, v in r["filtres"].items()}
    return r


def comparer(obtenu: dict, attendu: dict) -> list[str]:
    ecarts = []
    for k in ["metriques", "dimensions", "tri", "ordre", "limite", "min_ventes"]:
        o, a = obtenu.get(k), attendu.get(k)
        if k == "dimensions":
            o, a = sorted(o or []), sorted(a or [])
        if o != a:
            ecarts.append(f"{k} : obtenu {o}, attendu {a}")
    fo, fa = obtenu.get("filtres", {}), attendu.get("filtres", {})
    # les noms de lieux sont comparés sans accents ni tirets : DVF écrit « Aix en Provence » ou « Saint-Etienne »
    un = lambda x: normaliser(x) if isinstance(x, str) else x  # noqa: E731
    norm = lambda v: sorted(un(x) for x in v) if isinstance(v, list) else un(v)  # noqa: E731
    if {k: norm(v) for k, v in fo.items()} != {k: norm(v) for k, v in fa.items()}:
        ecarts.append(f"filtres : obtenu {fo}, attendu {fa}")
    return ecarts


def evaluer(con, chemin: Path = QUESTIONS) -> dict:
    agent = Agent(con)
    cas = yaml.safe_load(chemin.read_text())
    details = []
    for c in cas:
        rep = agent.repondre(c["question"])
        if c.get("refus"):
            ok, ecarts = rep.refus, ([] if rep.refus else ["aurait dû refuser"])
        elif rep.refus:
            ok, ecarts = False, [f"refus inattendu : {rep.texte}"]
        else:
            ecarts = comparer(rep.requete, attendu_complet(c["attendu"], agent.derniere))
            ok = not ecarts
        details.append({"question": c["question"], "correct": ok, "ecarts": ecarts, "reponse": rep.texte,
                        "requete": rep.requete, "sql": rep.sql, "parametres": rep.parametres,
                        "lignes": rep.lignes[:50], "notes": rep.notes, "refus": rep.refus})
    dans = [d for d, c in zip(details, cas) if not c.get("refus")]
    hors = [d for d, c in zip(details, cas) if c.get("refus")]
    return {"questions": len(cas), "exactitude": sum(d["correct"] for d in details) / len(cas),
            "exactitude_dans_perimetre": sum(d["correct"] for d in dans) / len(dans),
            "refus_corrects": sum(d["correct"] for d in hors) / len(hors),
            "refus_a_tort": sum(1 for d in dans if d["refus"]), "derniere_annee": agent.derniere, "details": details}


def main() -> None:
    con = duckdb.connect(str(BASE), read_only=True)
    r = evaluer(con)
    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    (out / "evaluation.json").write_text(json.dumps({k: v for k, v in r.items() if k != "details"} |
                                                    {"erreurs": [d for d in r["details"] if not d["correct"]]},
                                                    ensure_ascii=False, indent=1, default=str))
    print(f"Exactitude : {r['exactitude']:.0%} ({r['questions']} questions) ; dans le périmètre : "
          f"{r['exactitude_dans_perimetre']:.0%} ; refus corrects : {r['refus_corrects']:.0%}")
    for d in r["details"]:
        if not d["correct"]:
            print("ÉCHEC :", d["question"], d["ecarts"])


if __name__ == "__main__":
    main()
