"""Planning : lecture d'un fichier GanttProject (.gan) et calcul du chemin critique (méthode CPM).

Les durées sont en jours ouvrés. Les liens gérés sont ceux de GanttProject :
type 1 début-début, 2 fin-début (le plus courant), 3 fin-fin, 4 début-fin, avec un décalage
éventuel (« difference », en jours). Les tâches mères (récapitulatives) sont ignorées dans le calcul :
seules les tâches feuilles portent une durée.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

DD, FD, FF, DF = 1, 2, 3, 4


@dataclass
class Tache:
    id: str
    nom: str
    duree: int
    avancement: float = 0.0
    mere: str | None = None
    liens: list[tuple[str, int, int]] = field(default_factory=list)  # (successeur, type, décalage)


def lire_gan(chemin: Path) -> dict[str, Tache]:
    racine = ET.parse(chemin).getroot()
    taches: dict[str, Tache] = {}

    def parcourir(noeud, mere=None):
        for t in noeud.findall("task"):
            tid = t.get("id")
            taches[tid] = Tache(id=tid, nom=t.get("name", tid), duree=int(float(t.get("duration", "0"))),
                                avancement=float(t.get("complete", "0")) / 100, mere=mere)
            for d in t.findall("depend"):
                taches[tid].liens.append((d.get("id"), int(d.get("type", FD)), int(float(d.get("difference", "0")))))
            parcourir(t, tid)

    parcourir(racine.find("tasks"))
    meres = {t.mere for t in taches.values() if t.mere}
    for m in meres:
        taches[m].duree = 0
    return taches


def chemin_critique(taches: dict[str, Tache]) -> pd.DataFrame:
    """Dates au plus tôt et au plus tard, marge totale et tâches critiques (marge nulle)."""
    meres = {t.mere for t in taches.values() if t.mere}
    feuilles = {i: t for i, t in taches.items() if i not in meres}
    preds: dict[str, list[tuple[str, int, int]]] = {i: [] for i in feuilles}
    for i, t in feuilles.items():
        for succ, typ, dec in t.liens:
            if succ in feuilles:
                preds[succ].append((i, typ, dec))

    # tri topologique
    ordre, vus, en_cours = [], set(), set()

    def visiter(i):
        if i in vus:
            return
        if i in en_cours:
            raise ValueError(f"Boucle de dépendances autour de la tâche {feuilles[i].nom}")
        en_cours.add(i)
        for p, _, _ in preds[i]:
            visiter(p)
        en_cours.discard(i)
        vus.add(i)
        ordre.append(i)

    for i in feuilles:
        visiter(i)

    debut_tot, fin_tot = {}, {}
    for i in ordre:
        d = feuilles[i].duree
        es = 0
        for p, typ, dec in preds[i]:
            if typ == FD:
                es = max(es, fin_tot[p] + dec)
            elif typ == DD:
                es = max(es, debut_tot[p] + dec)
            elif typ == FF:
                es = max(es, fin_tot[p] + dec - d)
            elif typ == DF:
                es = max(es, debut_tot[p] + dec - d)
        debut_tot[i], fin_tot[i] = es, es + d

    fin_projet = max(fin_tot.values()) if fin_tot else 0
    succs: dict[str, list[tuple[str, int, int]]] = {i: [] for i in feuilles}
    for s, lst in preds.items():
        for p, typ, dec in lst:
            succs[p].append((s, typ, dec))
    debut_tard, fin_tard = {}, {}
    for i in reversed(ordre):
        d = feuilles[i].duree
        lf = fin_projet
        for s, typ, dec in succs[i]:
            if typ == FD:
                lf = min(lf, debut_tard[s] - dec)
            elif typ == DD:
                lf = min(lf, debut_tard[s] - dec + d)
            elif typ == FF:
                lf = min(lf, fin_tard[s] - dec)
            elif typ == DF:
                lf = min(lf, fin_tard[s] - dec + d)
        fin_tard[i], debut_tard[i] = lf, lf - d

    lignes = []
    for i in ordre:
        marge = debut_tard[i] - debut_tot[i]
        lignes.append({"id": i, "tache": feuilles[i].nom, "lot": taches[feuilles[i].mere].nom if feuilles[i].mere else "",
                       "duree": feuilles[i].duree, "debut_tot": debut_tot[i], "fin_tot": fin_tot[i],
                       "debut_tard": debut_tard[i], "fin_tard": fin_tard[i], "marge": marge,
                       "critique": marge == 0, "avancement": feuilles[i].avancement})
    return pd.DataFrame(lignes).sort_values(["debut_tot", "fin_tot"]).reset_index(drop=True)
