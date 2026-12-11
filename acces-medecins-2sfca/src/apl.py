"""Indicateur officiel d'accessibilité potentielle localisée (APL) de la DREES, pour valider notre indicateur.

L'APL compte les consultations de médecin généraliste accessibles par an et par habitant, en tenant compte
de l'activité réelle des médecins, des besoins de soins selon l'âge et des temps de trajet en voiture (20 min).
Une commune est dite sous-dotée si son APL est inférieure ou égale à 2,5.

Usage : python src/apl.py
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
URL = ("https://data.drees.solidarites-sante.gouv.fr/api/datasets/1.0/530_l-accessibilite-potentielle-localisee-apl/"
       "attachments/indicateur_d_apl_aux_medecins_generalistes_xlsx/")


def telecharger() -> Path:
    f = DATA / "apl_medecins_generalistes.xlsx"
    if not f.exists():
        r = requests.get(URL, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    return f


def _ligne_entete(brut: pd.DataFrame) -> int | None:
    for i in range(min(len(brut), 30)):
        textes = " ".join(str(v) for v in brut.iloc[i].tolist()).lower()
        if "code commune" in textes or "codgeo" in textes or "code insee" in textes:
            return i
    return None


def lire(fichier: Path) -> pd.DataFrame:
    """Lit l'onglet du millésime le plus récent. Les colonnes sont repérées par leur intitulé."""
    feuilles = pd.read_excel(fichier, sheet_name=None, header=None)
    candidates = []
    for nom, brut in feuilles.items():
        print(f"Onglet « {nom} » : {brut.shape[0]} lignes")
        i = _ligne_entete(brut)
        if i is None:
            continue
        annees = re.findall(r"20\d\d", str(nom)) or re.findall(r"20\d\d", " ".join(str(v) for v in brut.iloc[: i + 1].to_numpy().ravel()))
        candidates.append((max(map(int, annees)) if annees else 0, nom, i))
    annee, nom, i = max(candidates)
    brut = feuilles[nom]
    entetes = [str(v).strip() for v in brut.iloc[i].tolist()]
    print("Onglet retenu :", nom, "| colonnes :", entetes)
    d = brut.iloc[i + 1:].copy()
    d.columns = entetes

    def col(*motifs, exclure=()):
        for c in entetes:
            cl = c.lower()
            if all(m in cl for m in motifs) and not any(e in cl for e in exclure):
                return c
        return None

    c_code = col("code") or entetes[0]
    c_apl = col("apl", exclure=("65", "moins")) or col("accessibilit", exclure=("65", "moins"))
    c_std = col("standardis")
    c_pop = col("population", exclure=("standardis",))
    out = pd.DataFrame({"code_commune": d[c_code].astype(str).str.strip().str.zfill(5),
                        "apl": pd.to_numeric(d[c_apl], errors="coerce")})
    if c_std:
        out["population_standardisee"] = pd.to_numeric(d[c_std], errors="coerce")
    if c_pop:
        out["population_apl"] = pd.to_numeric(d[c_pop], errors="coerce")
    out = out.dropna(subset=["apl"])
    out = out[out["code_commune"].str.match(r"^\w{5}$")]
    out.attrs["annee"] = annee
    print(f"APL {annee} : {len(out)} communes ; colonnes {c_code} | {c_apl} | {c_std} | {c_pop}")
    return out


def main() -> None:
    DATA.mkdir(exist_ok=True)
    d = lire(telecharger())
    d.assign(annee=d.attrs["annee"]).to_csv(DATA / "apl.csv", index=False)


if __name__ == "__main__":
    main()
