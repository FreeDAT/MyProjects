"""Les réponses générées par l'IA dans Google envoient-elles moins de lecteurs à Wikipédia ?

Expérience naturelle : Google a lancé ses « aperçus IA » (AI Overviews) en mai 2024 aux États-Unis, le
25 mars 2025 en Allemagne, en Espagne, en Italie et en Pologne, et seulement le 22 juillet 2026 en France. La
Wikipédia en français sert donc de témoin pour les autres langues pendant plus d'un an, puis devient traitée à son
tour. La Wikipédia en russe (Google peu utilisé en Russie, aperçus IA non déployés) sert de second témoin.

Mesure : pages vues arrivées depuis un moteur de recherche (other-search), par langue et par mois.
Méthode, comme pour une différence de différences sur séries mensuelles :
- D(m) = log(recherche, langue traitée) − log(recherche, langue témoin) ;
- ΔD(m) = D(m) − D(m − 12 mois) : la saisonnalité propre à chaque langue s'annule ;
- effet sur les 12 mois suivant le lancement = moyenne des ΔD ; tendance d'avant = moyenne des ΔD des 12 mois
  précédents ; rupture = effet − tendance ; placebo = même calcul un an plus tôt. Erreurs-types de Newey-West.

Usage : python src/analyses.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES, OUT, DOCS = ROOT / "data" / "resumes", ROOT / "outputs", ROOT / "docs"
LANCEMENTS = {"enwiki": "2024-05", "dewiki": "2025-03", "eswiki": "2025-03", "itwiki": "2025-03", "plwiki": "2025-03",
              "frwiki": "2026-07", "ruwiki": None}
NOMS = {"frwiki": "français", "dewiki": "allemand", "eswiki": "espagnol", "itwiki": "italien", "plwiki": "polonais",
        "ruwiki": "russe", "enwiki": "anglais"}
SOURCES = {"other-search": "moteurs de recherche", "lien interne": "liens internes", "other-empty": "accès direct",
           "other-external": "autres sites", "other-internal": "autres projets Wikimedia", "other-other": "autres"}


def moyenne_hac(x: np.ndarray, lags: int = 3) -> tuple[float, float]:
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 3:
        return float("nan"), float("nan")
    e = x - x.mean()
    s = e @ e / n
    for l in range(1, min(lags, n - 1) + 1):
        s += 2 * (1 - l / (lags + 1)) * (e[l:] @ e[:-l]) / n
    return float(x.mean()), float(np.sqrt(max(s, 0) / n))


def panneau(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    p = con.execute(f"SELECT wiki, mois, source, vues FROM read_parquet('{RES}/sources_*.parquet', union_by_name = true)").fetchdf()
    return p.pivot_table(index=["wiki", "mois"], columns="source", values="vues", aggfunc="sum").reset_index()


def ecart_annuel(p: pd.DataFrame, traites: list[str], temoins: list[str], col: str = "other-search") -> pd.Series:
    """ΔD par mois : écart de croissance sur un an entre la moyenne des log des langues traitées et des témoins."""
    w = p.pivot(index="mois", columns="wiki", values=col).sort_index()
    w.index = pd.PeriodIndex(w.index, freq="M")
    w = w.reindex(pd.period_range(w.index.min(), w.index.max(), freq="M"))
    lw = np.log(w.where(w > 0))
    d = lw[traites].mean(axis=1, skipna=False) - lw[temoins].mean(axis=1, skipna=False)
    return (d - d.shift(12)).dropna()


def evenement(delta: pd.Series, lancement: str, horizon: int = 12, fin_max: str | None = None) -> dict:
    """Effet sur les mois suivant le lancement (au plus `horizon`), tendance des 12 mois précédents, placebo un an
    plus tôt, rupture = effet − tendance."""
    L = pd.Period(lancement, "M")
    fin = L + horizon if fin_max is None else min(L + horizon, pd.Period(fin_max, "M"))
    apres = delta[(delta.index > L) & (delta.index <= fin)]
    avant = delta[(delta.index > L - 12) & (delta.index <= L)]
    avant2 = delta[(delta.index > L - 24) & (delta.index <= L - 12)]
    res = {"lancement": lancement, "mois_apres": int(len(apres))}
    for nom, s in (("apres", apres), ("tendance_avant", avant), ("tendance_avant_2", avant2)):
        m, se = moyenne_hac(s.to_numpy())
        res[nom] = {"log": m, "se": se, "effet": float(np.expm1(m)) if m == m else None}
    for nom, a, b in (("rupture", "apres", "tendance_avant"), ("placebo", "tendance_avant", "tendance_avant_2")):
        m = res[a]["log"] - res[b]["log"]
        se = float(np.hypot(res[a]["se"], res[b]["se"]))
        res[nom] = {"log": m, "se": se, "effet": float(np.expm1(m)) if m == m else None,
                    "ic_bas": float(np.expm1(m - 1.96 * se)) if m == m else None, "ic_haut": float(np.expm1(m + 1.96 * se)) if m == m else None}
    return res


def comparaisons(p: pd.DataFrame, dernier: str) -> list[dict]:
    plan = [
        ("Allemand, espagnol, italien, polonais (mars 2025) contre français", ["dewiki", "eswiki", "itwiki", "plwiki"], ["frwiki"], "2025-03", "2026-06"),
        ("Allemand contre français", ["dewiki"], ["frwiki"], "2025-03", "2026-06"),
        ("Espagnol contre français", ["eswiki"], ["frwiki"], "2025-03", "2026-06"),
        ("Italien contre français", ["itwiki"], ["frwiki"], "2025-03", "2026-06"),
        ("Polonais contre français", ["plwiki"], ["frwiki"], "2025-03", "2026-06"),
        ("Allemand, espagnol, italien, polonais contre russe", ["dewiki", "eswiki", "itwiki", "plwiki"], ["ruwiki"], "2025-03", "2026-06"),
        ("Placebo : français contre russe en mars 2025 (pas de lancement en France)", ["frwiki"], ["ruwiki"], "2025-03", "2026-06"),
        ("Français (juillet 2026) contre russe", ["frwiki"], ["ruwiki"], "2026-07", dernier),
        ("Français (juillet 2026) contre allemand, espagnol, italien, polonais (déjà équipés)", ["frwiki"], ["dewiki", "eswiki", "itwiki", "plwiki"], "2026-07", dernier),
        ("Anglais (mai 2024) contre français", ["enwiki"], ["frwiki"], "2024-05", "2025-02"),
    ]
    out = []
    for lib, t, c, lanc, fin in plan:
        if not all(x in set(p["wiki"]) for x in t + c):
            continue
        delta = ecart_annuel(p, t, c)
        r = evenement(delta, lanc, fin_max=fin)
        out.append({"comparaison": lib, "traites": t, "temoins": c} | r |
                   {"serie": [{"mois": str(m), "delta": float(v)} for m, v in delta[delta.index >= pd.Period("2019-01", "M")].items()]})
    return out


def parts(p: pd.DataFrame) -> list[dict]:
    q = p.copy()
    cols = [c for c in SOURCES if c in q]
    q["total"] = q[cols].sum(axis=1)
    for c in cols:
        q[f"part_{c}"] = q[c] / q["total"]
    return q[["wiki", "mois", "total"] + cols + [f"part_{c}" for c in cols]].to_dict("records")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    con = duckdb.connect()
    metas = pd.DataFrame([json.loads(x.read_text()) for x in RES.glob("meta_*.json")])
    p = panneau(con)
    dernier = p["mois"].max()
    comp = comparaisons(p, dernier)
    top = con.execute(f"""
        SELECT article, vues FROM read_parquet('{RES}/top_*.parquet', union_by_name = true)
        WHERE wiki = 'frwiki' AND mois = (SELECT max(mois) FROM read_parquet('{RES}/top_*.parquet', union_by_name = true) WHERE wiki = 'frwiki')
        ORDER BY vues DESC LIMIT 25
    """).fetchdf()
    conc = con.execute(f"SELECT * FROM read_parquet('{RES}/concentration_*.parquet', union_by_name = true)").fetchdf()
    res = {"volumes": {"fichiers": int(len(metas)), "lignes": int(metas["lignes"].sum()), "octets": int(metas["octets"].sum()),
                       "par_wiki": metas.groupby("wiki").agg(fichiers=("mois", "size"), lignes=("lignes", "sum"), premier=("mois", "min"), dernier=("mois", "max")).reset_index().to_dict("records")},
           "lancements": LANCEMENTS, "noms": NOMS, "sources": SOURCES,
           "comparaisons": [{k: v for k, v in c.items() if k != "serie"} for c in comp]}
    page = res | {"series": {c["comparaison"]: c["serie"] for c in comp}, "parts": parts(p),
                  "top_fr": top.to_dict("records"), "dernier_mois": dernier,
                  "concentration": conc.to_dict("records")}
    for nom, contenu, opts in (("outputs/resultats.json", res, {"indent": 1}), ("docs/donnees.json", page, {"separators": (",", ":")})):
        texte = json.dumps(contenu, ensure_ascii=False, default=float, **opts)
        (ROOT / nom).write_text(re.sub(r"\b(NaN|-?Infinity)\b", "null", texte))
    for c in comp:
        print(f"{c['comparaison']} : effet {c['apres']['effet']}, tendance {c['tendance_avant']['effet']}, rupture {c['rupture']['effet']} "
              f"[{c['rupture']['ic_bas']}, {c['rupture']['ic_haut']}], placebo {c['placebo']['effet']} ({c['mois_apres']} mois)")


if __name__ == "__main__":
    main()
