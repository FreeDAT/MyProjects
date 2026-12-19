"""Rapproche l'export de l'ancien CRM du référentiel Sirene, puis évalue le résultat.

Cascade, de la méthode la plus sûre à la plus floue :
1. SIRET saisi, valide (clé de Luhn) et présent au référentiel ;
2. SIREN seul (ou SIRET invalide dont le SIREN est valide) : on départage les
   établissements de l'entreprise par l'adresse ;
3. sinon, rapprochement flou par bloc géographique (code postal, ou toute la ville de
   Marseille, où les arrondissements sont souvent mal saisis) : similarité de la raison
   sociale (ou de l'enseigne) et de l'adresse, normalisées.
Décision : automatique au-dessus d'un seuil avec une marge suffisante sur le 2e candidat,
file de validation pour un gestionnaire entre deux seuils, aucun rapprochement en dessous.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process

from pipeline import modele, regles

RACINE = Path(__file__).resolve().parents[1]
OUT = RACINE / "outputs"
SEUIL_AUTO, MARGE_AUTO, SEUIL_REVUE = 88.0, 3.0, 75.0
POIDS_NOM = 0.65


def chiffres(s) -> str:
    return re.sub(r"\D", "", s) if isinstance(s, str) else ""


def bloc(cp: str, ville: str) -> str:
    v = regles.normaliser_nom(ville)
    if cp.startswith("130") or v.startswith("MARSEILLE"):
        return "MARSEILLE"
    return cp or v


def preparer_referentiel(ref: pd.DataFrame) -> pd.DataFrame:
    r = ref.copy()
    r["n_nom"] = r["nom_entreprise"].map(regles.normaliser_nom)
    r["n_enseigne"] = r["enseigne"].fillna(r["denomination_usuelle"]).fillna("").map(regles.normaliser_nom)
    r["n_adresse"] = r["rue"].str.split("\n").str[0].map(regles.normaliser_adresse)
    r["bloc"] = [bloc(str(c or ""), str(v or "")) for c, v in zip(r["code_postal"], r["commune"])]
    return r.reset_index(drop=True)


def scores(noms, adresses, cps, cand: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Matrice de scores (lignes CRM x candidats) et matrice de similarité des noms."""
    s_nom = np.maximum(
        process.cdist(noms, cand["n_nom"].tolist(), scorer=fuzz.token_set_ratio, workers=-1),
        process.cdist(noms, cand["n_enseigne"].tolist(), scorer=fuzz.token_set_ratio, workers=-1)
        * (np.asarray(cand["n_enseigne"].str.len().tolist()) > 0),
    )
    s_adr = process.cdist(adresses, cand["n_adresse"].tolist(), scorer=fuzz.token_sort_ratio, workers=-1)
    sans_adresse = np.array([not a for a in adresses])[:, None]
    total = np.where(sans_adresse, s_nom * 0.92, POIDS_NOM * s_nom + (1 - POIDS_NOM) * s_adr)
    meme_cp = np.array(cps)[:, None] == np.asarray(cand["code_postal"].astype(str).tolist())[None, :]
    return np.minimum(total + 3 * meme_cp, 100.0), s_nom


def decider(score: float, marge: float) -> str:
    if score >= SEUIL_AUTO and marge >= MARGE_AUTO:
        return "auto"
    return "revue" if score >= SEUIL_REVUE else "aucun"


def rapprocher(crm: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    r = preparer_referentiel(ref)
    par_siret = dict(zip(r["siret"], r.index))
    par_siren = r.groupby("siren").indices
    c = crm.copy()
    c["n_nom"] = c["Raison_sociale"].map(regles.normaliser_nom)
    c["n_adresse"] = c["Adresse"].fillna("").map(regles.normaliser_adresse)
    c["cp"] = c["Code_postal"].fillna("").astype(str).str.strip()
    c["bloc"] = [bloc(cp, str(v or "")) for cp, v in zip(c["cp"], c["Ville"])]
    c["siret_saisi"] = c["SIRET"].map(chiffres)

    res = pd.DataFrame(index=c.index, columns=["methode", "siret_propose", "score", "marge", "decision", "controle_siret"], dtype=object)
    reste = []
    for i, l in c.iterrows():
        s = l.siret_saisi
        if len(s) == 14:
            ok = regles.siret_valide(s)
            res.at[i, "controle_siret"] = "valide" if ok else "clé invalide"
            if ok and s in par_siret:
                res.loc[i, ["methode", "siret_propose", "score", "marge", "decision"]] = ["SIRET", s, 100.0, 100.0, "auto"]
                continue
            s = s[:9] if regles.siren_valide(s[:9]) else ""
        elif len(s) == 9:
            res.at[i, "controle_siret"] = "SIREN seul" if regles.siren_valide(s) else "SIREN invalide"
            s = s if regles.siren_valide(s) else ""
        elif s:
            res.at[i, "controle_siret"] = "format inconnu"
            s = ""
        else:
            res.at[i, "controle_siret"] = "absent"
        if s and s in par_siren:
            cand = r.loc[par_siren[s]]
            if len(cand) == 1:
                res.loc[i, ["methode", "siret_propose", "score", "marge", "decision"]] = ["SIREN, établissement unique", cand["siret"].iloc[0], 95.0, 95.0, "auto"]
                continue
            sc = process.extract(l.n_adresse, cand["n_adresse"].tolist(), scorer=fuzz.token_sort_ratio, limit=2)
            meilleur, marge = sc[0][1], sc[0][1] - (sc[1][1] if len(sc) > 1 else 0)
            res.loc[i, ["methode", "siret_propose", "score", "marge"]] = ["SIREN + adresse", cand["siret"].iloc[sc[0][2]], meilleur, marge]
            res.at[i, "decision"] = "auto" if (meilleur >= 80 and marge >= 5) else "revue"
            continue
        reste.append(i)

    for b, idx in c.loc[reste].groupby("bloc").groups.items():
        cand = r[r["bloc"] == b]
        if cand.empty or not b:
            res.loc[idx, ["methode", "decision", "score", "marge"]] = ["flou", "aucun", 0.0, 0.0]
            continue
        sub = c.loc[idx]
        tot, _ = scores(sub["n_nom"].tolist(), sub["n_adresse"].tolist(), sub["cp"].tolist(), cand)
        ordre = np.argsort(-tot, axis=1)
        for k, i in enumerate(idx):
            j1 = ordre[k, 0]
            s1 = float(tot[k, j1])
            s2 = float(tot[k, ordre[k, 1]]) if tot.shape[1] > 1 else 0.0
            res.loc[i, ["methode", "siret_propose", "score", "marge"]] = ["flou", cand["siret"].iloc[j1], round(s1, 1), round(s1 - s2, 1)]
            res.at[i, "decision"] = decider(s1, s1 - s2)
    res.loc[res["decision"] == "aucun", "siret_propose"] = None
    out = pd.concat([crm[["Id_ancien"]], res], axis=1)
    out["score"] = pd.to_numeric(out["score"]).round(1)
    out["marge"] = pd.to_numeric(out["marge"]).round(1)
    return out


def doublons(crm: pd.DataFrame, rap: pd.DataFrame) -> pd.Series:
    """Désigne pour chaque ligne la ligne maîtresse de son groupe : même établissement
    rapproché automatiquement, ou, sans rapprochement, même nom normalisé au même code postal.
    La maîtresse est la fiche la plus complète."""
    d = crm.join(rap.drop(columns="Id_ancien"))
    d["completude"] = d[["Raison_sociale", "Adresse", "Code_postal", "Ville", "SIRET"]].fillna("").ne("").sum(axis=1)
    d["cle"] = np.where(d["decision"] == "auto", "S" + d["siret_propose"].fillna(""),
                        "N" + d["Raison_sociale"].map(regles.normaliser_nom) + "|" + d["Code_postal"].fillna("").astype(str))
    d = d.sort_values(["cle", "completude", "Id_ancien"], ascending=[True, False, True])
    maitre = d.groupby("cle")["Id_ancien"].transform("first")
    return maitre.reindex(crm.index)


def evaluer(rap: pd.DataFrame, ver: pd.DataFrame, crm: pd.DataFrame) -> dict:
    v = rap.merge(ver, on="Id_ancien")
    trouvable = v["dans_referentiel"]
    juste = v["siret_propose"].eq(v["siret_reel"])
    auto, revue = v["decision"].eq("auto"), v["decision"].eq("revue")

    def taux(a, b):
        return round(float(a) / float(b), 4) if b else None

    par_methode = []
    for m, g in v[auto].groupby("methode"):
        par_methode.append({"methode": m, "lignes": int(len(g)), "precision": taux(g["siret_propose"].eq(g["siret_reel"]).sum(), len(g))})
    # Référence naïve : SIRET saisi exact seulement.
    exact = v["controle_siret"].eq("valide") & v["methode"].eq("SIRET")
    # paires de doublons
    vrais = v.groupby("siret_reel")["Id_ancien"].apply(list)
    vraies_paires = {tuple(sorted((a, b))) for ids in vrais for k, a in enumerate(ids) for b in ids[k + 1:]}
    maitres = doublons(crm, rap)
    grp = pd.DataFrame({"Id_ancien": crm["Id_ancien"], "m": maitres.values}).groupby("m")["Id_ancien"].apply(list)
    paires = {tuple(sorted((a, b))) for ids in grp for k, a in enumerate(ids) for b in ids[k + 1:]}
    return {
        "lignes": int(len(v)),
        "etablissements_reels": int(v["siret_reel"].nunique()),
        "trouvables": int(trouvable.sum()),
        "absents_du_referentiel": int((~trouvable).sum()),
        "decisions": {k: int(n) for k, n in v["decision"].value_counts().items()},
        "auto": {"precision": taux((auto & juste).sum(), auto.sum()), "rappel": taux((auto & juste).sum(), trouvable.sum())},
        "auto_et_revue": {"precision": taux(((auto | revue) & juste).sum(), (auto | revue).sum()),
                          "rappel": taux(((auto | revue) & juste).sum(), trouvable.sum())},
        "revue_justes": taux((revue & juste).sum(), revue.sum()),
        "faux_positifs_auto_sur_absents": int((auto & ~trouvable).sum()),
        "par_methode": par_methode,
        "reference_siret_exact": {"rappel": taux((exact & juste).sum(), trouvable.sum())},
        "controle_siret": {k: int(n) for k, n in v["controle_siret"].value_counts().items()},
        "doublons": {"vraies_paires": len(vraies_paires), "paires_trouvees": len(paires),
                     "precision": taux(len(paires & vraies_paires), len(paires)),
                     "rappel": taux(len(paires & vraies_paires), len(vraies_paires))},
        "seuils": {"auto": SEUIL_AUTO, "marge": MARGE_AUTO, "revue": SEUIL_REVUE},
    }


def plan_reprise(crm: pd.DataFrame, rap: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    pop = dict(zip(ref["siret"], ref["population"]))
    p = crm.join(rap.drop(columns="Id_ancien"))
    p["maitre"] = doublons(crm, rap).values
    p["population"] = p["siret_propose"].map(pop)

    def action(l) -> str:
        if l.maitre != l.Id_ancien:
            return "Fusionner dans " + l.maitre
        if l.decision == "revue":
            return "À valider par un gestionnaire"
        if l.decision != "auto":
            return "Créer sans SIRET, à qualifier"
        return {"cible": "Reprendre sur le compte Établissement", "ferme": "Archiver : établissement fermé",
                "hors_cible": "Reprendre hors cible (moins de 10 salariés)"}.get(l.population, "À valider par un gestionnaire")

    p["action"] = [action(l) for l in p.itertuples()]
    return p[["Id_ancien", "Raison_sociale", "Code_postal", "Ville", "SIRET", "controle_siret", "methode",
              "siret_propose", "score", "marge", "decision", "maitre", "action"]]


def main() -> None:
    ref_complet = modele.charger_referentiel()
    retires = set((RACINE / "data" / "retires_du_referentiel.txt").read_text().split())
    ref = ref_complet[~ref_complet["siret"].isin(retires)].reset_index(drop=True)
    crm = pd.read_csv(RACINE / "data" / "ancien_crm.csv", dtype=str, keep_default_na=False)
    ver = pd.read_csv(RACINE / "data" / "ancien_crm_verite.csv", dtype={"siret_reel": str})
    rap = rapprocher(crm, ref)
    plan = plan_reprise(crm, rap, ref)
    OUT.mkdir(exist_ok=True)
    plan.to_csv(OUT / "plan_de_reprise.csv", index=False, encoding="utf-8")
    ev = evaluer(rap, ver, crm)
    ev["actions"] = {k: int(n) for k, n in plan["action"].str.replace(r"^Fusionner dans .*", "Fusionner dans le compte maître", regex=True).value_counts().items()}
    (OUT / "evaluation.json").write_text(json.dumps(ev, ensure_ascii=False, indent=2), encoding="utf-8")
    # Fichier de reprise : l'identifiant de l'ancien CRM est porté sur le compte Établissement
    # (upsert par SIRET__c, qui met à jour le compte chargé depuis Sirene sans le dupliquer).
    rep = plan[plan["action"].eq("Reprendre sur le compte Établissement")]
    pd.DataFrame({"SIRET__c": rep["siret_propose"], "Ancien_Id_CRM__c": rep["Id_ancien"]}).to_csv(
        OUT / "bulk" / "Account_3_reprise_ancien_crm.csv", index=False, encoding="utf-8", lineterminator="\n")
    print(json.dumps({k: ev[k] for k in ("decisions", "auto", "auto_et_revue", "faux_positifs_auto_sur_absents", "doublons")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
