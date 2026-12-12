"""Faux fichiers Open Medic pour les tests et le développement hors ligne."""
import numpy as np
import pandas as pd

SUBSTANCES = [("A10BJ06", "SEMAGLUTIDE"), ("A10BJ02", "LIRAGLUTIDE"), ("B01AF02", "APIXABAN"), ("N02BE01", "PARACETAMOL"),
              ("L04AB04", "ADALIMUMAB"), ("C10AA05", "ATORVASTATINE"), ("R03AK06", "SALMETEROL ET FLUTICASONE"), ("J01CA04", "AMOXICILLINE")]


def jeu(annees=range(2019, 2026), graine=1):
    r = np.random.default_rng(graine)
    lignes, ages, atc2 = [], [], []
    for a in annees:
        for i, (code, nom) in enumerate(SUBSTANCES):
            croissance = {"A10BJ06": 1.6, "L04AB04": 0.85, "N02BE01": 1.02}.get(code, 1.04)
            if code == "A10BJ06" and a < 2020:
                continue
            boites = int(1e6 * (i + 1) * croissance ** (a - 2019) * r.uniform(0.95, 1.05))
            prix = {"A10BJ06": 80, "L04AB04": 600 * 0.9 ** (a - 2019), "N02BE01": 1.5}.get(code, 10)
            lignes.append({"ATC5": code, "l_atc5": nom, "nbc": boites // 5, "REM": boites * prix, "BSE": boites * prix * 1.2, "BOITES": boites, "annee": a})
            for age in (0, 20, 60):
                for sexe in (1, 2):
                    ages.append({"ATC5": code, "l_atc5": nom, "age": age, "sexe": sexe, "nbc": boites // 30 * (1 + age // 20), "REM": 1.0, "BSE": 1.0, "BOITES": 1, "annee": a})
        for code2 in {c[:3] for c, _ in SUBSTANCES}:
            atc2.append({"ATC2": code2, "l_atc2": f"CLASSE {code2}", "nbc": 1, "REM": 1.0, "BSE": 1.0, "BOITES": 1, "annee": a})
    return pd.DataFrame(lignes), pd.DataFrame(ages), pd.DataFrame(atc2)
