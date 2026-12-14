import json

import pytest

from moteur.politique import Politique
from moteur.scorecard import Grille


def test_grille_apprise_et_performante(entraine):
    carte = json.loads((entraine / "carte_modele.json").read_text())
    assert carte["performance"]["auc_test"] > 0.65
    g = json.loads((entraine / "grille-v1.json").read_text())
    assert all(v["coefficient"] > 0 for v in g["variables"].values())
    for interdite in ("age", "situation_sexe", "etranger", "telephone"):
        assert interdite not in g["variables"]


def test_apprentissage_reproductible(entraine, tmp_path):
    import entrainer
    import synthetique
    (tmp_path / "german.data").write_text(synthetique.lignes())
    entrainer.DATA, entrainer.OUT, entrainer.ART = tmp_path, tmp_path, tmp_path
    entrainer.main()
    a = Grille(json.loads((entraine / "grille-v1.json").read_text()))
    b = Grille(json.loads((tmp_path / "grille-v1.json").read_text()))
    assert a.empreinte == b.empreinte


def test_score_et_probabilite_coherents(entraine, demande):
    from moteur.decision import normaliser
    g = Grille(json.loads((entraine / "grille-v1.json").read_text()))
    score, pd_, contribs = g.evaluer(normaliser(demande))
    assert score == pytest.approx(sum(c.points for c in contribs))
    assert g.probabilite_defaut(g.decalage + g.facteur * 0) == pytest.approx(0.5)        # cote 1:1
    assert g.probabilite_defaut(600) == pytest.approx(1 / 51, rel=1e-6)                   # 600 points = 50 bons pour 1 mauvais
    assert g.probabilite_defaut(score + 20) < pd_


def test_politique_regles_et_seuils():
    p = Politique({"version": "t", "seuils": {"accord_si_pd_max": .1, "etude_si_pd_max": .3},
                   "regles": [{"code": "MAJ", "description": "mineur", "champ": "age", "operateur": "<", "valeur": 18, "issue": "refus"},
                              {"code": "X", "description": "x", "champ": "compte", "operateur": "==", "valeur": "A11", "issue": "etude",
                               "seulement_si": {"champ": "taux_effort", "operateur": ">=", "valeur": 4}}]})
    assert p.appliquer({"age": 30, "compte": "A14", "taux_effort": 4}, .05)[0] == "accord"
    assert p.appliquer({"age": 30, "compte": "A14", "taux_effort": 4}, .2)[0] == "etude"
    assert p.appliquer({"age": 30, "compte": "A14", "taux_effort": 4}, .5)[0] == "refus"
    assert p.appliquer({"age": 17, "compte": "A14", "taux_effort": 1}, .01)[0] == "refus"
    assert p.appliquer({"age": 30, "compte": "A11", "taux_effort": 4}, .01)[0] == "etude"
    assert p.appliquer({"age": 30, "compte": "A11", "taux_effort": 2}, .01)[0] == "accord"
    with pytest.raises(ValueError):
        Politique({"version": "t", "seuils": {"accord_si_pd_max": .5, "etude_si_pd_max": .3}})
