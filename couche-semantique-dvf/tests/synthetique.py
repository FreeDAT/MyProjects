"""Fichiers DVF synthétiques au format des fichiers géolocalisés d'Etalab, pour tester la chaîne sans télécharger."""
from __future__ import annotations

import numpy as np
import pandas as pd

VILLES = [  # commune, code commune, département, prix au m² de base, part de maisons, ventes par an
    ("Marseille 1er Arrondissement", "13201", "13", 3200, .05, 300),
    ("Marseille 8e Arrondissement", "13208", "13", 5200, .25, 400),
    ("Aix-en-Provence", "13001", "13", 5000, .35, 300),
    ("Lyon 3e Arrondissement", "69383", "69", 5100, .02, 350),
    ("Villeurbanne", "69266", "69", 3900, .08, 250),
    ("Bordeaux", "33063", "33", 4700, .20, 400),
    ("Nantes", "44109", "44", 3800, .30, 300),
    ("Maisons-Laffitte", "78358", "78", 6500, .45, 120),
    ("Saint-Étienne", "42218", "42", 1300, .15, 250),
    ("Bourges", "18033", "18", 1500, .55, 150),
    ("Cahors", "46042", "46", 1700, .60, 6),
]
TENDANCE = {2021: 1.0, 2022: 1.05, 2023: 1.03, 2024: 0.98, 2025: 0.97}


def fichiers(seed: int = 0) -> dict[int, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    sorties, k = {}, 0
    for annee, f in TENDANCE.items():
        lignes = []
        mois_max = 12 if annee < 2025 else 6
        for commune, code, dep, prix, p_maison, n in VILLES:
            for _ in range(n):
                k += 1
                maison = rng.random() < p_maison
                surface = float(np.clip(rng.lognormal(np.log(95 if maison else 55), .35), 12, 400))
                valeur = round(prix * f * (0.9 if maison else 1.0) * surface * rng.lognormal(0, .15), -2)
                date = f"{annee}-{rng.integers(1, mois_max + 1):02d}-{rng.integers(1, 28):02d}"
                base = {"id_mutation": f"{annee}-{k}", "date_mutation": date, "numero_disposition": "000001",
                        "nature_mutation": "Vente en l'état futur d'achèvement" if rng.random() < .1 else "Vente",
                        "valeur_fonciere": valeur, "code_commune": code, "nom_commune": commune, "code_departement": dep,
                        "longitude": 5.0, "latitude": 43.0}
                lignes.append(base | {"type_local": "Maison" if maison else "Appartement", "surface_reelle_bati": round(surface),
                                      "nombre_pieces_principales": max(1, int(surface // 22))})
                if rng.random() < .3:                       # dépendance (cave, garage) : même mutation, même valeur
                    lignes.append(base | {"type_local": "Dépendance", "surface_reelle_bati": None, "nombre_pieces_principales": 0})
            # bruit : local commercial, vente à 1 €, surface aberrante
            k += 1
            lignes.append({"id_mutation": f"{annee}-{k}", "date_mutation": f"{annee}-03-01", "nature_mutation": "Vente",
                           "valeur_fonciere": 250000, "code_commune": code, "nom_commune": commune, "code_departement": dep,
                           "type_local": "Local industriel. commercial ou assimilé", "surface_reelle_bati": 80, "nombre_pieces_principales": 0})
            k += 1
            lignes.append({"id_mutation": f"{annee}-{k}", "date_mutation": f"{annee}-04-01", "nature_mutation": "Vente",
                           "valeur_fonciere": 1, "code_commune": code, "nom_commune": commune, "code_departement": dep,
                           "type_local": "Appartement", "surface_reelle_bati": 40, "nombre_pieces_principales": 2})
        sorties[annee] = pd.DataFrame(lignes)
    return sorties


def ecrire(dossier) -> None:
    for annee, d in fichiers().items():
        d.to_csv(f"{dossier}/dvf-full-{annee}.csv.gz", index=False)
