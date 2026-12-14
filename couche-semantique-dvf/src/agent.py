"""Agent de questions en français sur les ventes de logements, borné par la couche sémantique.

L'agent ne génère jamais de SQL. Il traduit une question en une requête de métriques
(`semantique.Requete`), que le compilateur valide puis transforme en SQL. Conséquences :
- une question hors périmètre (loyers, prévisions, DPE…) est refusée avec une explication ;
- chaque réponse montre la requête, le SQL exécuté et le nombre de ventes sur lequel elle repose ;
- le même chiffre sort toujours de la même définition, que la question vienne d'un tableau de bord ou de l'agent.

Deux planificateurs partagent la même interface :
- `PlanificateurRegles` (par défaut) : déterministe, testé sur un jeu de questions annoté ;
- `PlanificateurModele` : délègue la traduction à un modèle de langage quelconque (fonction
  `appel(prompt) -> texte`), dont la sortie JSON est validée par le même compilateur ; en cas
  d'échec, retour au planificateur à règles.

Usage : python src/agent.py "Prix au m² des appartements à Lyon en 2024 ?"
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from semantique import CoucheSemantique, Requete, RequeteInvalide  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "dvf.duckdb"


def normaliser(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[’'`\-_/,;:!?.()«»\"]", " ", t)
    t = re.sub(r"\bst\b", "saint", t)
    t = re.sub(r"\bste\b", "sainte", t)
    t = re.sub(r"m2|m²|metre carre|metres carres", " m2 ", t)
    return re.sub(r"\s+", " ", t).strip()


# Noms de lieux qui sont aussi des mots courants : reconnus seulement avec une majuscule ou le mot « département ».
MOTS_COURANTS = {"cher", "lot", "nord", "var", "ain", "somme", "orne", "eure", "indre", "gard", "aude", "oise", "tarn",
                 "marne", "vienne", "loire", "creuse", "manche", "maisons", "moyen", "ville", "mars", "plus", "vente",
                 "ventes", "prix", "surface", "neuf", "annee", "centre", "est", "ouest", "sud", "france", "paris plage"}


@dataclass
class Lieu:
    dimension: str
    valeur: str
    ventes: int


@dataclass
class Plan:
    requete: Requete | None
    refus: str | None = None
    notes: list[str] = field(default_factory=list)


class IndexLieux:
    """Noms de villes, départements et régions présents dans les données, avec leur nombre de ventes."""

    def __init__(self, lieux: list[Lieu]):
        self.par_nom: dict[str, Lieu] = {}
        priorite = {"region": 0, "departement": 1, "ville": 2}
        for l in sorted(lieux, key=lambda l: (priorite[l.dimension], l.ventes)):
            self.par_nom[normaliser(l.valeur)] = l        # à nom égal : la ville l'emporte, puis la plus active
        self.noms = sorted(self.par_nom, key=len, reverse=True)

    @classmethod
    def depuis_base(cls, con) -> "IndexLieux":
        lieux = []
        for dim in ("region", "departement", "ville"):
            for valeur, n in con.execute(f"select {dim}, count(*) from fct_ventes_logements where {dim} is not null group by 1").fetchall():
                lieux.append(Lieu(dim, valeur, int(n)))
        return cls(lieux)

    def trouver(self, question: str) -> list[Lieu]:
        q = " " + normaliser(question) + " "
        trouves, pris = [], []
        for nom in self.noms:
            if len(nom) < 3:
                continue
            for m in re.finditer(rf"(?<= ){re.escape(nom)}(?= )", q):
                if any(a < m.end() and m.start() < b for a, b in pris):
                    continue
                l = self.par_nom[nom]
                minuscule_ok = nom not in MOTS_COURANTS and (l.dimension != "ville" or l.ventes >= 2000 or
                                                             (l.ventes >= 500 and (" " in nom or len(nom) >= 6)))
                if not minuscule_ok:
                    # exige une majuscule dans la question d'origine (Cher, Maisons-Laffitte…) ou « département »
                    mots = re.findall(r"[\wÀ-ÿ]+", question)[1:]     # le premier mot porte toujours une majuscule
                    capitalise = any(normaliser(mot) == nom.split()[0] and mot[:1].isupper() for mot in mots)
                    contexte = re.search(rf"\b(dans le|dans la|dans l|du|de la|de l|departement du|departement de la|departement de l|departement)\s{re.escape(nom)}\b", q)
                    if not (capitalise or (l.dimension == "departement" and contexte)):
                        continue
                pris.append((m.start(), m.end()))
                trouves.append(l)
        return trouves


METRIQUES = [  # (motif, métrique) : la première qui correspond l'emporte pour la métrique principale
    (r"\b(evolution|evolue|hausse|baisse|augment\w*|diminu\w*|variation|progress\w*|recul\w*)\b.*\b(ventes|transactions)\b|\b(ventes|transactions)\b.*\b(evolution|evolue|hausse|baisse|augment\w*|diminu\w*|variation|progress\w*|recul\w*)\b", "variation_ventes"),
    (r"\b(evolution|evolue|hausse|baisse|augment\w*|diminu\w*|variation|progress\w*|recul\w*)\b", "variation_prix_m2"),
    (r"\bpart (des|de) maisons\b", "part_maisons"),
    (r"\bpart (du|de) neuf\b|\bvefa\b", "part_neuf"),
    (r"\bm2\b", "prix_m2_median"),
    (r"\b(combien de ventes|nombre de ventes|nombre de transactions|combien de transactions|combien de logements (se sont )?vendus|combien de (maisons|appartements) (se sont )?vendu\w*)\b", "nombre_ventes"),
    (r"\b(montant|volume financier|milliards?|millions? d euros|chiffre d affaires)\b", "volume_euros"),
    (r"\b(surface|superficie|taille) (mediane|moyenne|typique)\b", "surface_mediane"),
    (r"\b(prix median|prix moyen|combien coute|cout d un|prix d un|prix d une|budget)\b", "prix_median"),
    (r"\b(cher|chere|chers|cheres|abordable|abordables|prix)\b", "prix_m2_median"),
    (r"\b(ventes|transactions|vendu\w*|actifs?|actives?|dynamiques?)\b", "nombre_ventes"),
    (r"\bcompar\w*\b|\bmarche\b", "prix_m2_median"),
]
DIMENSIONS = [
    (r"\bpar (region|regions)\b|\bquelles? regions?\b|\bregions? (les|la) plus\b", "region"),
    (r"\bpar (departement|departements)\b|\bquels? departements?\b|\bdepartements? (les|le) plus\b", "departement"),
    (r"\bpar (ville|villes|commune|communes)\b|\bquelles? (villes|communes)\b|\b(villes|communes) (les|la) plus\b|\bville la plus\b", "ville"),
    (r"\bpar arrondissements?\b|\barrondissements?\b", "commune"),
    (r"\bpar (mois)\b|\bmois par mois\b|\bmensuel\w*\b", "mois"),
    (r"\bpar trimestres?\b|\btrimestriel\w*\b", "trimestre"),
    (r"\bpar (an|annee|annees)\b|\bannee par annee\b|\bchaque annee\b|\bd annee en annee\b", "annee"),
    (r"\bpar type\b|\bmaisons? (et|ou|vs|contre) (les )?appartements?\b|\bappartements? (et|ou|vs|contre) (les )?maisons?\b", "type_local"),
    (r"\bpar (taille|surface|tranche de surface)\b", "tranche_surface"),
    (r"\bpar nombre de pieces\b|\bselon le nombre de pieces\b", "nombre_pieces"),
    (r"\bneuf (et|ou|vs|contre) (de )?(l )?ancien\b|\bancien (et|ou|vs|contre) (du |le )?neuf\b", "neuf"),
]


class PlanificateurRegles:
    def __init__(self, couche: CoucheSemantique, lieux: IndexLieux, derniere_annee: int):
        self.couche, self.lieux, self.derniere = couche, lieux, derniere_annee

    def planifier(self, question: str) -> Plan:
        q = normaliser(question)
        notes: list[str] = []
        for mot, raison in self.couche.cat.get("hors_perimetre", {}).items():
            if re.search(rf"\b{mot}(s|x)?\b", q):
                return Plan(None, refus=raison)
        if re.search(r"\b(prevoir|prevision|previsions|predire|dans \d+ ans|en 20(2[7-9]|[3-9]\d))\b", q):
            return Plan(None, refus=self.couche.cat["hors_perimetre"]["prevision"])

        lieux = self.lieux.trouver(question)
        for l in lieux:                                     # « Maisons-Laffitte » ne doit pas filtrer les maisons
            q = re.sub(rf"\b{re.escape(normaliser(l.valeur))}\b", " xlieux ", q)
        metrique = next((m for motif, m in METRIQUES if re.search(motif, q)), None)
        if metrique is None:
            return Plan(None, refus="Je ne reconnais pas de mesure couverte par la couche sémantique (prix au m², prix médian, "
                                    "nombre de ventes, montant, surface, part des maisons ou du neuf, évolutions).")
        metriques = [metrique]
        dims = list(dict.fromkeys(d for motif, d in DIMENSIONS if re.search(motif, q)))
        filtres: dict = {}

        # type de logement
        appart, maison = bool(re.search(r"\bappartements?\b|\bstudios?\b|\bt[1-5]\b", q)), bool(re.search(r"\bmaisons?\b", q))
        if appart and maison:
            if "type_local" not in dims:
                dims.append("type_local")
        elif appart:
            filtres["type_local"] = "Appartement"
        elif maison and metrique != "part_maisons":
            filtres["type_local"] = "Maison"
        if re.search(r"\bneu(f|fs|ve|ves)\b|\bvefa\b", q) and "neuf" not in dims and metrique != "part_neuf":
            filtres["neuf"] = "Neuf (VEFA)"
        elif re.search(r"\banciens?\b|\banciennes?\b", q) and "neuf" not in dims:
            filtres["neuf"] = "Ancien"

        # années
        annees = sorted({int(a) for a in re.findall(r"\b(20[0-3]\d)\b", q)})
        intervalle = re.search(r"\b(entre|de) (20\d\d) (et|a) (20\d\d)\b", q)
        depuis = re.search(r"\bdepuis (20\d\d)\b", q)
        serie = metrique.startswith("variation") and bool(re.search(r"\b(depuis|entre|chaque|par an|annee par annee)\b", q))
        if intervalle:
            filtres["annee"] = {"min": int(intervalle.group(2)), "max": int(intervalle.group(4))}
            dims.append("annee")
        elif depuis:
            filtres["annee"] = {"min": int(depuis.group(1))}
            dims.append("annee")
        elif len(annees) > 1:
            filtres["annee"] = annees
            dims.append("annee")
        elif len(annees) == 1:
            filtres["annee"] = annees[0]
        elif not any(d in dims for d in ("annee", "trimestre", "mois")) and not serie:
            filtres["annee"] = self.derniere
            notes.append(f"Aucune année précisée : dernière année complète ({self.derniere}).")
        if serie and "annee" not in dims:
            dims.append("annee")

        # lieux
        if lieux:
            par_dim: dict[str, list[str]] = {}
            for l in lieux:
                par_dim.setdefault(l.dimension, []).append(l.valeur)
            dim = max(par_dim, key=lambda d: (len(par_dim[d]), d == "ville"))
            valeurs = list(dict.fromkeys(par_dim[dim]))
            if len(par_dim) > 1:
                notes.append(f"Plusieurs niveaux de lieux reconnus ; comparaison au niveau {dim}.")
            if "commune" in dims and dim == "ville":
                filtres["ville"] = valeurs[0] if len(valeurs) == 1 else valeurs
            elif len(valeurs) == 1:
                filtres[dim] = valeurs[0]
            else:
                filtres[dim] = valeurs
                if dim not in dims:
                    dims.insert(0, dim)

        # classement
        tri, ordre, limite, min_ventes = None, "desc", None, None
        classement = re.search(r"\b(plus|moins) (chers?|cheres?|abordables?|actifs?|actives?|vendu\w*|de ventes)\b(?! que)|\btop\b|\bclassement\b|\bpalmares\b", q)
        if classement:
            if not any(d in dims for d in ("ville", "departement", "region", "commune")):
                dims.insert(0, "departement" if "departement" in q else "region" if "region" in q else "ville")
            tri = metrique
            if re.search(r"\bmoins chers?\b|\bmoins cheres?\b|\babordables?\b|\bmoins de ventes\b|\bmoins actif", q):
                ordre = "asc"
            n = re.search(r"\b(top|les) (\d{1,3})\b|\b(\d{1,3}) (villes|communes|departements|regions|arrondissements)\b", q)
            limite = int(next(g for g in n.groups() if g and g.isdigit())) if n else 10
            if any(d in dims for d in ("ville", "commune")):
                min_ventes = 100
                notes.append("Classement limité aux lieux d'au moins 100 ventes.")
        elif metrique.startswith("variation") and any(d in dims for d in ("ville", "departement", "region")) and "annee" not in dims:
            tri = metrique

        r = Requete(metriques=metriques, dimensions=dims, filtres=filtres, tri=tri, ordre=ordre, limite=limite, min_ventes=min_ventes)
        try:
            self.couche.valider(r)
        except RequeteInvalide as e:
            return Plan(None, refus=str(e))
        return Plan(r, notes=notes)


class PlanificateurModele:
    """Fait traduire la question par un modèle de langage, sans lui laisser écrire de SQL."""

    def __init__(self, couche: CoucheSemantique, appel: Callable[[str], str], secours: PlanificateurRegles):
        self.couche, self.appel, self.secours = couche, appel, secours

    def prompt(self, question: str) -> str:
        return ("Traduis la question en une requête JSON pour la couche sémantique ci-dessous. "
                "Réponds uniquement par un objet JSON avec les clés metriques, dimensions, filtres, tri, ordre, limite, "
                "ou {\"refus\": \"raison\"} si la question sort du catalogue.\n"
                f"Catalogue : {json.dumps(self.couche.catalogue(), ensure_ascii=False)}\nQuestion : {question}")

    def planifier(self, question: str) -> Plan:
        try:
            brut = json.loads(re.search(r"\{.*\}", self.appel(self.prompt(question)), re.S).group(0))
            if "refus" in brut:
                return Plan(None, refus=str(brut["refus"]))
            r = Requete(**{k: v for k, v in brut.items() if k in Requete.__dataclass_fields__})
            self.couche.valider(r)
            return Plan(r, notes=["Requête proposée par le modèle et validée par la couche sémantique."])
        except Exception as e:                                       # sortie illisible ou hors catalogue
            plan = self.secours.planifier(question)
            plan.notes.append(f"Sortie du modèle rejetée ({type(e).__name__}) : planificateur à règles utilisé.")
            return plan


# ---------------------------------------------------------------------- réponse

def formater(valeur, unite: str | None, signe: bool = False) -> str:
    if valeur is None or valeur != valeur:
        return "non disponible (trop peu de ventes, ou pas d'année de comparaison)"
    if unite == "%":
        return (f"{valeur * 100:+.1f} %" if signe else f"{valeur * 100:.1f} %").replace(".", ",")
    if unite == "€" and valeur >= 1e9:
        return f"{valeur / 1e9:.2f} milliards d'euros".replace(".", ",")
    if unite == "€" and valeur >= 1e6:
        return f"{valeur / 1e6:.1f} millions d'euros".replace(".", ",")
    texte = f"{valeur:,.0f}".replace(",", " ")
    return f"{texte} {unite}" if unite else texte


@dataclass
class Reponse:
    question: str
    texte: str
    requete: dict | None
    sql: str | None
    parametres: list
    lignes: list[dict]
    notes: list[str]
    refus: bool = False


class Agent:
    def __init__(self, con, couche: CoucheSemantique | None = None, planificateur=None):
        self.con = con
        self.couche = couche or CoucheSemantique()
        derniere = con.execute("select max(annee) from fct_ventes_logements "
                               "where annee in (select annee from fct_ventes_logements group by 1 having count(distinct mois) = 12)").fetchone()[0]
        self.derniere = int(derniere or con.execute("select max(annee) from fct_ventes_logements").fetchone()[0])
        self.planificateur = planificateur or PlanificateurRegles(self.couche, IndexLieux.depuis_base(con), self.derniere)

    def repondre(self, question: str) -> Reponse:
        plan = self.planificateur.planifier(question)
        if plan.requete is None:
            return Reponse(question, f"Je ne peux pas répondre à partir des données de ventes : {plan.refus}", None, None, [], [], plan.notes, True)
        sql, params = self.couche.compiler(plan.requete)
        df = self.con.execute(sql, params).df()
        lignes = json.loads(df.to_json(orient="records", force_ascii=False))
        return Reponse(question, self.rediger(plan.requete, lignes), plan.requete.dict(), sql, params, lignes, plan.notes)

    def rediger(self, r: Requete, lignes: list[dict]) -> str:
        m = r.metriques[0]
        meta = self.couche.mets[m]
        signe = meta.get("type") == "variation"
        perimetre = []
        for d, v in r.filtres.items():
            if d in r.dimensions:
                continue
            if d == "annee":
                perimetre.append(f"en {v}" if not isinstance(v, dict) else
                                 f"depuis {v['min']}" if "max" not in v else f"de {v['min']} à {v['max']}")
            elif d == "type_local":
                perimetre.append("pour les appartements" if v == "Appartement" else "pour les maisons")
            elif d == "neuf":
                perimetre.append("dans le neuf" if v.startswith("Neuf") else "dans l'ancien")
            else:
                perimetre.append(f"à {v}" if d == "ville" else f"en {v}" if d == "region" else f"dans le département {v}" if d == "departement" else f"à {v}")
        p = (" " + " ".join(perimetre)) if perimetre else ""
        if not lignes:
            return f"Aucune vente ne correspond{p}."
        if len(lignes) == 1 and not r.dimensions:
            l = lignes[0]
            contexte = "" if m == "nombre_ventes" else f" ({formater(l['nombre_ventes'], None)} ventes)"
            return f"{meta['libelle']}{p} : {formater(l.get(m), meta.get('unite'), signe)}{contexte}."
        dims = r.dimensions
        morceaux = [f"{' · '.join(str(l[d]) for d in dims)} : {formater(l.get(m), meta.get('unite'), signe)}" for l in lignes[:12]]
        suite = f" (et {len(lignes) - 12} autres lignes)" if len(lignes) > 12 else ""
        return f"{meta['libelle']}{p}, par {', '.join(self.couche.dims[d]['libelle'].lower() for d in dims)} — " + " ; ".join(morceaux) + suite + "."


def main() -> None:
    question = " ".join(sys.argv[1:]) or "Prix au m² des appartements à Marseille en 2024 ?"
    con = duckdb.connect(str(BASE), read_only=True)
    r = Agent(con).repondre(question)
    print(r.texte)
    if r.sql:
        print("\nRequête sémantique :", json.dumps(r.requete, ensure_ascii=False))
        print("\nSQL :\n" + r.sql, "\nParamètres :", r.parametres)
    for n in r.notes:
        print("Note :", n)


if __name__ == "__main__":
    main()
