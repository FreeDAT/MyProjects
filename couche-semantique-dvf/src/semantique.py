"""Compilateur de la couche sémantique : une requête de métriques devient du SQL DuckDB.

Une requête dit quoi mesurer (métriques), selon quels axes (dimensions), sur quel périmètre
(filtres), dans quel ordre et combien de lignes. Le compilateur :
- refuse tout nom de métrique ou de dimension qui n'est pas dans `semantique/metriques.yml` ;
- passe les valeurs de filtre en paramètres liés, jamais concaténées dans le SQL ;
- ajoute le nombre de ventes et masque les valeurs calculées sur trop peu de ventes ;
- calcule les métriques de variation (année sur année) par une fonction de fenêtre, à périmètre identique.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ROOT / "semantique" / "metriques.yml"


class RequeteInvalide(ValueError):
    pass


@dataclass
class Requete:
    metriques: list[str]
    dimensions: list[str] = field(default_factory=list)
    filtres: dict[str, Any] = field(default_factory=dict)   # valeur, liste de valeurs, ou {"min": a, "max": b}
    tri: str | None = None                                   # métrique ou dimension
    ordre: str = "desc"
    limite: int | None = None
    min_ventes: int | None = None                            # pour les classements : écarter les groupes trop petits

    def dict(self) -> dict:
        return asdict(self)


class CoucheSemantique:
    def __init__(self, chemin: Path = CATALOGUE):
        self.cat = yaml.safe_load(Path(chemin).read_text())
        self.dims = self.cat["dimensions"]
        self.mets = self.cat["metriques"]
        self.seuil = int(self.cat.get("seuil_ventes", 0))

    # ------------------------------------------------------------------ validation
    def valider(self, r: Requete) -> None:
        if not r.metriques:
            raise RequeteInvalide("Aucune métrique demandée.")
        for m in r.metriques:
            if m not in self.mets:
                raise RequeteInvalide(f"Métrique inconnue : {m}")
        for d in list(r.dimensions) + list(r.filtres):
            if d not in self.dims:
                raise RequeteInvalide(f"Dimension inconnue : {d}")
        if r.tri and r.tri not in self.mets and r.tri not in self.dims:
            raise RequeteInvalide(f"Tri sur un champ inconnu : {r.tri}")
        if r.min_ventes is not None and int(r.min_ventes) < 0:
            raise RequeteInvalide("min_ventes doit être positif.")
        if r.ordre not in ("asc", "desc"):
            raise RequeteInvalide("L'ordre doit être asc ou desc.")
        if r.limite is not None and not (1 <= int(r.limite) <= 1000):
            raise RequeteInvalide("La limite doit être comprise entre 1 et 1000.")
        for d, v in r.filtres.items():
            permises = self.dims[d].get("valeurs")
            valeurs = v if isinstance(v, list) else ([] if isinstance(v, dict) else [v])
            if permises and any(x not in permises for x in valeurs):
                raise RequeteInvalide(f"Valeur non permise pour {d} : {v}")
            if isinstance(v, dict) and not set(v) <= {"min", "max"}:
                raise RequeteInvalide(f"Intervalle mal formé pour {d}")

    # ------------------------------------------------------------------ compilation
    def _filtres(self, filtres: dict) -> tuple[list[str], list]:
        clauses, params = [], []
        for d, v in filtres.items():
            expr = self.dims[d]["expr"]
            if isinstance(v, dict):
                if "min" in v:
                    clauses.append(f"{expr} >= ?"); params.append(v["min"])
                if "max" in v:
                    clauses.append(f"{expr} <= ?"); params.append(v["max"])
            elif isinstance(v, list):
                clauses.append(f"{expr} in ({', '.join('?' * len(v))})"); params.extend(v)
            else:
                clauses.append(f"{expr} = ?"); params.append(v)
        return clauses, params

    def compiler(self, r: Requete) -> tuple[str, list]:
        self.valider(r)
        variations = [m for m in r.metriques if self.mets[m].get("type") == "variation"]
        simples = [m for m in r.metriques if m not in variations]
        bases = list(dict.fromkeys(simples + [self.mets[m]["base"] for m in variations] + ["nombre_ventes"]))
        dims = list(r.dimensions)
        filtres = dict(r.filtres)
        filtre_externe = None
        if variations:
            axe = self.mets[variations[0]]["sur"]
            if axe not in dims:
                dims.append(axe)
            # pour comparer à l'année précédente, il faut aussi lire l'année précédente
            if axe in filtres:
                v = filtres[axe]
                filtre_externe = v
                if isinstance(v, dict):
                    filtres[axe] = {**v, **({"min": v["min"] - 1} if "min" in v else {})}
                elif isinstance(v, list):
                    filtres[axe] = sorted(set(v) | {x - 1 for x in v})
                else:
                    filtres[axe] = [v - 1, v]

        select_dims = [f"{self.dims[d]['expr']} as {d}" for d in dims]
        select_mets = [f"{self.mets[m]['sql']} as {m}" for m in bases]
        clauses, params = self._filtres(filtres)
        sql = (f"select {', '.join(select_dims + select_mets)}\nfrom {self.cat['modele']}"
               + (f"\nwhere {' and '.join(clauses)}" if clauses else "")
               + (f"\ngroup by {', '.join(str(i + 1) for i in range(len(dims)))}" if dims else ""))

        # métriques masquées sous le seuil de ventes
        cols = list(dims)
        for m in simples:
            if m == "nombre_ventes":
                cols.append(m)
            else:
                cols.append(f"case when nombre_ventes >= {self.seuil} then {m} end as {m}")
        if "nombre_ventes" not in simples:
            cols.append("nombre_ventes")
        if variations:
            axe = self.mets[variations[0]]["sur"]
            autres = [d for d in dims if d != axe]
            part = f"partition by {', '.join(autres)} " if autres else ""
            for m in variations:
                b = self.mets[m]["base"]
                prec = f"lag({b}) over ({part}order by {axe})"
                ecart = f"lag({axe}) over ({part}order by {axe})"
                cols.append(f"case when nombre_ventes >= {self.seuil} and {ecart} = {axe} - 1 "
                            f"and lag(nombre_ventes) over ({part}order by {axe}) >= {self.seuil} "
                            f"then {b} / {prec} - 1 end as {m}")
        sql = f"with base as (\n{sql}\n)\nselect {', '.join(cols)}\nfrom base"
        if filtre_externe is not None:
            axe = self.mets[variations[0]]["sur"]
            c, p = self._filtres({axe: filtre_externe})
            sql = f"select * from (\n{sql}\n) as v\nwhere {' and '.join(c)}"
            params += p
        if r.min_ventes:
            sql = f"select * from (\n{sql}\n) as f\nwhere nombre_ventes >= {int(r.min_ventes)}"
        if r.tri:
            sql += f"\norder by {r.tri} {r.ordre} nulls last"
        elif dims:
            sql += f"\norder by {', '.join(dims)}"
        if r.limite:
            sql += f"\nlimit {int(r.limite)}"
        return sql, params

    def executer(self, con, r: Requete):
        sql, params = self.compiler(r)
        return con.execute(sql, params).df()

    def catalogue(self) -> dict:
        return {"modele": self.cat["modele"], "grain": self.cat["grain"], "seuil_ventes": self.seuil,
                "dimensions": {k: v["libelle"] for k, v in self.dims.items()},
                "metriques": {k: {"libelle": v["libelle"], "unite": v.get("unite"), "description": v.get("description", ""),
                                  "definition": v.get("sql") or f"variation de {v['base']} sur {v['sur']}"}
                              for k, v in self.mets.items()}}
