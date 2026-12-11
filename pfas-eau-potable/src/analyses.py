"""PFAS dans l'eau du robinet : qui est exposé, où, et à quelle « signature » de pollution ?

1. Valeurs : les résultats sous la limite de quantification sont encadrés par deux hypothèses (0, ou la limite
   elle-même) pour ne pas sous-estimer ni surestimer les molécules peu détectées.
2. Réseaux de distribution (UDI) : concentration maximale et dernière valeur mesurée, par période.
3. Population exposée : chaque commune hérite de la population desservie par ses réseaux. Quand une commune a
   plusieurs réseaux dont un seul dépasse, on ne sait pas quelle part des habitants est concernée : on donne une
   fourchette (borne basse : tous ses réseaux dépassent ; borne haute : au moins un réseau dépasse).
4. Trois seuils : 0,1 µg/L pour 20 PFAS (limite française et européenne), 0,02 µg/L pour 4 PFAS (limite allemande
   à partir de 2028) et 0,002 µg/L pour 4 PFAS (limite danoise).
5. Signatures : factorisation en matrices non négatives (NMF) de la composition des échantillons contaminés, qui
   sépare des profils types (acides à chaîne courte, sulfonates à chaîne longue des mousses anti-incendie...).
6. Foyers : regroupement spatial (DBSCAN) des communes en dépassement.

Usage : python src/analyses.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.decomposition import NMF

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
SEUILS = {"somme_20 > 0,1 µg/L (France, UE)": ("somme_20", 0.1), "somme_4 > 0,02 µg/L (Allemagne 2028)": ("somme_4", 0.02),
          "somme_4 > 0,002 µg/L (Danemark)": ("somme_4", 0.002)}
MOLECULES = ["PFBA", "PFPeA", "PFHxA", "PFHpA", "PFOA", "PFNA", "PFDA", "PFBS", "PFHxS", "PFOS"]
RECENT = "2025-01-01"


# ---------- 1. Valeurs ----------
def limite_quantification(texte: pd.Series) -> pd.Series:
    """« <0,0015 » → 0,0015 ; « <SEUIL » ou valeur quantifiée → NaN."""
    t = texte.astype(str).str.strip()
    lq = pd.to_numeric(t.str.extract(r"^<\s*([0-9]+[,.]?[0-9]*)")[0].str.replace(",", "."), errors="coerce")
    return lq.where(t.str.startswith("<"))


def preparer(r: pd.DataFrame) -> pd.DataFrame:
    r = r.copy()
    r["date"] = pd.to_datetime(r["date_prelevement"], errors="coerce").dt.tz_localize(None)
    r["valeur_basse"] = pd.to_numeric(r["resultat_numerique"], errors="coerce").fillna(0)
    lq = limite_quantification(r["resultat_alphanumerique"])
    r["quantifie"] = lq.isna() & (r["valeur_basse"] > 0)
    r["valeur_haute"] = np.where(lq.notna(), lq, r["valeur_basse"])
    return r.dropna(subset=["date"])


# ---------- 2-4. Réseaux et population ----------
def par_reseau(r: pd.DataFrame, depuis: str = RECENT) -> pd.DataFrame:
    s = r[(r["date"] >= depuis) & r["parametre"].isin(["somme_20", "somme_4"]) & r["reseau"].notna()]
    g = s.sort_values("date").groupby(["reseau", "parametre"])
    out = g.agg(maximum=("valeur_basse", "max"), derniere=("valeur_basse", "last"), prelevements=("valeur_basse", "size"),
                date_derniere=("date", "max"), nom_reseau=("nom_reseau", "first"), distributeur=("nom_distributeur", "first"),
                commune_prelevement=("code_commune", "first"))
    return out.reset_index()


def exposition(reseaux: pd.DataFrame, communes_udi: pd.DataFrame, communes: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Pour chaque seuil : communes et habitants concernés, en fourchette."""
    pop = communes.set_index("code_commune")["population"]
    res, par_commune = {}, []
    for libelle, (param, seuil) in SEUILS.items():
        rs = reseaux[reseaux["parametre"] == param].set_index("reseau")
        cu = communes_udi[communes_udi["reseau"].isin(rs.index)].copy()
        cu["depasse"] = cu["reseau"].map(rs["maximum"] > seuil)
        cu["maximum"] = cu["reseau"].map(rs["maximum"])
        c = cu.groupby("code_commune").agg(au_moins_un=("depasse", "any"), tous=("depasse", "all"), maximum=("maximum", "max"),
                                           reseaux=("reseau", "nunique"))
        c["population"] = c.index.map(pop).astype(float).fillna(0) if len(c) else pd.Series(dtype=float)
        c[["au_moins_un", "tous"]] = c[["au_moins_un", "tous"]].astype(bool)
        res[libelle] = {"reseaux_mesures": int(len(rs)), "reseaux_en_depassement": int((rs["maximum"] > seuil).sum()),
                        "communes_couvertes": int(len(c)), "communes_au_moins_un_reseau": int(c["au_moins_un"].sum()),
                        "habitants_borne_basse": int(c.loc[c["tous"], "population"].sum()),
                        "habitants_borne_haute": int(c.loc[c["au_moins_un"], "population"].sum()),
                        "habitants_couverts": int(c["population"].sum())}
        if param == "somme_20":
            par_commune.append(c.reset_index()[["code_commune", "maximum", "au_moins_un", "reseaux", "population"]])
    return res, par_commune[0]


def evolution(r: pd.DataFrame, reseaux_depassement: set) -> pd.DataFrame:
    """Les réseaux en dépassement s'améliorent-ils ? Médiane trimestrielle de la somme des 20 PFAS, sur les seuls
    réseaux mesurés à la fois en 2025 et en 2026 (à réseaux constants, pour ne pas confondre amélioration et
    arrivée de nouveaux réseaux dans le contrôle)."""
    s = r[(r["parametre"] == "somme_20") & r["reseau"].isin(reseaux_depassement)]
    annees = s.groupby("reseau")["date"].agg(lambda d: set(d.dt.year))
    constants = annees[annees.apply(lambda a: {2025, 2026} <= a)].index
    s = s[s["reseau"].isin(constants)]
    return s.groupby(s["date"].dt.to_period("Q").astype(str)).agg(mediane=("valeur_basse", "median"), prelevements=("valeur_basse", "size"),
                                                                 part_au_dessus=("valeur_basse", lambda v: float((v > 0.1).mean()))).reset_index()


# ---------- 5. Signatures ----------
def signatures(r: pd.DataFrame, k: int = 4, seuil_somme: float = 0.02, seed: int = 0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Composition (en proportions) des prélèvements dont la somme des 10 molécules dépasse seuil_somme."""
    m = r[r["parametre"].isin(MOLECULES)].pivot_table(index="code_prelevement", columns="parametre", values="valeur_basse", aggfunc="max")
    m = m.reindex(columns=MOLECULES).fillna(0)
    m = m[m.sum(axis=1) > seuil_somme]
    prop = m.div(m.sum(axis=1), axis=0)
    nmf = NMF(n_components=k, init="nndsvda", random_state=seed, max_iter=2000)
    w = nmf.fit_transform(prop.to_numpy())
    h = pd.DataFrame(nmf.components_, columns=MOLECULES)
    h = h.div(h.sum(axis=1), axis=0)
    noms = [" + ".join(row.sort_values(ascending=False).index[:2]) for _, row in h.iterrows()]
    h.index = noms
    profil = pd.DataFrame({"code_prelevement": prop.index, "signature": [noms[i] for i in w.argmax(axis=1)],
                           "somme_10": m.sum(axis=1).to_numpy()})
    return h, profil


# ---------- 6. Foyers ----------
def foyers(par_commune: pd.DataFrame, communes: pd.DataFrame, eps_km: float = 12, min_communes: int = 3) -> pd.DataFrame:
    c = par_commune[par_commune["au_moins_un"]].merge(communes[["code_commune", "nom", "dep", "lon", "lat"]], on="code_commune").dropna(subset=["lon", "lat"])
    if len(c) < min_communes:
        return pd.DataFrame()
    lab = DBSCAN(eps=eps_km / 6371, min_samples=min_communes, metric="haversine").fit_predict(np.radians(c[["lat", "lon"]].to_numpy()))
    c["foyer"] = lab
    f = c[c["foyer"] >= 0].groupby("foyer").agg(communes=("code_commune", "size"), habitants=("population", "sum"),
                                                 maximum=("maximum", "max"), departements=("dep", lambda s: ", ".join(sorted(set(s)))),
                                                 commune_principale=("nom", lambda s: c.loc[s.index].sort_values("population").iloc[-1]["nom"]),
                                                 lon=("lon", "mean"), lat=("lat", "mean"))
    return f.sort_values("habitants", ascending=False).reset_index(drop=True)


def main() -> None:
    OUT.mkdir(exist_ok=True); DOCS.mkdir(exist_ok=True)
    r = preparer(pd.read_csv(DATA / "resultats_pfas.csv.gz", dtype={"code_commune": str, "reseau": str, "code_prelevement": str}, low_memory=False))
    cu = pd.read_csv(DATA / "communes_udi.csv.gz", dtype={"code_commune": str, "reseau": str})
    communes = pd.read_csv(ROOT / "ref" / "communes.csv", dtype={"code_commune": str, "dep": str})
    # Paris, Lyon, Marseille : Hub'Eau utilise le code de la commune entière
    plm = communes[communes["code_commune"].str.match(r"^(751\d\d|6938\d|132\d\d)$")].assign(
        code_commune=lambda d: d["code_commune"].str[:2].map({"75": "75056", "69": "69123", "13": "13055"}))
    agr = plm.groupby("code_commune").agg(nom=("nom", lambda s: s.iloc[0].split(" ")[0]), dep=("dep", "first"), population=("population", "sum"),
                                          lon=("lon", "mean"), lat=("lat", "mean")).reset_index()
    communes = pd.concat([communes, agr], ignore_index=True)
    # noms manquants (Alsace-Moselle) : on les reprend des résultats Hub'Eau
    noms_hubeau = r.dropna(subset=["nom_commune"]).groupby("code_commune")["nom_commune"].first().str.title()
    sans_nom = communes["nom"].isna() | (communes["nom"] == communes["code_commune"])
    communes.loc[sans_nom, "nom"] = communes.loc[sans_nom, "code_commune"].map(noms_hubeau).fillna(communes.loc[sans_nom, "nom"])
    reseaux = par_reseau(r)
    expo, par_commune = exposition(reseaux, cu, communes)
    depassement = set(reseaux.loc[(reseaux["parametre"] == "somme_20") & (reseaux["maximum"] > 0.1), "reseau"])
    h, profil = signatures(r)
    f = foyers(par_commune, communes)
    s20 = r[r["parametre"] == "somme_20"]
    res = {"periode": [str(r["date"].min().date()), str(r["date"].max().date())], "periode_recente_depuis": RECENT,
           "resultats": int(len(r)), "prelevements_somme_20": int(s20["code_prelevement"].nunique()),
           "part_prelevements_somme_20_quantifiee": float((s20["valeur_basse"] > 0).mean()),
           "part_prelevements_somme_20_au_dessus_0_1": float((s20["valeur_basse"] > 0.1).mean()),
           "exposition": expo, "evolution_reseaux_en_depassement": evolution(r, depassement).round(4).to_dict("records"),
           "signatures": h.round(3).to_dict("index"),
           "signatures_part_prelevements": profil["signature"].value_counts(normalize=True).round(3).to_dict(),
           "foyers": f.round(4).head(15).to_dict("records"),
           "reseaux_les_plus_touches": reseaux[reseaux["parametre"] == "somme_20"].nlargest(15, "maximum")
               .assign(date_derniere=lambda d: d["date_derniere"].dt.date.astype(str)).round(4).to_dict("records")}
    strict = lambda t: re.sub(r"\b(NaN|-?Infinity)\b", "null", t)  # noqa: E731
    (OUT / "resultats.json").write_text(strict(json.dumps(res, ensure_ascii=False, indent=2, default=str)))
    reseaux.to_csv(OUT / "reseaux.csv", index=False)
    carte = par_commune.merge(communes[["code_commune", "nom", "dep", "lon", "lat"]], on="code_commune").dropna(subset=["lon", "lat"])
    (DOCS / "donnees.json").write_text(strict(json.dumps({"resultats": res, "communes": carte[["code_commune", "nom", "dep", "lon", "lat", "population", "maximum"]]
                                                   .round({"maximum": 4, "lon": 3, "lat": 3}).values.tolist()}, ensure_ascii=False, separators=(",", ":"), default=str)))
    print(json.dumps({k: res[k] for k in ("periode", "prelevements_somme_20", "part_prelevements_somme_20_au_dessus_0_1", "exposition")}, indent=1, ensure_ascii=False))
    print(h.round(2).to_string())
    print(f.head(10).to_string())


if __name__ == "__main__":
    main()
