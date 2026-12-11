"""Export de l'entrepôt vers la BI : fichiers Parquet du modèle en étoile (Power BI), indicateurs clés
et tableau de bord web docs/index.html.

Usage : python -m pipeline.exporter   (après dbt build)
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ENTREPOT = ROOT / "data" / "territoires.duckdb"
EXPORT, OUT, DOCS = ROOT / "data" / "powerbi", ROOT / "outputs", ROOT / "docs"
TABLES = ["dim_territoire", "dim_indicateur", "fct_indicateurs", "mart_communes_indicateurs"]
POP_MIN_CARTE = 1000

DEP_SQL = """
with d as (
    select t.code_territoire as dep, f.code_indicateur, f.valeur
    from main.fct_indicateurs f join main.dim_territoire t using (id_territoire)
    join (select code_indicateur, max(annee) annee from main.fct_indicateurs group by 1) m using (code_indicateur, annee)
    where t.niveau = 'DEP'
)
pivot d on code_indicateur in ('POP', 'SUP', 'MED_SL', 'PR_MD60', 'DWELLINGS', 'DWELLINGS_OCS_DW_VAC', 'DWELLINGS_OCS_DW_SEC_DW_OCC', 'UNIT_LOC')
using max(valeur) group by dep
"""


def exporter(entrepot: Path = ENTREPOT) -> dict:
    con = duckdb.connect(str(entrepot), read_only=True)
    EXPORT.mkdir(parents=True, exist_ok=True); OUT.mkdir(exist_ok=True); DOCS.mkdir(exist_ok=True)
    tailles = {}
    for t in TABLES:
        con.execute(f"COPY main.{t} TO '{EXPORT / (t + '.parquet')}' (FORMAT parquet)")
        tailles[t] = con.execute(f"select count(*) from main.{t}").fetchone()[0]

    com = con.execute("select * from main.mart_communes_indicateurs").df()
    dep = con.execute(DEP_SQL).df().rename(columns=str.lower)
    dep["part_vacants"] = dep["dwellings_ocs_dw_vac"] / dep["dwellings"]
    dep["part_secondaires"] = dep["dwellings_ocs_dw_sec_dw_occ"] / dep["dwellings"]
    dep["densite"] = dep["pop"] / dep["sup"]
    dep.round(4).to_csv(OUT / "departements.csv", index=False)

    pop_fr = con.execute("""select valeur, annee from main.fct_indicateurs
                            where id_territoire like 'FRANCE-%' and code_indicateur = 'POP' order by annee desc limit 1""").fetchone()
    annee_pop = int(com["annee_avant"].dropna().iloc[0]) + 6 if com["annee_avant"].notna().any() else None
    grandes = com[com["population"] >= 20000]
    resume = {
        "lignes": tailles,
        "communes": int((com["id_territoire"].str.startswith("COM")).sum()),
        "population_france": int(pop_fr[0]), "annee_population": int(pop_fr[1]),
        "communes_en_baisse_de_population": round(float((com["evolution_population"] < 0).mean()), 3),
        "niveau_vie_median_france": None,
        "top_croissance_grandes_communes": grandes.nlargest(5, "evolution_population")[["nom", "departement", "population", "evolution_population"]].round(3).to_dict("records"),
        "top_baisse_grandes_communes": grandes.nsmallest(5, "evolution_population")[["nom", "departement", "population", "evolution_population"]].round(3).to_dict("records"),
        "top_niveau_vie_grandes_communes": grandes.nlargest(5, "niveau_vie_median")[["nom", "departement", "niveau_vie_median"]].to_dict("records"),
        "top_pauvrete_grandes_communes": grandes.nlargest(5, "taux_pauvrete")[["nom", "departement", "taux_pauvrete"]].to_dict("records"),
        "annee_evolution": [int(com["annee_avant"].dropna().iloc[0]) if com["annee_avant"].notna().any() else None, annee_pop],
    }
    fr = con.execute("""select valeur from main.fct_indicateurs where id_territoire like 'FRANCE-%' and code_indicateur = 'MED_SL'
                        order by annee desc limit 1""").fetchone()
    resume["niveau_vie_median_france"] = fr[0] if fr else None
    (OUT / "resume.json").write_text(json.dumps(resume, ensure_ascii=False, indent=2, default=str))

    carte = com[(com["population"] >= POP_MIN_CARTE) & com["lon"].notna()]
    cols = ["nom", "departement", "lon", "lat", "population", "evolution_population", "niveau_vie_median", "taux_pauvrete",
            "part_logements_vacants", "part_residences_secondaires", "densite"]
    lignes = [[None if pd.isna(v) else (round(v, 4) if isinstance(v, float) else v) for v in r] for r in carte[cols].itertuples(index=False)]
    noms = json.loads((ROOT / "ref" / "departements.json").read_text(encoding="utf-8"))
    payload = {"colonnes": cols, "communes": lignes, "departements": dep.round(4).to_dict("records"), "resume": resume, "noms": noms}
    html = (ROOT / "pipeline" / "dashboard_template.html").read_text(encoding="utf-8")
    (DOCS / "index.html").write_text(html.replace("/*__DONNEES__*/null", json.dumps(payload, ensure_ascii=False, default=str)), encoding="utf-8")
    return resume


if __name__ == "__main__":
    print(json.dumps(exporter(), ensure_ascii=False, indent=2, default=str))
