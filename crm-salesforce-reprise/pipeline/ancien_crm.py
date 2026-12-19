"""Fabrique l'export de l'« ancien CRM » à reprendre, avec sa vérité terrain.

Aucun export de CRM réel n'est public. Pour mesurer le rapprochement, on part donc
d'établissements réels du référentiel Sirene et on les dégrade de façon contrôlée, comme
une saisie commerciale le fait sur des années : casse et accents, formes juridiques
ajoutées ou retirées, abréviations, fautes de frappe, voies abrégées, codes postaux
d'arrondissement erronés, SIRET absent, tronqué au SIREN ou mal recopié, et comptes saisis
deux fois. La vérité (le SIRET réel de chaque ligne) est écrite à part et ne sert qu'à
l'évaluation. Une part des lignes vient d'établissements volontairement retirés du
référentiel : la bonne réponse est alors « aucun rapprochement ».
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import modele, regles

RACINE = Path(__file__).resolve().parents[1]
SORTIE = RACINE / "data" / "ancien_crm.csv"
VERITE = RACINE / "data" / "ancien_crm_verite.csv"
GRAINE = 2026

N_CIBLE, N_FERMES, N_PETITS, N_ABSENTS = 3500, 400, 500, 500
PART_DOUBLONS = 0.12

ABREV_VOIES = {"Avenue": ["Av.", "Av", "AVE"], "Boulevard": ["Bd", "Bld", "Bvd"], "Chemin": ["Ch.", "Chem."],
               "Route": ["Rte"], "Place": ["Pl."], "Impasse": ["Imp."], "Traverse": ["Tra.", "Tsse"], "Rue": ["R."]}
FORMES = [" SAS", " SARL", " S.A.S.", " SA", " EURL"]


def faute(rng, texte: str) -> str:
    if len(texte) < 5:
        return texte
    i = int(rng.integers(1, len(texte) - 2))
    op = rng.integers(3)
    if op == 0:
        return texte[:i] + texte[i + 1:]
    if op == 1:
        return texte[:i] + texte[i + 1] + texte[i] + texte[i + 2:]
    lettre = "eaisnrtoul"[int(rng.integers(10))]
    return texte[:i] + lettre + texte[i + 1:]


def casse(rng, texte: str) -> str:
    return [str.upper, str.title, lambda t: t, str.lower][int(rng.choice(4, p=[0.45, 0.2, 0.3, 0.05]))](texte)


def nom_saisi(rng, ligne) -> str:
    base = ligne.nom_entreprise
    enseigne = ligne.enseigne if isinstance(ligne.enseigne, str) and ligne.enseigne.strip() else None
    if enseigne and rng.random() < 0.35:
        base = modele.titre(enseigne)
    t = base
    if rng.random() < 0.15:
        t = t.replace("Societe ", "Sté ").replace("Société ", "Sté ").replace("Etablissements ", "Ets ")
    if rng.random() < 0.25:
        t += FORMES[int(rng.integers(len(FORMES)))]
    if rng.random() < 0.5:
        t = regles.sans_accents(t)
    if rng.random() < 0.25:
        t = faute(rng, t)
    return casse(rng, t)


def adresse_saisie(rng, rue: str) -> str:
    if rng.random() < 0.05:
        return ""
    t = rue.split("\n")[0]
    for long_, courts in ABREV_VOIES.items():
        if long_ in t and rng.random() < 0.5:
            t = t.replace(long_, courts[int(rng.integers(len(courts)))], 1)
    if rng.random() < 0.1:
        t = " ".join(m for m in t.split() if not m.isdigit())
    if rng.random() < 0.1:
        t = faute(rng, t)
    return casse(rng, t)


def code_postal_saisi(rng, cp: str) -> str:
    u = rng.random()
    if u < 0.03:
        return ""
    if u < 0.08 and cp.startswith("130") and len(cp) == 5:
        return f"130{int(rng.integers(1, 17)):02d}"  # mauvais arrondissement de Marseille
    return cp


def ville_saisie(rng, commune: str, cp: str) -> str:
    if commune.upper().startswith("MARSEILLE") and cp.startswith("130") and rng.random() < 0.3:
        return f"Marseille {int(cp[-2:])}e"
    return casse(rng, commune)


def siret_saisi(rng, siret: str) -> str:
    u = rng.random()
    if u < 0.38:
        return ""
    if u < 0.50:
        return siret[:9]
    if u < 0.53:
        i = int(rng.integers(14))
        return siret[:i] + str((int(siret[i]) + 1 + int(rng.integers(8))) % 10) + siret[i + 1:]
    if u < 0.56:
        return f"{siret[:3]} {siret[3:6]} {siret[6:9]} {siret[9:]}"
    return siret


def saisir(rng, ligne) -> dict:
    cp = ligne.code_postal if isinstance(ligne.code_postal, str) else ""
    return {
        "Raison_sociale": nom_saisi(rng, ligne),
        "Adresse": adresse_saisie(rng, ligne.rue),
        "Code_postal": code_postal_saisi(rng, cp),
        "Ville": ville_saisie(rng, str(ligne.commune or ""), cp),
        "SIRET": siret_saisi(rng, ligne.siret),
    }


def fabriquer(ref: pd.DataFrame, graine: int = GRAINE) -> tuple[pd.DataFrame, pd.DataFrame, set[str]]:
    rng = np.random.default_rng(graine)

    def tirer(pop: str, n: int, exclure: set[str] = frozenset()) -> pd.DataFrame:
        d = ref[(ref["population"] == pop) & ~ref["siret"].isin(exclure)]
        return d.sample(n=min(n, len(d)), random_state=int(rng.integers(1 << 31)))

    absents = tirer("hors_cible", N_ABSENTS)
    retires = set(absents["siret"])
    choisis = pd.concat([tirer("cible", N_CIBLE), tirer("ferme", N_FERMES),
                         tirer("hors_cible", N_PETITS, retires), absents])
    lignes, verite = [], []
    for l in choisis.itertuples():
        copies = 2 if rng.random() < PART_DOUBLONS else 1
        for _ in range(copies):
            lignes.append(saisir(rng, l))
            verite.append({"siret_reel": l.siret, "population": l.population,
                           "dans_referentiel": l.siret not in retires})
    crm = pd.DataFrame(lignes)
    ver = pd.DataFrame(verite)
    ordre = rng.permutation(len(crm))
    crm, ver = crm.iloc[ordre].reset_index(drop=True), ver.iloc[ordre].reset_index(drop=True)
    ids = [f"ACC-{i:06d}" for i in range(1, len(crm) + 1)]
    crm.insert(0, "Id_ancien", ids)
    ver.insert(0, "Id_ancien", ids)
    return crm, ver, retires


def main() -> None:
    ref = modele.charger_referentiel()
    crm, ver, retires = fabriquer(ref)
    crm.to_csv(SORTIE, index=False, encoding="utf-8")
    ver.to_csv(VERITE, index=False, encoding="utf-8")
    (RACINE / "data" / "retires_du_referentiel.txt").write_text("\n".join(sorted(retires)) + "\n")
    print(f"Ancien CRM : {len(crm)} lignes pour {ver['siret_reel'].nunique()} établissements réels")


if __name__ == "__main__":
    main()
