"""Résultats attendus des contrôles SOQL et données du tableau de bord."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from pipeline import modele, regles

RACINE = Path(__file__).resolve().parents[1]
OUT = RACINE / "outputs"
DOCS = RACINE / "docs"


def attendus(ent: pd.DataFrame, eta: pd.DataFrame) -> dict:
    actifs = eta[eta["Statut_Sirene__c"] == "Actif"]
    villes = actifs["BillingCity"].value_counts()
    villes = villes[villes > 50].head(20)
    return {
        "01_etablissements_par_section": {"cle": "Section_NAF__c", "valeur": "établissements actifs par section",
                                          "resultats": {str(k): int(v) for k, v in actifs["Section_NAF__c"].value_counts().items()}},
        "05_couverture_par_ville": {"cle": "BillingCity", "valeur": "villes de plus de 50 établissements",
                                    "resultats": {str(k): int(v) for k, v in villes.items()}},
        "06_controle_volumes": {"cle": "RecordType.DeveloperName", "valeur": "comptes par type d'enregistrement",
                                "resultats": {"Entreprise": int(len(ent)), "Etablissement": int(len(eta))}},
    }


def main() -> None:
    ent = pd.read_csv(OUT / "bulk" / "Account_1_entreprises.csv", dtype=str, keep_default_na=False)
    eta = pd.read_csv(OUT / "bulk" / "Account_2_etablissements.csv", dtype=str, keep_default_na=False)
    att = attendus(ent, eta)
    (OUT / "attendus_soql.json").write_text(json.dumps(att, ensure_ascii=False, indent=2), encoding="utf-8")

    ref = modele.charger_referentiel()
    ev = json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
    plan = pd.read_csv(OUT / "plan_de_reprise.csv", dtype=str, keep_default_na=False)
    noms = dict(zip(ref["siret"], ref["nom_etablissement"]))
    villes_ref = dict(zip(ref["siret"], ref["commune"].fillna("").map(modele.titre)))

    sections = {l: lib for l, _, _, lib in regles.referentiel()["sections"]}
    par_section = eta["Section_NAF__c"].value_counts()
    ordre_tranches = [v[0] for v in regles.referentiel()["tranches"].values()]
    par_tranche = eta["Tranche_Effectif__c"].value_counts().reindex(ordre_tranches).dropna()
    enfants = eta.groupby("Parent.SIREN__c").size()
    noms_ent = dict(zip(ent["SIREN__c"], ent["Name"]))
    multi = enfants[enfants > 1].sort_values(ascending=False).head(12)

    revue = plan[plan["decision"] == "revue"].sort_values("score", ascending=False).head(40)
    pts = eta[(eta["BillingLatitude"] != "") & (eta["BillingLongitude"] != "")]
    donnees = {
        "date": pd.Timestamp.today().strftime("%d/%m/%Y"),
        "kpis": {
            "entreprises": int(len(ent)), "etablissements": int(len(eta)),
            "multi_etablissements": int((enfants > 1).sum()),
            "sieges_dans_13": int((eta["Siege__c"] == "true").sum()),
            "etab_250_plus": int(pd.to_numeric(eta["NumberOfEmployees"], errors="coerce").ge(250).sum()),
            "sans_geoloc": int(len(eta) - len(pts)),
            "fermes_depuis_2023": int((ref["population"] == "ferme").sum()),
        },
        "sections": [{"code": k, "libelle": sections.get(k, k), "n": int(v)} for k, v in par_section.items() if k],
        "tranches": [{"tranche": k, "n": int(v)} for k, v in par_tranche.items()],
        "industry": [{"industry": k, "n": int(v)} for k, v in eta["Industry"].value_counts().items()],
        "groupes": [{"nom": noms_ent.get(s, s), "siren": s, "n": int(n)} for s, n in multi.items()],
        "villes": [{"ville": k, "n": v} for k, v in att["05_couverture_par_ville"]["resultats"].items()],
        "points": [[round(float(a), 4), round(float(b), 4), s] for a, b, s in
                   zip(pts["BillingLongitude"], pts["BillingLatitude"], pts["Section_NAF__c"])],
        "evaluation": ev,
        "revue": [{"id": l.Id_ancien, "saisi": l.Raison_sociale, "ville": l.Ville, "propose": noms.get(l.siret_propose, ""),
                   "ville_propose": villes_ref.get(l.siret_propose, ""), "score": l.score, "marge": l.marge} for l in revue.itertuples()],
    }
    DOCS.mkdir(exist_ok=True)
    (DOCS / "donnees.json").write_text(json.dumps(donnees, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print(f"docs/donnees.json : {len(donnees['points'])} points, {len(donnees['revue'])} cas de revue")


if __name__ == "__main__":
    main()
