#!/usr/bin/env python3
"""Essai de bout en bout, sur les vrais services : le plugin chargé dans RustGIS, sur Marseille.

    python scripts/essai.py [--code 13201] [--annee 2023]

Enchaîne les cinq commandes puis l'outil de prix au m² sur les IRIS, dans une seule session
de `rustgis-cli`, et vérifie ce qui est revenu : des entités dans chaque couche, des
coordonnées dans la commune, des prix au m² plausibles. Écrit sortie/essai.json (le compte
rendu) et sortie/iris_prix_m2.geojson (le résultat de l'outil).
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
ID = "donnees-france"


def lancer(commandes: list[str]) -> tuple[list, str]:
    args = [sys.executable, str(RACINE / "scripts" / "rustgis_cli.py"), "run", "--no-plugins", "--plugin", str(RACINE / "dist" / ID)]
    for c in commandes:
        args += ["--cmd", c]
    with tempfile.TemporaryDirectory() as vide:
        p = subprocess.run(args, capture_output=True, text=True, timeout=900, env=dict(os.environ, RUSTGIS_PLUGINS_DIR=vide))
    if p.returncode != 0:
        raise SystemExit(f"rustgis-cli a échoué ({p.returncode}) :\n{p.stderr}\n{p.stdout[-2000:]}")
    docs, texte, i, dec = [], p.stdout, 0, json.JSONDecoder()
    while i < len(texte):
        while i < len(texte) and texte[i].isspace():
            i += 1
        if i >= len(texte):
            break
        doc, i = dec.raw_decode(texte, i)
        docs.append(doc)
    return docs, p.stderr


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--code", default="13201")
    a.add_argument("--annee", type=int, default=2023)
    o = a.parse_args()
    sortie = RACINE / "sortie"
    sortie.mkdir(exist_ok=True)
    geojson = sortie / "iris_prix_m2.geojson"
    c = lambda cmd, p: f"plugin:{ID}/{cmd}=" + json.dumps(p, ensure_ascii=False)  # noqa: E731
    commandes = [
        c("commune", {"code": o.code}),
        c("iris", {"code": o.code}),
        c("parcelles", {"code": o.code, "pages": 20}),
        c("dvf", {"code": o.code, "annee": o.annee}),
        c("adresse", {"q": "2 quai du Port 13002 Marseille", "limite": 3}),
        "gp.run=" + json.dumps({"tool": f"plugin:{ID}/prix-m2", "params": {"zones": f"IRIS {o.code}", "ventes": f"DVF {o.code} {o.annee}", "minimum": 5}}),
        "share.exportLayer=" + json.dumps({"layer": f"IRIS {o.code} prix au m²", "path": str(geojson)}),
        "info.project",
    ]
    docs, journal = lancer(commandes)
    projet = docs[-1]
    couches = {l["name"]: l for l in projet.get("layers", [])}
    resultat = json.loads(geojson.read_text(encoding="utf-8"))
    zones = resultat["features"]
    prix = [z["properties"]["prix_m2_median"] for z in zones if z["properties"].get("prix_m2_median") is not None]
    compte = {
        "commune": o.code,
        "annee_dvf": o.annee,
        "couches": {n: {"entites": l.get("features"), "etendue": l.get("extent")} for n, l in couches.items()},
        "iris": len(zones),
        "iris_avec_prix": len(prix),
        "ventes_par_iris": {z["properties"].get("code_iris", str(i)): z["properties"]["ventes"] for i, z in enumerate(zones)},
        "prix_m2_median_par_iris": {z["properties"].get("nom_iris", str(i)): z["properties"]["prix_m2_median"] for i, z in enumerate(zones)},
        "journal": [l for l in journal.splitlines() if l.strip()][-30:],
    }
    erreurs = []
    parcelles = sum(l.get("features") or 0 for n, l in couches.items() if n.startswith(f"Parcelles {o.code}"))
    compte["parcelles"] = parcelles
    if not parcelles:
        erreurs.append("aucune parcelle")
    for attendu in (f"Commune {o.code}", f"IRIS {o.code}", f"DVF {o.code} {o.annee}"):
        if not couches.get(attendu, {}).get("features"):
            erreurs.append(f"couche vide ou absente : {attendu}")
    etendue = couches.get(f"Commune {o.code}", {}).get("extent")
    for nom in [f"IRIS {o.code}"] + [n for n in couches if n.startswith(f"Parcelles {o.code}")]:
        e = couches.get(nom, {}).get("extent")
        if etendue and e and not (e[0] >= etendue[0] - 0.01 and e[2] <= etendue[2] + 0.01 and e[1] >= etendue[1] - 0.01 and e[3] <= etendue[3] + 0.01):
            erreurs.append(f"{nom} déborde de la commune : {e} hors de {etendue}")
    if not prix or not all(500 <= p <= 20000 for p in prix):
        erreurs.append(f"prix au m² absents ou hors de 500-20 000 € : {prix}")
    compte["erreurs"] = erreurs
    (sortie / "essai.json").write_text(json.dumps(compte, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in compte.items() if k != "journal"}, ensure_ascii=False, indent=1))
    for e in erreurs:
        print("erreur :", e, file=sys.stderr)
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
