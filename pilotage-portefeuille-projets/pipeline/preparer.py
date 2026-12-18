"""Panel projet x édition : lecture des 22 éditions, nettoyage, référentiel des projets.

Sortie : data/panel.parquet, une ligne par projet et par édition, avec coût estimé (M€),
date de début, durée prévue, fin prévue et phase, sur des libellés de projet unifiés.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pandas as pd
import yaml

RACINE = Path(__file__).resolve().parents[1]
SOURCES = RACINE / "sources"
DATA = RACINE / "data"

MOIS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
        "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}
PHASES = {
    "cadrage": "Cadrage", "experimentation": "Expérimentation", "conception": "Conception / Réalisation",
    "recette": "Conception / Réalisation", "deploiement / bilan": "Déploiement / Bilan", "deploiement": "Déploiement",
    "termine": "Terminé",
}


def sans_accents(x: str) -> str:
    return unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode()


def normaliser_nom(x) -> str:
    return re.sub(r"[^a-z0-9]+", " ", sans_accents(str(x)).lower()).strip()


def nombre(x) -> float | None:
    """Coût ou durée publiés : nombre, texte à virgule décimale, ou mention (« En cadrage ») -> None."""
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace("\u202f", "").replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def date_debut(x) -> pd.Timestamp | None:
    """Début du projet : date, « janvier 20 », « janvier 2020 », « 01/12/2014 » ou « 2016-01-01 »."""
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return None
    if isinstance(x, pd.Timestamp):
        return x.normalize().replace(day=1)
    if hasattr(x, "year"):
        return pd.Timestamp(year=x.year, month=x.month, day=1)
    s = sans_accents(str(x)).strip().lower()
    m = re.match(r"^([a-z]+)\.?\s+(\d{2}|\d{4})$", s)
    if m and m.group(1) in MOIS:
        an = int(m.group(2))
        an = an + 2000 if an < 100 else an
        return pd.Timestamp(year=an, month=MOIS[m.group(1)], day=1)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            d = pd.to_datetime(s, format=fmt)
            return pd.Timestamp(year=d.year, month=d.month, day=1)
        except ValueError:
            continue
    return None


def phase(x) -> str | None:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    s = sans_accents(str(x)).strip().lower()
    if s.startswith("les elements chiffres"):
        return "Non publié (révision ou appel d'offres)"
    for cle, lib in PHASES.items():
        if s.startswith(cle):
            return lib
    return None


def lire_editions() -> pd.DataFrame:
    index = json.loads((SOURCES / "index.json").read_text(encoding="utf-8"))
    morceaux = []
    for edition, info in sorted(index.items()):
        f = SOURCES / info["fichier"]
        df = pd.read_excel(f) if f.suffix == ".xlsx" else pd.read_csv(f, sep=None, engine="python", encoding="latin-1")
        df.columns = [str(c).strip() for c in df.columns]
        df = df[df["Nom du projet"].notna()].copy()
        df["edition"] = edition
        morceaux.append(df)
    return pd.concat(morceaux, ignore_index=True)


def construire_panel() -> pd.DataFrame:
    brut = lire_editions()
    ref = yaml.safe_load((RACINE / "referentiel" / "alias_projets.yml").read_text(encoding="utf-8"))
    alias = ref["alias"]
    p = pd.DataFrame({
        "edition": brut["edition"],
        "date_edition": pd.to_datetime(brut["edition"] + "-01"),
        "libelle_publie": brut["Nom du projet"].astype(str).str.strip(),
        "ministere": brut["Ministère porteur"].astype(str).str.strip(),
        "cout_meur": brut["Coût estimé"].map(nombre),
        "duree_ans": brut["Durée prévisionnelle en année"].map(nombre),
        "debut": brut["Début"].map(date_debut),
        "phase": brut["Phase du projet en cours"].map(phase),
    })
    p["cle"] = p["libelle_publie"].map(normaliser_nom)
    p["projet"] = p["cle"].map(lambda c: alias.get(c, c))
    # Fin prévue = début + durée prévisionnelle
    p["fin_prevue"] = [d + pd.DateOffset(months=round(12 * a)) if not pd.isna(d) and not pd.isna(a) else None
                       for d, a in zip(p["debut"], p["duree_ans"])]
    p["debut"] = pd.to_datetime(p["debut"])
    p["fin_prevue"] = pd.to_datetime(p["fin_prevue"])
    # Libellé d'affichage : le plus récent publié
    dernier = p.sort_values("edition").groupby("projet")["libelle_publie"].last()
    p["nom"] = p["projet"].map(dernier)
    return p.sort_values(["projet", "edition"]).reset_index(drop=True)


def controler(p: pd.DataFrame) -> dict:
    doublons = p.groupby(["projet", "edition"]).size()
    return {
        "lignes": len(p),
        "editions": int(p["edition"].nunique()),
        "projets": int(p["projet"].nunique()),
        "libelles_publies": int(p["cle"].nunique()),
        "doublons_projet_edition": int((doublons > 1).sum()),
        "cout_non_numerique": int(p["cout_meur"].isna().sum()),
        "debut_illisible": int(p["debut"].isna().sum()),
    }


def main() -> pd.DataFrame:
    p = construire_panel()
    DATA.mkdir(exist_ok=True)
    p.to_parquet(DATA / "panel.parquet", index=False)
    print(controler(p))
    return p


if __name__ == "__main__":
    main()
