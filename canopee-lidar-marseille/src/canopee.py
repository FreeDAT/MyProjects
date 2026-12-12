"""Ombre et chaleur à Marseille, carreau par carreau : le LiDAR HD croisé avec les carreaux de l'Insee.

1. Indicateurs de forme urbaine par carreau de 200 m : canopée (végétation de plus de 3 m hors bâtiments), emprise et
   hauteur du bâti, sol libre, mètres carrés d'arbres par habitant.
2. Lien entre canopée et température de surface l'été (Landsat, projet îlots de chaleur), à forme urbaine, relief et
   arrondissement comparables, avec des erreurs types groupées par carré d'un kilomètre.
3. Où planter en priorité : indice de chaleur, de manque d'ombre, de personnes vulnérables et de pauvreté, et
   simulation d'un plan de plantation selon plusieurs stratégies de ciblage.
4. Typologie des tissus urbains (k-moyennes sur la forme du bâti, l'âge des logements et la densité).
5. Qui a accès à l'ombre : canopée et chaleur par décile de niveau de vie.
6. Contrôles : hauteur LiDAR contre hauteur de la BD TOPO, canopée LiDAR contre indice de végétation Landsat.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "outputs"
DOCS = ROOT / "docs"
CHALEUR = ROOT.parent / "ilots-de-chaleur-marseille" / "outputs" / "carreaux.csv.gz"
SURFACE = 40_000                  # m² d'un carreau de 200 m
VERS_WGS = Transformer.from_crs("EPSG:3035", "EPSG:4326", always_xy=True)
VERS_2154 = Transformer.from_crs("EPSG:3035", "EPSG:2154", always_xy=True)
POIDS = {"chaleur": 0.35, "ombre": 0.20, "vulnerables": 0.30, "pauvrete": 0.15}
PLAN = {"arbres": 20_000, "couronne_m2": 40.0, "part_plantable": 0.10}
GRAINE = 0
TYPES = 6
VARIABLES_TYPES = {"emprise": "part du sol bâtie", "hauteur_log": "hauteur du bâti", "canopee": "canopée", "libre": "sol libre",
                   "collectif": "logements collectifs", "av45": "logements d'avant 1945", "p46_90": "logements de 1946 à 1990",
                   "ap90": "logements d'après 1990", "densite_log": "densité de population"}
MOTS = {"emprise": ("bâti serré", "bâti espacé"), "hauteur_log": ("immeubles hauts", "bâti bas"), "canopee": ("très arboré", "peu d'arbres"),
        "libre": ("beaucoup d'espace ouvert", "peu d'espace ouvert"), "collectif": ("logements collectifs", "maisons individuelles"),
        "av45": ("bâti ancien", "peu de bâti ancien"), "p46_90": ("construit de 1946 à 1990", "peu de bâti 1946-1990"),
        "ap90": ("construit après 1990", "peu de bâti récent"), "densite_log": ("très peuplé", "peu peuplé")}


# ---------- Assemblage ----------
def assembler_tuiles(dossier: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    t = pd.concat([pd.read_parquet(f) for f in sorted(dossier.glob("*.parquet")) if not f.stem.endswith("_bat")], ignore_index=True)
    s = t.drop(columns="tuile").groupby("cle", as_index=False).sum()
    s["x3035"], s["y3035"] = (s.cle // 10_000_000).astype(float), (s.cle % 10_000_000).astype(float)
    bats = [pd.read_parquet(f) for f in sorted(dossier.glob("*_bat.parquet"))]
    b = pd.concat(bats, ignore_index=True) if bats else pd.DataFrame(columns=["cleabs", "hauteur_bdtopo", "px", "h_lidar"])
    b = b.sort_values("px").drop_duplicates("cleabs", keep="last")      # un bâtiment à cheval sur deux tuiles : la plus grande part
    return s.drop(columns="cle"), b


def indicateurs(c: pd.DataFrame, s: pd.DataFrame) -> pd.DataFrame:
    d = c.merge(s, on=["x3035", "y3035"], how="left")
    v = d["valides"].where(d["valides"] > 0)
    d["couverture"] = (d["px"] / SURFACE).clip(upper=1).fillna(0)
    d["part_valide"] = (d["valides"] / d["px"]).fillna(0)
    d["qualite"] = (d["couverture"] >= 0.95) & (d["part_valide"] >= 0.7)
    d["canopee"], d["emprise"], d["bas"], d["libre"] = d["arbre"] / v, d["bati"] / v, d["bas"] / v, d["libre"] / v
    d["hauteur_bati"] = (d["h_bati"] / d["bati_haut"].where(d["bati_haut"] > 0)).fillna(0)
    d["volume"] = d["h_bati"] / v                                      # m³ bâtis par m² de sol
    d["hauteur_arbres"] = d["h_arbre"] / d["arbre"].where(d["arbre"] > 0)
    d["arbres_m2_hab"] = d["arbre"] / d["ind"].where(d["ind"] > 0)
    d["surface_ha"] = v / 10_000
    d["densite"] = d["ind"] / d["surface_ha"]
    d["niveau_vie"] = d["ind_snv"] / d["ind"]
    d["pauvrete"] = (d["men_pauv"] / d["men"]).clip(0, 1)
    d["collectif"] = (d["men_coll"] / d["men"]).clip(0, 1)
    d["vulnerables"] = d[["ind_0_3", "ind_4_5", "ind_65_79", "ind_80p"]].sum(axis=1)
    d["part_vulnerables"] = d["vulnerables"] / d["ind"]
    d["part_65p"] = (d["ind_65_79"] + d["ind_80p"]) / d["ind"]
    logements = d[["log_av45", "log_45_70", "log_70_90", "log_ap90"]].sum(axis=1).where(lambda x: x > 0)
    d["av45"], d["p46_90"], d["ap90"] = d["log_av45"] / logements, (d["log_45_70"] + d["log_70_90"]) / logements, d["log_ap90"] / logements
    lon, lat = VERS_WGS.transform(d["x3035"].to_numpy() + 100, d["y3035"].to_numpy() + 100)
    d["lon"], d["lat"] = lon, lat
    return d


def ajouter_chaleur(d: pd.DataFrame, fichier: Path = CHALEUR) -> pd.DataFrame:
    """Écart de température de surface l'été (Landsat 8 et 9, juin à août) et indice de végétation, calculés par le projet
    îlots de chaleur sur la même grille ; ses coordonnées sont les centres des carreaux."""
    if not fichier.exists():
        d["temperature"], d["ndvi"] = np.nan, np.nan
        return d
    h = pd.read_csv(fichier)[["x", "y", "ecart_temperature", "ndvi"]]
    h["x3035"], h["y3035"] = h["x"] - 100, h["y"] - 100
    return d.merge(h.drop(columns=["x", "y"]).rename(columns={"ecart_temperature": "temperature"}), on=["x3035", "y3035"], how="left")


def ajouter_relief(d: pd.DataFrame, fichier: Path) -> pd.DataFrame:
    """Altitude du centre du carreau et distance à la mer (pixels sans altitude ou à moins de 0,5 m) sur le relief à 25 m."""
    from scipy.ndimage import distance_transform_edt
    r = np.load(fichier)
    z, (x0, y0, x1, y1) = r["z"], r["bbox"]
    res = (x1 - x0) / z.shape[1]
    mer = np.isnan(z) | (z <= 0.5)
    dist = distance_transform_edt(~mer) * res
    x, y = VERS_2154.transform(d["x3035"].to_numpy() + 100, d["y3035"].to_numpy() + 100)
    col = np.clip(((np.asarray(x) - x0) / res).astype(int), 0, z.shape[1] - 1)
    lig = np.clip(((y1 - np.asarray(y)) / res).astype(int), 0, z.shape[0] - 1)
    d["altitude"], d["distance_mer_km"] = z[lig, col], dist[lig, col] / 1000
    return d


# ---------- Canopée et chaleur ----------
def modele_chaleur(d: pd.DataFrame) -> dict:
    """Température de surface en fonction de la canopée, à forme urbaine, relief et arrondissement comparables.
    Les parts du sol (arbres, bâti, végétation basse, sol libre) font 100 % : le sol libre sert de référence, si bien que le
    coefficient de la canopée mesure l'écart associé à 10 points de sol libre remplacés par des arbres, le cas d'une plantation.
    Erreurs types groupées par carré d'un kilomètre, car les carreaux voisins se ressemblent."""
    import statsmodels.formula.api as smf
    m = d.dropna(subset=["temperature", "canopee", "emprise", "bas", "hauteur_bati", "altitude", "distance_mer_km"]).copy()
    m = m[m.qualite]
    m["canopee10"], m["emprise10"], m["bas10"] = 10 * m.canopee, 10 * m.emprise, 10 * m.bas
    m["altitude100"], m["mer"] = m.altitude / 100, np.log1p(m.distance_mer_km)
    groupes = m["idcar_1km"].astype("category").cat.codes
    formules = {"complet": "temperature ~ canopee10 + emprise10 + bas10 + hauteur_bati + altitude100 + mer + C(arrondissement)",
                "sans_arrondissement": "temperature ~ canopee10 + emprise10 + bas10 + hauteur_bati + altitude100 + mer",
                "canopee_seule": "temperature ~ canopee10"}
    out = {}
    for nom, f in formules.items():
        r = smf.ols(f, data=m).fit(cov_type="cluster", cov_kwds={"groups": groupes})
        ic = r.conf_int().loc["canopee10"]
        out[nom] = {"canopee_10pt": float(r.params["canopee10"]), "bas": float(ic[0]), "haut": float(ic[1]), "r2": float(r.rsquared), "n": int(r.nobs)}
        if nom == "complet":
            out["coefficients"] = {k: {"valeur": float(r.params[k]), "bas": float(r.conf_int().loc[k, 0]), "haut": float(r.conf_int().loc[k, 1])}
                                   for k in ["canopee10", "emprise10", "bas10", "hauteur_bati", "altitude100", "mer"]}
    # validation hors échantillon par blocs d'un kilomètre : le modèle prévoit-il des quartiers qu'il n'a pas vus ?
    from sklearn.model_selection import GroupKFold
    for nom, f in (("avec_canopee", formules["sans_arrondissement"]), ("sans_canopee", formules["sans_arrondissement"].replace("canopee10 + ", ""))):
        pred = np.full(len(m), np.nan)
        for app, tst in GroupKFold(5).split(m, groups=groupes):
            pred[tst] = smf.ols(f, data=m.iloc[app]).fit().predict(m.iloc[tst])
        out[f"r2_blocs_{nom}"] = float(1 - ((m.temperature - pred) ** 2).sum() / ((m.temperature - m.temperature.mean()) ** 2).sum())
    q = pd.qcut(m.canopee, 10, labels=False, duplicates="drop")
    out["par_decile_canopee"] = [{"canopee": float(g.canopee.mean()), "temperature": float(g.temperature.mean()), "carreaux": int(len(g))}
                                 for _, g in m.groupby(q)]
    return out


# ---------- Où planter ----------
def rangs(d: pd.DataFrame) -> pd.DataFrame:
    """Rangs centiles (0 à 1) des quatre composantes de l'indice, parmi les carreaux comparables."""
    r = pd.DataFrame(index=d.index)
    r["chaleur"] = d.temperature.rank(pct=True)
    r["ombre"] = (1 - d.canopee).rank(pct=True)
    r["vulnerables"] = (d.vulnerables / d.surface_ha).rank(pct=True)
    r["pauvrete"] = d.pauvrete.rank(pct=True)
    return r.fillna(0.5)


def indice(r: pd.DataFrame, poids: dict = POIDS) -> pd.Series:
    w = pd.Series(poids, dtype=float)
    return (r[w.index] * w).sum(axis=1) / w.sum()


def planter(d: pd.DataFrame, ordre: np.ndarray, beta_10pt: float, arbres: int = PLAN["arbres"], couronne_m2: float = PLAN["couronne_m2"],
            part_plantable: float = PLAN["part_plantable"]) -> dict:
    """Répartit les arbres carreau par carreau dans l'ordre donné, jusqu'à la capacité de chacun (une part du sol libre).
    Gain de température : coefficient du modèle × points de canopée gagnés. C'est une extrapolation d'une relation observée
    entre carreaux, à lire comme un ordre de grandeur, pas comme une prévision."""
    capacite = np.floor(part_plantable * d["libre_m2"].to_numpy() / couronne_m2).astype(int)
    n = np.zeros(len(d), int)
    reste = arbres
    for i in ordre:
        if reste <= 0:
            break
        n[i] = min(capacite[i], reste)
        reste -= n[i]
    gain_pt = 100 * n * couronne_m2 / d["valides"].to_numpy()
    baisse = -beta_10pt * gain_pt / 10                          # °C de surface en moins
    vuln, hab = d["vulnerables"].to_numpy(), d["ind"].to_numpy()
    return {"arbres_plantes": int(n.sum()), "carreaux": int((n > 0).sum()), "habitants_concernes": float(hab[n > 0].sum()),
            "vulnerables_concernes": float(vuln[n > 0].sum()), "baisse_moyenne": float(np.average(baisse[n > 0], weights=hab[n > 0])) if (n > 0).any() else 0.0,
            "vulnerables_degres": float((vuln * baisse).sum()), "habitants_degres": float((hab * baisse).sum()), "arbres": n}


def strategies(d: pd.DataFrame, score: pd.Series, beta: float) -> dict:
    ordres = {"priorite": np.argsort(-score.to_numpy(), kind="stable"), "chaleur": np.argsort(-d.temperature.fillna(-99).to_numpy(), kind="stable"),
              "espace": np.argsort(-d.libre_m2.to_numpy(), kind="stable"),
              "hasard": np.random.default_rng(GRAINE).permutation(len(d))}
    out = {k: {kk: v for kk, v in planter(d, o, beta).items() if kk != "arbres"} for k, o in ordres.items()}
    return out


def sensibilite(d: pd.DataFrame, r: pd.DataFrame, beta: float, tirages: int = 300) -> dict:
    """Le plan dépend-il des poids ? On tire des poids au hasard (loi de Dirichlet) et on regarde quelle part des carreaux
    du plan par défaut reste dans le plan, et quelle part de son bénéfice pour les personnes fragiles est conservée."""
    rng = np.random.default_rng(GRAINE)
    base = planter(d, np.argsort(-indice(r).to_numpy(), kind="stable"), beta)
    choisis = base["arbres"] > 0
    communs, gains = [], []
    for _ in range(tirages):
        w = dict(zip(POIDS, rng.dirichlet(np.ones(len(POIDS)))))
        p = planter(d, np.argsort(-indice(r, w).to_numpy(), kind="stable"), beta)
        communs.append(float(((p["arbres"] > 0) & choisis).sum() / choisis.sum()))
        gains.append(p["vulnerables_degres"] / base["vulnerables_degres"])
    return {"tirages": tirages, "carreaux_communs_mediane": float(np.median(communs)), "carreaux_communs_p10": float(np.quantile(communs, 0.1)),
            "gain_relatif_mediane": float(np.median(gains)), "gain_relatif_p10": float(np.quantile(gains, 0.1))}


# ---------- Typologie ----------
PROTOTYPES = {
    "Centre dense et faubourgs": {"emprise": 1.5, "densite_log": 1.0, "collectif": 0.7, "canopee": -0.7, "libre": -0.5},
    "Grands ensembles et résidences de 1946 à 1990": {"p46_90": 1.5, "collectif": 0.8, "hauteur_log": 0.8, "av45": -0.7},
    "Quartiers récents": {"ap90": 1.5, "p46_90": -0.7, "av45": -0.5},
    "Noyaux villageois et maisons anciennes": {"av45": 1.5, "collectif": -0.8, "hauteur_log": -0.6},
    "Collines et pavillons arborés": {"canopee": 1.5, "densite_log": -1.0, "collectif": -1.0, "emprise": -0.8},
    "Espaces ouverts et zones d'activité": {"libre": 1.5, "densite_log": -1.2, "emprise": -0.5},
}


def nommer(centres: pd.DataFrame) -> list[str]:
    """Nom de chaque groupe : le prototype de tissu urbain le plus proche de son centre (profil centré réduit), chaque nom
    servant une fois (affectation hongroise). Les traits mesurés restent affichés à côté du nom."""
    from scipy.optimize import linear_sum_assignment
    P = pd.DataFrame(PROTOTYPES).T.reindex(columns=centres.columns).fillna(0.0)
    P = P.div(np.sqrt((P ** 2).sum(axis=1)), axis=0)
    score = centres.to_numpy() @ P.to_numpy().T
    lignes, cols = linear_sum_assignment(-score)
    noms = [""] * len(centres)
    for i, j in zip(lignes, cols):
        noms[i] = P.index[j]
    return noms

def typologie(d: pd.DataFrame, k: int = TYPES) -> tuple[pd.Series, list[dict]]:
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler
    m = d.copy()
    m["hauteur_log"], m["densite_log"] = np.log1p(m.hauteur_bati), np.log1p(m.densite)
    X = m[list(VARIABLES_TYPES)].fillna(m[list(VARIABLES_TYPES)].median())
    z = StandardScaler().fit_transform(X)
    km = KMeans(k, n_init=20, random_state=GRAINE).fit(z)
    centres = pd.DataFrame(km.cluster_centers_, columns=list(VARIABLES_TYPES))
    taille = pd.Series(km.labels_).value_counts()
    rang = {c: r for r, c in enumerate(taille.index)}            # type 1 = le plus fréquent
    lab = pd.Series([rang[x] for x in km.labels_], index=d.index)
    noms = nommer(centres)
    profils = []
    for c in taille.index:
        g = d[km.labels_ == c]
        w = g.ind.clip(lower=1)
        cz = centres.loc[c]
        traits = [MOTS[v][0] if cz[v] > 0 else MOTS[v][1] for v in cz.abs().sort_values(ascending=False).index[:3]]
        profils.append({"type": rang[c] + 1, "nom": noms[c], "description": ", ".join(traits), "carreaux": int(len(g)), "habitants": float(g.ind.sum()),
                        "centre_z": {v: float(cz[v]) for v in VARIABLES_TYPES},
                        **{v: float(np.average(g[v].fillna(g[v].median() if g[v].notna().any() else 0), weights=w))
                           for v in ["emprise", "hauteur_bati", "canopee", "libre", "collectif", "av45", "p46_90", "ap90", "densite",
                                     "niveau_vie", "pauvrete", "part_65p"]},
                        "temperature": float(np.average(g.temperature.fillna(g.temperature.mean() if g.temperature.notna().any() else 0), weights=w)),
                        "arbres_m2_hab": float(g.arbre.sum() / max(g.ind.sum(), 1))})
    return lab + 1, sorted(profils, key=lambda p: p["type"])


# ---------- Accès à l'ombre ----------
def deciles_niveau_vie(d: pd.DataFrame) -> list[dict]:
    """Déciles de niveau de vie des carreaux, pondérés par les habitants (chaque décile regroupe un dixième des habitants)."""
    m = d.dropna(subset=["niveau_vie"]).sort_values("niveau_vie")
    cum = m.ind.cumsum() / m.ind.sum()
    m["decile"] = np.minimum((cum * 10).apply(np.ceil).astype(int), 10)
    out = []
    for k, g in m.groupby("decile"):
        w = g.ind
        t = g.dropna(subset=["temperature"])
        out.append({"decile": int(k), "habitants": float(w.sum()), "niveau_vie": float(np.average(g.niveau_vie, weights=w)),
                    "canopee": float(np.average(g.canopee.fillna(0), weights=w)), "arbres_m2_hab": float(g.arbre.sum() / w.sum()),
                    "temperature": float(np.average(t.temperature, weights=t.ind)) if len(t) else None,
                    "part_vulnerables": float(g.vulnerables.sum() / w.sum()), "libre": float(np.average(g.libre.fillna(0), weights=w))})
    return out


def arrondissements(d: pd.DataFrame) -> list[dict]:
    out = []
    for a, g in d.groupby("arrondissement"):
        t = g.dropna(subset=["temperature"])
        out.append({"arrondissement": a, "nom": f"{int(a[-2:])}e", "habitants": float(g.ind.sum()), "carreaux": int(len(g)),
                    "canopee": float(g.arbre.sum() / g.valides.sum()), "arbres_m2_hab": float(g.arbre.sum() / g.ind.sum()),
                    "emprise": float(g.bati.sum() / g.valides.sum()),
                    "temperature": float(np.average(t.temperature, weights=t.ind)) if len(t) else None,
                    "niveau_vie": float(np.average(g.niveau_vie.fillna(g.niveau_vie.median()), weights=g.ind))})
    return out


# ---------- Contrôles ----------
def controles(d: pd.DataFrame, b: pd.DataFrame, sources: dict) -> dict:
    from scipy.stats import spearmanr
    bb = b.dropna(subset=["hauteur_bdtopo", "h_lidar"])
    bb = bb[(bb.hauteur_bdtopo > 0) & (bb.px >= 20)]
    ecart = (bb.h_lidar - bb.hauteur_bdtopo).abs()
    q = d[d.qualite]
    nd = q.dropna(subset=["ndvi", "canopee"])
    return {"carreaux": int(len(d)), "carreaux_qualite": int(d.qualite.sum()), "habitants": float(d.ind.sum()),
            "habitants_qualite": float(q.ind.sum()), "part_pixels_valides": float(d.valides.sum() / d.px.sum()),
            "carreaux_avec_chaleur": int(d.temperature.notna().sum()), "habitants_avec_chaleur": float(d.loc[d.temperature.notna(), "ind"].sum()),
            "carreaux_estimes_insee": int((d.get("i_est_200", 0) == 1).sum()), "tuiles": sources.get("tuiles"), "tuiles_en_echec": len(sources.get("echecs", [])),
            "batiments_compares": int(len(bb)), "hauteur_correlation": float(np.corrcoef(bb.h_lidar, bb.hauteur_bdtopo)[0, 1]) if len(bb) > 2 else None,
            "hauteur_ecart_median_m": float(ecart.median()) if len(bb) else None, "hauteur_part_moins_3m": float((ecart < 3).mean()) if len(bb) else None,
            "canopee_ndvi_spearman": float(spearmanr(nd.canopee, nd.ndvi)[0]) if len(nd) > 10 else None}


def propre(x):
    if isinstance(x, dict):
        return {k: propre(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [propre(v) for v in x]
    if isinstance(x, (float, np.floating)):
        return None if not np.isfinite(x) else float(x)
    if isinstance(x, np.integer):
        return int(x)
    return x


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    c = pd.read_parquet(DATA / "carreaux.parquet")
    s, b = assembler_tuiles(DATA / "tuiles")
    sources = json.loads((DATA / "sources.json").read_text()) if (DATA / "sources.json").exists() else {}
    d = indicateurs(c, s)
    d = ajouter_chaleur(d)
    d = ajouter_relief(d, DATA / "relief.npz")
    d["libre_m2"] = d["libre"].fillna(0) * d["valides"].fillna(0)
    ctrl = controles(d, b, sources)
    print(json.dumps(ctrl, indent=1))

    q = d[d.qualite].reset_index(drop=True)
    chaleur = modele_chaleur(q)
    beta = chaleur["complet"]["canopee_10pt"]
    print(json.dumps({k: v for k, v in chaleur.items() if k != "par_decile_canopee"}, indent=1))

    p = q.dropna(subset=["temperature"]).reset_index(drop=True)
    r = rangs(p)
    p["priorite"] = indice(r)
    strat = strategies(p, p.priorite, beta)
    plan = planter(p, np.argsort(-p.priorite.to_numpy(), kind="stable"), beta)
    p["arbres_plan"] = plan.pop("arbres")
    robustesse = sensibilite(p, r, beta)
    print(json.dumps(robustesse, indent=1))
    print(json.dumps(strat, indent=1))

    q["type"], profils = typologie(q)
    dec = deciles_niveau_vie(q)
    arr = arrondissements(q)
    w = q.ind
    resume = {"habitants": float(w.sum()), "carreaux": int(len(q)), "canopee": float(q.arbre.sum() / q.valides.sum()),
              "arbres_m2_hab": float(q.arbre.sum() / w.sum()), "emprise": float(q.bati.sum() / q.valides.sum()),
              "libre": float((q.libre * q.valides).sum() / q.valides.sum()), "hauteur_bati": float(q.h_bati.sum() / q.bati_haut.sum()),
              "canopee_mediane_carreau": float(q.canopee.median()),
              "habitants_canopee_moins_10": float(w[q.canopee < 0.10].sum()), "part_habitants_canopee_moins_10": float(w[q.canopee < 0.10].sum() / w.sum())}
    resultats = {"resume": resume, "controles": ctrl, "chaleur": chaleur, "poids": POIDS, "plan": PLAN, "strategies": strat,
                 "plan_priorite": plan, "sensibilite": robustesse, "types": profils, "deciles": dec, "arrondissements": arr,
                 "variables_types": VARIABLES_TYPES}
    (OUT / "resultats.json").write_text(json.dumps(propre(resultats), ensure_ascii=False, indent=1))

    cols = ["idcar_200m", "arrondissement", "lon", "lat", "ind", "vulnerables", "niveau_vie", "pauvrete", "canopee", "arbres_m2_hab", "emprise",
            "hauteur_bati", "volume", "libre", "bas", "hauteur_arbres", "collectif", "av45", "p46_90", "ap90", "densite", "temperature",
            "ndvi", "altitude", "distance_mer_km", "type", "qualite"]
    table = q.merge(p[["idcar_200m", "priorite", "arbres_plan"]], on="idcar_200m", how="left")
    table[cols + ["priorite", "arbres_plan"]].round(4).to_csv(OUT / "carreaux.csv.gz", index=False)

    rp = r.reset_index(drop=True)
    pj = q.merge(p[["idcar_200m"]].assign(**{f"r_{k}": rp[k].round(3).to_numpy() for k in POIDS}), on="idcar_200m", how="left")
    xm, ym = float(q.x3035.median()), float(q.y3035.median())
    lo_c, la_c = VERS_WGS.transform(xm + 100, ym + 100)
    coins = [[round(float(a - lo_c), 6), round(float(b_ - la_c), 6)] for a, b_ in
             zip(*VERS_WGS.transform([xm, xm + 200, xm + 200, xm], [ym, ym, ym + 200, ym + 200]))]
    web = {**resultats, "coins": coins, "carreaux": {
        "lon": pj.lon.round(5).tolist(), "lat": pj.lat.round(5).tolist(), "ind": pj.ind.round(0).tolist(),
        "vulnerables": pj.vulnerables.round(0).tolist(), "valides": pj.valides.round(0).tolist(), "libre_m2": pj.libre_m2.round(0).tolist(),
        "canopee": pj.canopee.round(3).tolist(), "emprise": pj.emprise.round(3).tolist(), "hauteur": pj.hauteur_bati.round(1).tolist(),
        "libre": pj.libre.round(3).tolist(), "temperature": pj.temperature.round(2).tolist(), "niveau_vie": pj.niveau_vie.round(-1).tolist(),
        "arbres_m2_hab": pj.arbres_m2_hab.round(1).tolist(), "type": pj["type"].tolist(), "arrondissement": pj.arrondissement.tolist(),
        **{f"r_{k}": pj[f"r_{k}"].tolist() for k in POIDS}}}
    (DOCS / "donnees.json").write_text(json.dumps(propre(web), ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({"resume": resume, "types": [{k: t[k] for k in ("type", "nom", "description", "carreaux", "canopee", "temperature")} for t in profils],
                      "deciles": [{k: x[k] for k in ("decile", "canopee", "arbres_m2_hab", "temperature")} for x in dec]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
