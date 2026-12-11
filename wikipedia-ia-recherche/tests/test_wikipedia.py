import gzip
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import analyses  # noqa: E402
import donnees  # noqa: E402


def test_resume_par_provenance(tmp_path):
    f = tmp_path / "clickstream-frwiki-2026-10.tsv.gz"
    lignes = ["other-search\tParis\texternal\t1000", "other-search\tLyon\texternal\t300", "other-empty\tParis\texternal\t200",
              "Paris\tLouvre\tlink\t50", "Lyon\tRhône_(fleuve)\tlink\t40", 'other-search\tTitre_"guillemets"\texternal\t20',
              "other-external\tParis\texternal\t15"]
    with gzip.open(f, "wt") as g:
        g.write("\n".join(lignes) + "\n")
    r = donnees.resumer(str(f))
    s = r["sources"].set_index("source")["vues"]
    assert r["lignes"] == 7 and s["other-search"] == 1320 and s["lien interne"] == 90 and s["other-empty"] == 200
    assert r["top"]["article"].tolist()[:2] == ["Paris", "Lyon"] and r["top"]["article"].iloc[2] == 'Titre_"guillemets"'
    assert r["concentration"]["articles"].iloc[0] == 3


def _panneau(effet=-0.10, seed=0):
    rng = np.random.default_rng(seed)
    mois = pd.period_range("2018-01", "2026-11", freq="M")
    lignes = []
    commun = np.exp(rng.normal(0, 0.05, len(mois)))                 # chocs communs à toutes les langues
    for w, base, croissance in (("frwiki", 3e8, 0.01), ("dewiki", 5e8, -0.02), ("ruwiki", 2e8, 0.0)):
        saison = 1 + 0.15 * np.cos(2 * np.pi * (mois.month - 1) / 12 + (0.5 if w == "dewiki" else 0))
        for i, m in enumerate(mois):
            v = base * saison[i] * commun[i] * np.exp(croissance * i / 12 + rng.normal(0, 0.01))
            if w == "dewiki" and m > pd.Period("2025-03", "M"):
                v *= np.exp(effet)
            lignes.append({"wiki": w, "mois": str(m), "other-search": v})
    return pd.DataFrame(lignes)


def test_rupture_retrouve_l_effet_du_lancement():
    p = _panneau(-0.10)
    r = analyses.evenement(analyses.ecart_annuel(p, ["dewiki"], ["frwiki"]), "2025-03", fin_max="2026-06")
    assert r["rupture"]["log"] == pytest.approx(-0.10, abs=0.02)
    assert abs(r["placebo"]["log"]) < 0.02
    assert r["mois_apres"] == 12


def test_pas_d_effet_sans_lancement():
    p = _panneau(0.0)
    r = analyses.evenement(analyses.ecart_annuel(p, ["dewiki"], ["frwiki"]), "2025-03", fin_max="2026-06")
    assert abs(r["rupture"]["log"]) < 3 * r["rupture"]["se"] + 0.01
