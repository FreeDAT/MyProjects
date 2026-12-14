import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import analyse  # noqa: E402


def dechets():
    colls = [{"nom": f"C{i}", "typologie": "Urbain" if i < 4 else "Rural", "population": 10_000 * (i + 1), "verre": v}
             for i, v in enumerate([10, 20, 30, 40, 30, 30, 30, 30])]
    return {"annee_comparaison": 2023, "collectivites": colls}


def test_marche_et_potentiel():
    m = analyse.marche(dechets())
    assert m["collectivites"] == 8 and m["population"] == 360_000
    assert m["verre_t"] == pytest.approx(sum(10_000 * (i + 1) * v for i, v in enumerate([10, 20, 30, 40, 30, 30, 30, 30])) / 1000)
    urb = next(t for t in m["typologies"] if t["typologie"] == "Urbain")
    # quartile supérieur 32,5 kg : écarts 22,5 ; 12,5 ; 2,5 kg pour 10, 20 et 30 milliers d'habitants
    assert urb["q3"] == pytest.approx(32.5) and urb["potentiel_t"] == pytest.approx(0.225 * 1000 + 0.25 * 1000 + 0.075 * 1000)
    rur = next(t for t in m["typologies"] if t["typologie"] == "Rural")
    assert rur["potentiel_t"] == 0
    assert m["potentiel_mediane_t"] <= m["potentiel_verre_t"]
    assert sum(s["collectivites"] for s in m["segments"]) == 8


def test_valeur():
    s = {k: {"vidages_par_semaine": v, "heures_par_semaine": h, "km_par_semaine": 100, "verre_deborde_kg_par_semaine": d}
         for k, v, h, d in [("A", 100, 10, 50), ("B", 120, 12, 10), ("C", 90, 11, 5)]}
    v = analyse.valeur({"resultats": {"strategies": s, "parametres": {}}})
    assert v["gain_c_vs_b"]["vidages"] == pytest.approx(-0.25) and v["gain_c_vs_b"]["deborde"] == pytest.approx(-0.5)
    assert v["gain_c_vs_a"]["deborde"] == pytest.approx(-0.9)
