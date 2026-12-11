"""Interdiction de louer les passoires énergétiques : quels effets sur les prix et sur les diagnostics ?

Calendrier (loi Climat et résilience du 22 août 2021) :
- 24 août 2022 : gel des loyers des logements F et G
- 1er janvier 2023 : location interdite au-delà de 450 kWh/m²/an d'énergie finale (les « G+ »)
- 1er janvier 2025 : location interdite pour tous les logements G ; 2028 pour les F ; 2034 pour les E

Quatre analyses :
1. Event study : décote des logements G (par rapport à D) trimestre par trimestre, à commune et trimestre identiques
2. Triple différence : la décote s'est-elle creusée davantage pour les appartements (souvent loués) que pour
   les maisons (surtout occupées par leur propriétaire) ? La hausse des prix de l'énergie touche les deux ;
   l'interdiction de louer touche surtout les premiers.
3. Différence de discontinuités au seuil G (420 kWh/m²/an) : deux logements à 415 et 425 kWh sont quasi identiques,
   mais seul le second est interdit à la location depuis 2025.
4. Bunching : excès de diagnostics juste sous les seuils d'étiquette, par année, signe d'arrangements ou de
   travaux calibrés au plus juste.

Usage : python src/analyses.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from appariement import apparier  # noqa: E402
from donnees import DEPARTEMENTS, charger_dpe, charger_ventes  # noqa: E402
from econometrie import bunching, combinaison, discontinuite, regression_fe, saut_densite  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SEUILS = {70: 6, 110: 11, 180: 30, 250: 50, 330: 70, 420: 100}   # seuil énergie → plafond GES de la classe inférieure
ENJEU = {70: "A/B", 110: "B/C", 180: "C/D", 250: "D/E (interdiction 2034)", 330: "E/F (interdiction 2028)",
         420: "F/G (interdiction 2025)"}
PLACEBOS = [290, 300, 370, 400]
PERIODES = {"2022": "avant interdiction", "2023-2024": "G+ interdits", "2025+": "tous les G interdits"}
TRIMESTRE_REF = "2022Q1"


# ---------- 0. Valeurs d'origine (coefficient de l'électricité en vigueur le jour du diagnostic) ----------
COEF_AVANT, COEF_APRES, DATE_REFORME = 2.3, 1.9, pd.Timestamp("2026-01-01")


def reconstituer_valeurs_d_origine(dpe: pd.DataFrame) -> pd.DataFrame:
    """La base de l'ADEME publie les DPE antérieurs à 2026 recalculés avec le nouveau coefficient de l'électricité
    (1,9) : le rapport énergie primaire / énergie finale des logements tout électriques y vaut 1,90 dès 2022, et
    l'étiquette publiée est celle qu'on obtient avec ce coefficient. Or l'étiquette remise le jour du diagnostic, celle
    qui décidait de l'interdiction de louer, reposait sur 2,3. Hors électricité le coefficient vaut 1 :
    ep = ef_autres + 1,9 × ef_élec et ef = ef_autres + ef_élec, d'où ef_élec = (ep − ef) / 0,9 et
    ep d'origine = ep + 0,4 × ef_élec. Au-delà de 40 m², l'étiquette d'origine est recalculée (la plus mauvaise des
    lettres énergie et climat ; les émissions ne dépendent pas du coefficient). En dessous, les seuils ont changé en
    juillet 2024 : on garde l'étiquette publiée. Un DPE dont le rapport primaire / finale dépasse 2,1 n'a pas été
    recalculé (cas de quelques DPE de 2021) : il est gardé tel quel."""
    d = dpe.copy()
    d["conso_ep_publiee"], d["etiquette_publiee"] = d["conso_5_usages_par_m2_ep"], d["etiquette_dpe"]
    ep, ef = d["conso_5_usages_par_m2_ep"], d["conso_5_usages_par_m2_ef"]
    elec = ((ep - ef) / (COEF_APRES - 1)).clip(lower=0).clip(upper=ef)
    # un rapport primaire / finale nettement au-dessus de 1,9 (plus de 2,1, à mi-chemin de 2,3) n'est possible qu'avec
    # l'ancien coefficient : DPE non recalculé (quelques DPE de 2021). Entre 1,9 et 2,1 : arrondis des valeurs publiées.
    ok = (d["date_dpe"] < DATE_REFORME) & elec.notna() & (ep <= 2.1 * ef)
    d.loc[ok, "conso_5_usages_par_m2_ep"] = (ep + (COEF_AVANT - COEF_APRES) * elec)[ok].round(1)
    grand = ok & (d["surface_habitable_logement"] > 40) & d["emission_ges_5_usages_par_m2"].notna()
    d.loc[grand, "etiquette_dpe"] = etiquette_attendue(d.loc[grand, "conso_5_usages_par_m2_ep"], d.loc[grand, "emission_ges_5_usages_par_m2"])
    return d


def controle_coefficient(dpe: pd.DataFrame) -> list[dict]:
    """Rapport énergie primaire / finale des logements chauffés à l'électricité, par année de diagnostic :
    s'il reste à 1,9 avant 2026, la base a été recalculée avec le nouveau coefficient."""
    e = dpe[dpe["type_energie_principale_chauffage"].eq("Électricité") & (dpe["conso_5_usages_par_m2_ef"] > 0)]
    r = (e["conso_ep_publiee"] / e["conso_5_usages_par_m2_ef"]).groupby(e["date_dpe"].dt.year)
    a = dpe[dpe["date_dpe"] < DATE_REFORME]
    change = a["etiquette_publiee"].ne(a["etiquette_dpe"]).groupby(a["date_dpe"].dt.year).mean()
    g = a[a["etiquette_dpe"].eq("G")]
    plus_g = g["etiquette_publiee"].ne("G").groupby(g["date_dpe"].dt.year).mean()
    return [{"annee": int(y), "rapport_mediane": float(v.median()), "rapport_p95": float(v.quantile(0.95)),
             "part_etiquette_changee": float(change.get(y, np.nan)), "part_G_plus_G_dans_la_base": float(plus_g.get(y, np.nan))}
            for y, v in r]


# ---------- Préparation de l'échantillon apparié ----------
def periode(d: pd.Series) -> pd.Series:
    a = d.dt.year
    return np.select([a <= 2022, a <= 2024], ["2022", "2023-2024"], "2025+")


def preparer(m: pd.DataFrame) -> pd.DataFrame:
    m = m.copy()
    m["trimestre"] = m["date"].dt.to_period("Q").astype(str)
    m["periode"] = periode(m["date"])
    m["log_prix"] = np.log(m["prix_m2"])
    m["log_surface"] = np.log(m["surface_reelle_bati"])
    m["maison"] = (m["type_local"] == "Maison").astype(float)
    m["appartement"] = 1 - m["maison"]
    m["commune_trim"] = m["code_commune"] + "_" + m["trimestre"]
    m["commune_trim_type"] = m["commune_trim"] + "_" + m["type_local"]
    m["periode_construction"] = m["periode_construction"].fillna("inconnue")
    m["pieces"] = m["nombre_pieces_principales"].fillna(0).clip(0, 6)
    for e in "ABCEFG":
        m[f"eti_{e}"] = (m["etiquette_dpe"] == e).astype(float)
    m["G_plus"] = ((m["etiquette_dpe"] == "G") & (m["conso_5_usages_par_m2_ef"] > 450)).astype(float)
    m["G_moins"] = m["eti_G"] - m["G_plus"]
    return m


def controles(m: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    epoque = pd.get_dummies(m["periode_construction"], prefix="ep", drop_first=True, dtype=float)
    pieces = pd.get_dummies(m["pieces"].astype(int), prefix="p", drop_first=True, dtype=float)
    m = pd.concat([m, epoque, pieces], axis=1)
    return m, ["log_surface", "maison"] + list(epoque.columns) + list(pieces.columns)


# ---------- 1. Event study ----------
def event_study(m: pd.DataFrame, etiquette: str = "G") -> pd.DataFrame:
    m, ctrl = controles(m)
    trimestres = sorted(m["trimestre"].unique())
    autres = [f"eti_{e}" for e in "ABCEFG" if e not in ("F", "G")]
    x = ctrl + autres
    for e in ("F", "G"):
        x.append(f"eti_{e}")
        for q in trimestres:
            if q != TRIMESTRE_REF:
                m[f"{e}x{q}"] = m[f"eti_{e}"] * (m["trimestre"] == q)
                x.append(f"{e}x{q}")
    res = regression_fe(m, "log_prix", x, "commune_trim", "code_commune")
    lignes = []
    for q in trimestres:
        poids = {f"eti_{etiquette}": 1.0} | ({f"{etiquette}x{q}": 1.0} if q != TRIMESTRE_REF else {})
        coef, se = combinaison(res, poids)
        n = int(((m["trimestre"] == q) & (m["etiquette_dpe"] == etiquette)).sum())
        lignes.append({"trimestre": q, "coef": coef, "se": se, "decote": np.expm1(coef),
                       "ic_bas": np.expm1(coef - 1.96 * se), "ic_haut": np.expm1(coef + 1.96 * se), "ventes": n})
    return pd.DataFrame(lignes)


# ---------- 2. Décote par période et triple différence ----------
def decote_par_periode(m: pd.DataFrame, traitements: tuple[str, ...] = ("eti_G",)) -> pd.DataFrame:
    m, ctrl = controles(m)
    x = ctrl + [f"eti_{e}" for e in "ABCEF" if f"eti_{e}" not in traitements]
    for t in traitements:
        x.append(t)
        for p in ("2023-2024", "2025+"):
            m[f"{t}x{p}"] = m[t] * (m["periode"] == p)
            x.append(f"{t}x{p}")
    res = regression_fe(m, "log_prix", x, "commune_trim", "code_commune")
    lignes = []
    for t in traitements:
        for p in PERIODES:
            coef, se = combinaison(res, {t: 1.0} | ({f"{t}x{p}": 1.0} if p != "2022" else {}))
            lignes.append({"groupe": t.replace("eti_", ""), "periode": p, "coef": coef, "se": se, "decote": np.expm1(coef),
                           "ventes": int((m[t].astype(bool) & (m["periode"] == p)).sum())})
        for p in ("2023-2024", "2025+"):
            lignes.append({"groupe": t.replace("eti_", ""), "periode": f"variation {p} vs 2022",
                           "coef": res.at[f"{t}x{p}", "coef"], "se": res.at[f"{t}x{p}", "se"],
                           "decote": np.expm1(res.at[f"{t}x{p}", "coef"]), "ventes": None})
    out = pd.DataFrame(lignes)
    out.attrs["n"] = res.attrs["n"]
    return out


def triple_difference(m: pd.DataFrame) -> dict:
    """Effet fixe commune × trimestre × type de bien ; G × période × appartement."""
    m, ctrl = controles(m)
    ctrl = [c for c in ctrl if c != "maison"]
    x = list(ctrl)
    for e in "ABCEF":
        m[f"eti_{e}_app"] = m[f"eti_{e}"] * m["appartement"]
        x += [f"eti_{e}", f"eti_{e}_app"]
    m["G_app"] = m["eti_G"] * m["appartement"]
    x += ["eti_G", "G_app"]
    for p in ("2023-2024", "2025+"):
        m[f"Gx{p}"] = m["eti_G"] * (m["periode"] == p)
        m[f"Gx{p}_app"] = m[f"Gx{p}"] * m["appartement"]
        x += [f"Gx{p}", f"Gx{p}_app"]
    res = regression_fe(m, "log_prix", x, "commune_trim_type", "code_commune")
    out = {}
    for p in ("2023-2024", "2025+"):
        out[p] = {"maisons": {"coef": res.at[f"Gx{p}", "coef"], "se": res.at[f"Gx{p}", "se"]},
                  "appartements": dict(zip(("coef", "se"), combinaison(res, {f"Gx{p}": 1, f"Gx{p}_app": 1}))),
                  "triple_difference": {"coef": res.at[f"Gx{p}_app", "coef"], "se": res.at[f"Gx{p}_app", "se"]}}
    out["n"] = res.attrs["n"]
    return out


# ---------- 3. Différence de discontinuités au seuil G ----------
def residualiser(m: pd.DataFrame) -> pd.DataFrame:
    """Prix et « prix prédit par les caractéristiques » nets des effets fixes et des contrôles, hors étiquette."""
    m, ctrl = controles(m)
    res = regression_fe(m, "log_prix", ctrl, "commune_trim", "code_commune")
    d = m[m.groupby("commune_trim")["log_prix"].transform("size") > 1].copy()
    pred = d[ctrl].to_numpy(float) @ res["coef"].to_numpy()
    pred = pd.Series(pred, index=d.index)
    pred_intra = pred - pred.groupby(d["commune_trim"]).transform("mean")
    d["indice_caracteristiques"] = pred_intra                                  # test d'équilibre (placebo)
    d["residu"] = d["log_prix"] - d.groupby("commune_trim")["log_prix"].transform("mean") - pred_intra
    return d


def diff_discontinuites(m: pd.DataFrame, seuil: float = 420, ges_max: float = 100) -> dict:
    d = residualiser(m)
    d = d[(d["emission_ges_5_usages_par_m2"] <= ges_max) & (d["surface_reelle_bati"] > 40)]
    x, g = d["conso_5_usages_par_m2_ep"].to_numpy(float), d["code_commune"].to_numpy()
    apres = (d["periode"] == "2025+").to_numpy()
    out = {"par_largeur": [], "par_periode": {}, "placebo_caracteristiques": {}}
    for h in (40, 60, 80, 100):
        for donut in (0, 5):
            r = discontinuite(x, d["residu"].to_numpy(), seuil, h, g, donut, periode=apres)
            out["par_largeur"].append({"largeur": h, "donut": donut} | {k: float(v) for k, v in r.items()})
    for p in PERIODES:
        s = (d["periode"] == p).to_numpy()
        out["par_periode"][p] = {k: float(v) for k, v in discontinuite(x[s], d["residu"].to_numpy()[s], seuil, 80, g[s]).items()}
    out["placebo_caracteristiques"] = {k: float(v) for k, v in
                                       discontinuite(x, d["indice_caracteristiques"].to_numpy(), seuil, 80, g).items()}
    # nuage par bin de 10 kWh pour le graphique
    fen = d[np.abs(x - seuil) <= 100]
    fen = fen.assign(bin=(np.floor((fen["conso_5_usages_par_m2_ep"] - seuil) / 10) * 10 + 5),
                     apres=np.where(fen["periode"] == "2025+", "2025+", "2022-2024"))
    out["nuage"] = fen.groupby(["apres", "bin"])["residu"].agg(["mean", "size"]).reset_index().to_dict("records")
    return out


# ---------- 4. Tri autour des seuils dans la base des DPE ----------
def dedoublonner(dpe: pd.DataFrame) -> pd.DataFrame:
    """Un DPE d'immeuble peut être décliné sur des dizaines d'appartements avec la même consommation :
    on garde une seule fois chaque couple (adresse, consommation) pour ne pas créer de faux pics."""
    return dpe.drop_duplicates(["coordonnee_cartographique_x_ban", "coordonnee_cartographique_y_ban", "conso_5_usages_par_m2_ep"])


def plafond_ges(c: float) -> float:
    """Pour un point c, plafond GES de la classe située juste sous le seuil suivant : dans ce sous-ensemble,
    c'est la consommation d'énergie qui décide de l'étiquette, donc la seule à pouvoir être « ajustée »."""
    for seuil, ges in SEUILS.items():
        if c <= seuil:
            return ges
    return 100


def balayage(dpe: pd.DataFrame, debut: int = 120, fin: int = 460, h: int = 15, bootstrap: int = 200, seed: int = 0) -> pd.DataFrame:
    """Saut de densité à chaque valeur entière de consommation, pour chaque année de DPE.
    Les seuils d'étiquette doivent ressortir nettement des autres valeurs s'il y a tri."""
    rng = np.random.default_rng(seed)
    p = dedoublonner(dpe[dpe["surface_habitable_logement"] > 40])
    p = p.assign(annee=p["date_dpe"].dt.year)
    k = np.arange(debut - h - 1, fin + h + 1)
    lignes = []
    for annee, g in p.groupby("annee"):
        ep, ges = g["conso_5_usages_par_m2_ep"].to_numpy(float), g["emission_ges_5_usages_par_m2"].to_numpy(float)
        comptes = {}
        for plafond in sorted(set(SEUILS.values())):
            v = ep[(ges <= plafond) & (ep >= k[0]) & (ep < k[-1] + 1)]
            comptes[plafond] = np.bincount(np.floor(v).astype(int) - k[0], minlength=len(k))[: len(k)].astype(float)
        for c in range(debut, fin + 1):
            n = comptes[plafond_ges(c)]
            theta = saut_densite(k, n, c, h)
            ligne = {"annee": int(annee), "point": c, "seuil": c in SEUILS, "saut_log": theta}
            if c in SEUILS or c in PLACEBOS:
                i = int(np.searchsorted(k, c))
                sims = [saut_densite(k, rng.poisson(n).astype(float), c, h) for _ in range(bootstrap)]
                ligne.update({"se": float(np.std(sims)), "n_fenetre": int(n[i - h:i + h].sum())})
            lignes.append(ligne)
    return pd.DataFrame(lignes)


def synthese_tri(b: pd.DataFrame) -> pd.DataFrame:
    """Pour chaque seuil et année : saut en %, et rang parmi toutes les valeurs balayées cette année-là."""
    lignes = []
    for annee, g in b.groupby("annee"):
        autres = g.loc[~g["seuil"], "saut_log"].dropna()
        for _, r in g[g["seuil"] | g["point"].isin(PLACEBOS)].iterrows():
            lignes.append({"annee": annee, "point": r["point"], "enjeu": ENJEU.get(r["point"], "placebo (pas un seuil)"),
                           "exces_densite": float(np.expm1(r["saut_log"])), "se_log": r.get("se"), "n_fenetre": r.get("n_fenetre"),
                           "rang_sur_balayage": int((g["saut_log"] > r["saut_log"]).sum() + 1), "valeurs_balayees": int(g["saut_log"].notna().sum()),
                           "seuil_99e_centile_hors_seuils": float(np.expm1(autres.quantile(0.99)))})
    return pd.DataFrame(lignes)


def tri_par_sous_groupe(dpe: pd.DataFrame, colonne: str, points=(250, 330, 420), h: int = 15, min_fenetre: int = 200) -> pd.DataFrame:
    """Saut de densité aux seuils pour chaque modalité d'une colonne (mois, énergie de chauffage, version du DPE...)."""
    p = dedoublonner(dpe[dpe["surface_habitable_logement"] > 40])
    lignes = []
    for c in points:
        k = np.arange(c - h, c + h)
        sous = p[(p["emission_ges_5_usages_par_m2"] <= SEUILS[c]) & (p["conso_5_usages_par_m2_ep"] >= k[0]) & (p["conso_5_usages_par_m2_ep"] < k[-1] + 1)]
        for modalite, g in sous.groupby(colonne):
            n = np.bincount(np.floor(g["conso_5_usages_par_m2_ep"]).astype(int) - k[0], minlength=len(k))[: len(k)].astype(float)
            if n.sum() >= min_fenetre:
                lignes.append({"point": c, colonne: str(modalite), "n_fenetre": int(n.sum()),
                               "exces_densite": float(np.expm1(saut_densite(k, n, c, h)))})
    return pd.DataFrame(lignes)


def histogrammes(dpe: pd.DataFrame, seuil: int = 420) -> dict:
    p = dedoublonner(dpe[(dpe["surface_habitable_logement"] > 40) & (dpe["emission_ges_5_usages_par_m2"] <= SEUILS[seuil])])
    p = p.assign(annee=p["date_dpe"].dt.year)
    return {str(a): bunching(g["conso_5_usages_par_m2_ep"].to_numpy(float), seuil) for a, g in p.groupby("annee")}


# ---------- 4 bis. Rupture de 2026 : ce qui distingue les diagnostics accumulés sous les seuils ----------
ETIQUETTES_EP = [(70, "A"), (110, "B"), (180, "C"), (250, "D"), (330, "E"), (420, "F")]
ETIQUETTES_GES = [(6, "A"), (11, "B"), (30, "C"), (50, "D"), (70, "E"), (100, "F")]


def etiquette_attendue(ep: pd.Series, ges: pd.Series) -> pd.Series:
    """Étiquette recalculée à partir des deux valeurs publiées (la plus mauvaise des deux), au-delà de 40 m²."""
    def lettre(v, bornes):
        return np.select([v < b for b, _ in bornes], [l for _, l in bornes], "G")
    a, b = lettre(ep.to_numpy(float), ETIQUETTES_EP), lettre(ges.to_numpy(float), ETIQUETTES_GES)
    return pd.Series(np.where(a >= b, a, b), index=ep.index)       # « G » > « A » : la plus mauvaise lettre


def rupture_2026(dpe: pd.DataFrame, points=(250, 330, 420)) -> dict:
    """Compare, de part et d'autre de chaque seuil, les diagnostics de 2025 et de 2026 :
    - rapport énergie primaire / énergie finale (si seule la valeur primaire était « plafonnée », le rapport
      chuterait juste sous le seuil) ;
    - part de chauffage électrique (seul usage touché par le coefficient 1,9) ;
    - cohérence entre l'étiquette publiée et celle qu'on recalcule à partir des valeurs publiées ;
    - part des DPE qui en remplacent un autre (diagnostic refait), et pour ceux dont l'original est dans la
      base, la consommation de l'original."""
    p = dedoublonner(dpe[dpe["surface_habitable_logement"] > 40]).copy()
    p["annee"] = p["date_dpe"].dt.year
    p["ratio_ep_ef"] = p["conso_5_usages_par_m2_ep"] / p["conso_5_usages_par_m2_ef"].where(p["conso_5_usages_par_m2_ef"] > 0)
    p["coherente"] = etiquette_attendue(p["conso_5_usages_par_m2_ep"], p["emission_ges_5_usages_par_m2"]).eq(p["etiquette_dpe"])
    rempl = p["numero_dpe_remplace"].fillna("").astype(str).str.strip() if "numero_dpe_remplace" in p else pd.Series("", index=p.index)
    p["refait"] = rempl.ne("") & rempl.ne("nan")
    origine = dpe.drop_duplicates("numero_dpe").set_index("numero_dpe")["conso_5_usages_par_m2_ep"]
    p["ep_original"] = rempl.map(origine)
    bandes = {"loin dessous": (-30, -15), "juste dessous": (-5, 0), "juste dessus": (0, 5), "loin dessus": (15, 30)}
    lignes = []
    for c in points:
        q = p[p["emission_ges_5_usages_par_m2"] <= SEUILS[c]]
        for a in (2024, 2025, 2026):
            for nom, (g, d) in bandes.items():
                b = q[(q["annee"] == a) & (q["conso_5_usages_par_m2_ep"] >= c + g) & (q["conso_5_usages_par_m2_ep"] < c + d)]
                if len(b) == 0:
                    continue
                orig = b["ep_original"].dropna()
                lignes.append({"seuil": c, "annee": a, "bande": nom, "n": len(b),
                               "ratio_ep_ef_median": float(b["ratio_ep_ef"].median()),
                               "part_electricite": float(b["type_energie_principale_chauffage"].eq("Électricité").mean()),
                               "part_etiquette_coherente": float(b["coherente"].mean()),
                               "part_dpe_refaits": float(b["refait"].mean()),
                               "refaits_original_connu": int(len(orig)),
                               "part_original_au_dessus_du_seuil": float((orig >= c).mean()) if len(orig) else None,
                               "ecart_median_avec_original": float((b.loc[orig.index, "conso_5_usages_par_m2_ep"] - orig).median()) if len(orig) else None})
    return {"bandes": lignes}


# ---------- 5. Volumes ----------
def volumes(m: pd.DataFrame, dpe: pd.DataFrame) -> dict:
    v = m.groupby(["trimestre", "type_local"]).agg(ventes=("eti_G", "size"), part_G=("eti_G", "mean"),
                                                   part_F=("eti_F", "mean")).reset_index()
    p = dpe.assign(trimestre=dpe["date_dpe"].dt.to_period("Q").astype(str))
    d = p.groupby("trimestre").agg(diagnostics=("etiquette_dpe", "size"),
                                   part_G=("etiquette_dpe", lambda s: (s == "G").mean()),
                                   part_F=("etiquette_dpe", lambda s: (s == "F").mean())).reset_index()
    return {"ventes": v.round(4).to_dict("records"), "diagnostics": d.round(4).to_dict("records")}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    dpe_publie, ventes = charger_dpe(), charger_ventes()
    dpe = reconstituer_valeurs_d_origine(dpe_publie)
    dpe_publie = dpe.assign(conso_5_usages_par_m2_ep=dpe["conso_ep_publiee"], etiquette_dpe=dpe["etiquette_publiee"])
    m = preparer(apparier(ventes, dpe))
    m = m[m["date"] >= "2022-01-01"]
    print(f"{len(ventes):,} ventes, {len(dpe):,} DPE, {len(m):,} ventes appariées, dont {int(m['eti_G'].sum()):,} classées G")
    principal = m[m["surface_reelle_bati"] > 40]       # seuils d'étiquette inchangés au-delà de 40 m² (réforme de juillet 2024)
    res = {
        "departements": DEPARTEMENTS,
        "ventes": int(len(ventes)), "diagnostics": int(len(dpe)), "ventes_appariees": int(len(m)),
        "ventes_appariees_plus_40m2": int(len(principal)),
        "ventes_par_etiquette": principal["etiquette_dpe"].value_counts().sort_index().to_dict(),
        "ventes_par_etiquette_publiee": principal["etiquette_publiee"].value_counts().sort_index().to_dict() if "etiquette_publiee" in principal else {},
        "periode_ventes": [str(m["date"].min().date()), str(m["date"].max().date())],
        "controle_coefficient": controle_coefficient(dpe),
    }
    es = event_study(principal)
    es.to_csv(OUT / "event_study_G.csv", index=False)
    event_study(principal, "F").to_csv(OUT / "event_study_F.csv", index=False)
    for seg, s in principal.groupby("type_local"):
        event_study(s).to_csv(OUT / f"event_study_G_{seg.lower()}.csv", index=False)
    per = decote_par_periode(principal)
    res["decote_par_periode"] = per.to_dict("records")
    res["decote_par_periode_segment"] = {seg: decote_par_periode(s).to_dict("records") for seg, s in principal.groupby("type_local")}
    res["decote_par_periode_toutes_surfaces"] = decote_par_periode(m).to_dict("records")
    if principal["G_plus"].sum() > 50:
        res["g_plus_g_moins"] = decote_par_periode(principal, ("G_plus", "G_moins")).to_dict("records")
    res["triple_difference"] = triple_difference(principal)
    res["discontinuite_420"] = diff_discontinuites(m)
    b = balayage(dpe)
    b.to_csv(OUT / "balayage_densite.csv.gz", index=False)
    tri = synthese_tri(b)
    tri.to_csv(OUT / "tri_aux_seuils.csv", index=False)
    res["tri_aux_seuils"] = tri.to_dict("records")
    res["tri_aux_seuils_valeurs_publiees"] = synthese_tri(balayage(dpe_publie)).to_dict("records")
    dpe["mois"] = dpe["date_dpe"].dt.to_period("M").astype(str)
    dpe["chauffage"] = np.where(dpe["type_energie_principale_chauffage"].eq("Électricité"), "électricité", "autres énergies")
    dpe["annee_dpe"] = dpe["date_dpe"].dt.year
    res["tri_mensuel"] = tri_par_sous_groupe(dpe[dpe["date_dpe"] >= "2024-01-01"], "mois").to_dict("records")
    res["tri_par_chauffage"] = tri_par_sous_groupe(dpe.assign(g=dpe["annee_dpe"].astype(str) + " · " + dpe["chauffage"]), "g").to_dict("records")
    if "version_dpe" in dpe:
        res["tri_par_version"] = tri_par_sous_groupe(dpe[dpe["date_dpe"] >= "2025-01-01"], "version_dpe").to_dict("records")
    res["histogrammes"] = {str(s): histogrammes(dpe, s) for s in (250, 330, 420)}
    res["histogrammes_valeurs_publiees"] = {str(s): histogrammes(dpe_publie, s) for s in (250, 330, 420)}
    res["rupture_2026"] = rupture_2026(dpe_publie)
    res["volumes"] = volumes(principal, dpe)
    res["prix_median_G"] = float(principal.loc[principal["eti_G"] == 1, "valeur_fonciere"].median())
    (OUT / "resultats.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
    print(per.round(4).to_string())
    print(json.dumps({k: res[k] for k in ("triple_difference",)}, default=float, indent=1)[:1500])
    print(tri[tri["point"].isin([180, 250, 330, 420, 300])].round(3).to_string())


if __name__ == "__main__":
    main()
