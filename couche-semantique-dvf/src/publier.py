"""Publie le catalogue de la couche sémantique, l'évaluation de l'agent et quelques vues de synthèse.

Toutes les vues de synthèse passent par la couche sémantique : le tableau de bord n'a pas de SQL à lui.

Usage : python src/publier.py      (après dbt build)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent import BASE  # noqa: E402
from evaluer import evaluer  # noqa: E402
from semantique import CoucheSemantique, Requete  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def vues(con, couche: CoucheSemantique, derniere: int) -> dict:
    q = lambda r: json.loads(couche.executer(con, r).to_json(orient="records", force_ascii=False))  # noqa: E731
    return {
        "par_annee": q(Requete(["prix_m2_median", "variation_prix_m2", "nombre_ventes"], ["annee", "type_local"])),
        "par_region": q(Requete(["prix_m2_median", "variation_prix_m2", "nombre_ventes"], ["region"], {"annee": derniere},
                                tri="prix_m2_median")),
        "villes": q(Requete(["prix_m2_median", "variation_prix_m2", "nombre_ventes"], ["ville"], {"annee": derniere},
                            tri="nombre_ventes", limite=40, min_ventes=100)),
    }


def main() -> None:
    con = duckdb.connect(str(BASE), read_only=True)
    couche = CoucheSemantique()
    ev = evaluer(con)
    stats = con.execute("select count(*), min(date_mutation), max(date_mutation), count(distinct code_commune) "
                        "from fct_ventes_logements").fetchone()
    brut = con.execute("select lignes_dvf, mutations from volumetrie").fetchone()
    donnees = {
        "catalogue": couche.catalogue(),
        "volumetrie": {"lignes_dvf": brut[0], "mutations": brut[1], "ventes_logements": stats[0],
                       "debut": str(stats[1]), "fin": str(stats[2]), "communes": stats[3]},
        "evaluation": ev,
        "vues": vues(con, couche, ev["derniere_annee"]),
    }
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "outputs").mkdir(exist_ok=True)
    (ROOT / "docs" / "donnees.json").write_text(json.dumps(donnees, ensure_ascii=False, default=str, separators=(",", ":")))
    controle = con.execute("select * from controle_grandes_villes limit 60").df()
    (ROOT / "outputs" / "controle_grandes_villes.csv").write_text(controle.to_csv(index=False))
    (ROOT / "outputs" / "resume.json").write_text(json.dumps({"volumetrie": donnees["volumetrie"]} |
        {k: ev[k] for k in ("questions", "exactitude", "exactitude_dans_perimetre", "refus_corrects", "refus_a_tort", "derniere_annee")},
        ensure_ascii=False, indent=1, default=str))
    print(json.dumps(donnees["volumetrie"], default=str))
    print(f"Exactitude de l'agent : {ev['exactitude']:.0%} sur {ev['questions']} questions")


if __name__ == "__main__":
    main()
