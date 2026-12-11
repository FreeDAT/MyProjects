"""Clickstream de Wikipédia : d'où viennent les lecteurs, mois par mois, dans sept langues, depuis 2018.

Source : Wikimedia, « clickstream » mensuel (dumps.wikimedia.org/other/clickstream/) : pour chaque paire
(provenance, article) vue au moins 10 fois dans le mois, le nombre de pages vues. La provenance est soit un autre
article (lien interne), soit une catégorie : other-search (moteurs de recherche), other-empty (accès direct),
other-external (autres sites), other-internal (autres projets Wikimedia), other-other.

Chaque fichier (une langue, un mois) est téléchargé, résumé par DuckDB puis supprimé : pages vues par provenance,
et les 100 articles les plus visités depuis les moteurs de recherche. Les fichiers déjà résumés ne sont pas relus.

Usage : python src/donnees.py [--wikis frwiki,dewiki] [--depuis 2024-01]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import duckdb
import requests

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "data" / "resumes"
MIROIRS = ["https://dumps.wikimedia.org/other/clickstream/",
           "https://mirror.accum.se/mirror/wikimedia.org/other/clickstream/",
           "https://ftp.acc.umu.se/mirror/wikimedia.org/other/clickstream/"]
WIKIS = ["frwiki", "dewiki", "eswiki", "itwiki", "plwiki", "ruwiki", "enwiki"]
ENTETES = {"User-Agent": "Projet data open source (portfolio ; contact via GitHub FreeDAT)"}


def mois_disponibles() -> list[str]:
    for m in MIROIRS:
        try:
            r = requests.get(m, timeout=60, headers=ENTETES)
            r.raise_for_status()
            return sorted(set(re.findall(r'href="(\d{4}-\d{2})/"', r.text)))
        except requests.RequestException as e:
            print(f"index indisponible sur {m} : {e}")
    raise RuntimeError("aucun miroir ne répond")


def telecharger(chemin_relatif: str, cible: Path) -> None:
    for essai in range(6):
        base = MIROIRS[essai % len(MIROIRS)]
        try:
            with requests.get(base + chemin_relatif, stream=True, timeout=(30, 600), headers=ENTETES) as r:
                if r.status_code == 404:
                    raise FileNotFoundError(chemin_relatif)
                r.raise_for_status()
                with open(cible, "wb") as f:
                    for morceau in r.iter_content(8 << 20):
                        f.write(morceau)
            return
        except FileNotFoundError:
            raise
        except requests.RequestException as e:
            print(f"  nouvel essai ({e.__class__.__name__}, {base}) : {chemin_relatif}", flush=True)
            time.sleep(10 * (essai + 1))
    raise RuntimeError(f"échec du téléchargement : {chemin_relatif}")


def resumer(fichier: str, con: duckdb.DuckDBPyConnection | None = None) -> dict:
    con = con or duckdb.connect()
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE c AS
        SELECT prev, curr, type, n FROM read_csv('{fichier}', delim = '\t', header = false, quote = '', escape = '',
             columns = {{'prev': 'VARCHAR', 'curr': 'VARCHAR', 'type': 'VARCHAR', 'n': 'BIGINT'}}, ignore_errors = true)
    """)
    sources = con.execute("""
        SELECT CASE WHEN prev LIKE 'other-%' THEN prev ELSE 'lien interne' END AS source, sum(n) AS vues, count(*) AS paires
        FROM c GROUP BY 1
    """).fetchdf()
    top = con.execute("""
        SELECT curr AS article, n AS vues FROM c WHERE prev = 'other-search' ORDER BY n DESC LIMIT 100
    """).fetchdf()
    concentration = con.execute("""
        WITH s AS (SELECT n, row_number() OVER (ORDER BY n DESC) AS rang FROM c WHERE prev = 'other-search')
        SELECT count(*) AS articles, sum(n) FILTER (WHERE rang <= 1000) / sum(n) AS part_top_1000,
               sum(n) FILTER (WHERE rang <= 100000) / sum(n) AS part_top_100000 FROM s
    """).fetchdf()
    lignes = con.execute("SELECT count(*) FROM c").fetchone()[0]
    con.execute("DROP TABLE c")
    return {"sources": sources, "top": top, "concentration": concentration, "lignes": int(lignes)}


def traiter(wiki: str, mois: str, tmp: Path) -> dict:
    t0 = time.perf_counter()
    nom = f"clickstream-{wiki}-{mois}.tsv.gz"
    f = tmp / nom
    telecharger(f"{mois}/{nom}", f)
    taille = f.stat().st_size
    con = duckdb.connect()
    con.execute("SET threads = 2; SET memory_limit = '4GB'; SET preserve_insertion_order = false")
    try:
        r = resumer(str(f), con)
    finally:
        con.close()
        f.unlink(missing_ok=True)
    base = f"{wiki}_{mois}"
    r["sources"].assign(wiki=wiki, mois=mois).to_parquet(RES / f"sources_{base}.parquet", index=False)
    r["top"].assign(wiki=wiki, mois=mois).to_parquet(RES / f"top_{base}.parquet", index=False)
    r["concentration"].assign(wiki=wiki, mois=mois).to_parquet(RES / f"concentration_{base}.parquet", index=False)
    meta = {"wiki": wiki, "mois": mois, "lignes": r["lignes"], "octets": taille, "secondes": round(time.perf_counter() - t0, 1)}
    (RES / f"meta_{base}.json").write_text(json.dumps(meta))
    return meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wikis", default=",".join(WIKIS))
    ap.add_argument("--depuis", default="2018-01")
    ap.add_argument("--paralleles", type=int, default=3)
    args = ap.parse_args()
    RES.mkdir(parents=True, exist_ok=True)
    mois = [m for m in mois_disponibles() if m >= args.depuis]
    taches = [(w, m) for m in mois for w in args.wikis.split(",") if not (RES / f"meta_{w}_{m}.json").exists()]
    # les petits fichiers d'abord : si le temps manque, il ne manquera que des mois de la version anglaise
    taches.sort(key=lambda t: (t[0] == "enwiki", t[1]))
    print(f"{len(mois)} mois ({mois[0]} à {mois[-1]}), {len(taches)} fichiers à lire", flush=True)
    debut, erreurs = time.perf_counter(), []
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as tmp, ThreadPoolExecutor(args.paralleles) as pool:
        futurs = {pool.submit(traiter, w, m, Path(tmp)): (w, m) for w, m in taches}
        for i, f in enumerate(as_completed(futurs), 1):
            w, m = futurs[f]
            try:
                r = f.result()
                print(f"[{i}/{len(taches)}] {w} {m} : {r['lignes']:,} lignes, {r['octets'] / 1e6:,.0f} Mo, {r['secondes']} s "
                      f"({(time.perf_counter() - debut) / 60:.0f} min)", flush=True)
            except FileNotFoundError:
                print(f"[{i}/{len(taches)}] {w} {m} : absent", flush=True)
            except Exception as e:
                erreurs.append(f"{w} {m} : {e}")
                print(f"[{i}/{len(taches)}] ÉCHEC {w} {m} : {e}", flush=True)
    metas = [json.loads(p.read_text()) for p in RES.glob("meta_*.json")]
    print(f"{len(metas)} fichiers résumés, {sum(m['lignes'] for m in metas):,} lignes ; {len(erreurs)} échecs")


if __name__ == "__main__":
    main()
