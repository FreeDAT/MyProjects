"""Exports : résultats pour le tableau de bord, tables du modèle pour Power BI (Parquet), synthèse JSON."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pandas as pd

from pipeline import db, recette

RACINE = Path(__file__).resolve().parents[1]


def propre(lignes: list[dict]) -> list[dict]:
    def conv(v):
        if isinstance(v, Decimal):
            return float(v)
        if isinstance(v, (bytes, bytearray)):
            return v.hex()
        if hasattr(v, "isoformat"):
            return v.isoformat()
        return v
    return [{k: conv(v) for k, v in l.items()} for l in lignes]


def main() -> None:
    conn = db.connecter()
    q = lambda sql: propre(db.requete(conn, sql))
    donnees = {
        "parc": q("SELECT * FROM rapport.v_parc_millesime ORDER BY millesime_annee"),
        "communes": q("SELECT * FROM rapport.v_echeances_commune ORDER BY logements DESC"),
        "financements": q("SELECT * FROM rapport.v_financement ORDER BY logements DESC"),
        "transitions": q("SELECT * FROM rapport.v_rapprochement"),
        "rapprochement": q("SELECT * FROM rapport.v_taux_rapprochement")[0],
        "qualite": q("SELECT * FROM qual.v_synthese ORDER BY millesime, code_regle"),
        "journal": q("SELECT * FROM dw.journal_chargement ORDER BY id"),
        "recette": json.loads(json.dumps(recette.rapport(conn), default=str)),
    }
    (RACINE / "docs").mkdir(exist_ok=True)
    (RACINE / "docs" / "donnees.json").write_text(json.dumps(donnees, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    sortie = RACINE / "outputs"
    sortie.mkdir(exist_ok=True)
    for nom in ("parc", "communes", "financements", "qualite", "journal"):
        pd.DataFrame(donnees[nom]).to_csv(sortie / f"{nom}.csv", index=False)

    pbi = sortie / "powerbi"
    pbi.mkdir(exist_ok=True)
    for table in ("dim_commune", "dim_financement", "dim_dpe", "dim_millesime"):
        pd.DataFrame(q(f"SELECT * FROM dw.{table}")).to_parquet(pbi / f"{table}.parquet", index=False)
    fait = pd.DataFrame(q("""SELECT millesime_annee, commune_key, financement_key, dpe_energie, dpe_ges, dpe_date, dpe_statut,
                                    type_construction, nb_pieces, surface_m2, annee_construction, annee_entree_patrimoine,
                                    en_qpv, conventionne, nb_avertissements FROM dw.fct_logement"""))
    fait.to_parquet(pbi / "fct_logement.parquet", index=False, compression="zstd")

    dernier = donnees["parc"][-1]
    resume = {
        "millesimes": [p["millesime_annee"] for p in donnees["parc"]],
        "logements_dernier_millesime": dernier["logements"],
        "dpe_g": dernier["dpe_g"], "dpe_f": dernier["dpe_f"], "dpe_e": dernier["dpe_e"],
        "dpe_absent": dernier["dpe_absent"], "dpe_perime": dernier["dpe_perime"],
        "rapprochement": donnees["rapprochement"],
        "recette_conforme": all(r["ok"] for r in donnees["recette"]),
    }
    (sortie / "resume.json").write_text(json.dumps(resume, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(resume, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(donnees["parc"], ensure_ascii=False, default=str))
    print(json.dumps(donnees["financements"], ensure_ascii=False, default=str))
    print(json.dumps(donnees["transitions"], ensure_ascii=False, default=str)[:3000])
    print(json.dumps([r for r in donnees["qualite"] if r["millesime"] == donnees["qualite"][-1]["millesime"]], ensure_ascii=False, default=str))
    print(json.dumps(donnees["communes"][:15], ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
