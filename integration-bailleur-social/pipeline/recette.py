"""Cahier de recette : contrôles de bout en bout entre l'extraction et l'entrepôt, rapport Markdown."""
from __future__ import annotations

import json
from pathlib import Path

from pipeline import db

RACINE = Path(__file__).resolve().parents[1]


def controles(conn) -> list[dict]:
    extraction = json.loads((RACINE / "data" / "extraction.json").read_text(encoding="utf-8"))
    chargement = json.loads((RACINE / "data" / "chargement.json").read_text(encoding="utf-8"))
    res = []

    def ajouter(nom, attendu, obtenu, ok=None):
        res.append({"controle": nom, "attendu": attendu, "obtenu": obtenu, "ok": bool(attendu == obtenu if ok is None else ok)})

    for m, info in sorted(extraction.items()):
        annee = int(m[:4])
        charge = db.valeur(conn, "SELECT lignes FROM qual.extraction WHERE millesime = %s", (m,))
        ajouter(f"{m} : lignes du fichier = lignes chargées en staging", info["lignes"], charge)
        fait = db.valeur(conn, "SELECT COUNT(*) FROM dw.fct_logement WHERE millesime_annee = %d", (annee,))
        rejets = db.valeur(conn, "SELECT COUNT(DISTINCT num_ligne) FROM qual.anomalie WHERE millesime = %s AND code_regle LIKE 'B%%'", (m,))
        ajouter(f"{m} : lignes chargées = logements dans l'entrepôt + rejets bloquants", charge, fait + rejets)

    rejeu = chargement["rejeu"]
    ajouter("Rejeu du dernier millésime : insertions, mises à jour, suppressions", [0, 0, 0],
            [rejeu["inseres"], rejeu["mis_a_jour"], rejeu["supprimes"]])

    orphelins = db.valeur(conn, """
        SELECT COUNT(*) FROM dw.fct_logement f
        LEFT JOIN dw.dim_commune c ON c.commune_key = f.commune_key
        LEFT JOIN dw.dim_financement d ON d.financement_key = f.financement_key
        LEFT JOIN dw.dim_dpe e ON e.classe = f.dpe_energie
        WHERE c.commune_key IS NULL OR d.financement_key IS NULL OR e.classe IS NULL""")
    ajouter("Logements sans commune, financement ou étiquette de référence", 0, orphelins)

    total = db.valeur(conn, "SELECT COUNT(*) FROM dw.fct_logement WHERE millesime_annee = (SELECT MAX(millesime_annee) FROM dw.fct_logement)")
    somme = db.valeur(conn, "SELECT SUM(logements) FROM rapport.v_echeances_commune")
    ajouter("Somme des communes = total du dernier millésime", total, somme)

    residus = db.valeur(conn, "SELECT COUNT(*) FROM stg.rpls_extraction WHERE qualite_xy LIKE '%%' + CHAR(13) + '%%'")
    ajouter("Dernière colonne sans retour chariot résiduel (fin de ligne du chargement en masse)", 0, residus)

    a_classer = db.valeur(conn, "SELECT COUNT(*) FROM dw.dim_financement WHERE famille = N'À classer'")
    ajouter("Financements sans famille", 0, a_classer)

    cas = [("G", "2019-05-01", "2025-01-01", "Périmé"), ("G", "2022-03-01", "2025-01-01", "Valide"),
           ("D", "2016-01-01", "2022-01-01", "Valide"), ("D", "2016-01-01", "2023-01-01", "Périmé"),
           ("C", "2026-02-01", "2025-01-01", "Incohérent"), (None, None, "2025-01-01", "Absent"),
           ("B", None, "2025-01-01", "Non daté")]
    obtenus = [db.valeur(conn, "SELECT qual.fn_statut_dpe(%s, %s, %s)", (c, d, r)) for c, d, r, _ in cas]
    ajouter("Règle de validité du DPE sur 7 cas de référence", [c[3] for c in cas], obtenus)
    return res


def rapport(conn) -> list[dict]:
    res = controles(conn)
    lignes = ["# Cahier de recette", "", "Contrôles exécutés automatiquement après chaque chargement.", "",
              "| Contrôle | Attendu | Obtenu | Résultat |", "| --- | --- | --- | --- |"]
    for r in res:
        lignes.append(f"| {r['controle']} | {r['attendu']} | {r['obtenu']} | {'conforme' if r['ok'] else 'ÉCART'} |")
    (RACINE / "outputs").mkdir(exist_ok=True)
    (RACINE / "outputs" / "recette.md").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return res


if __name__ == "__main__":
    c = db.connecter()
    for r in rapport(c):
        print(r)
