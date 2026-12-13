import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import donnees as D  # noqa: E402
import jumeau as J  # noqa: E402


def batiments(**colonnes):
    n = len(next(iter(colonnes.values())))
    base = {"x": np.zeros(n), "y": np.zeros(n), "aire": np.full(n, 100.0), "h": np.full(n, 9.0), "leger": np.zeros(n, bool),
            "residentiel": np.ones(n, bool), "usage": np.ones(n, int), "logements": np.full(n, np.nan), "cle": np.zeros(n, np.int64)}
    return pd.DataFrame({**base, **colonnes})


def test_habitants_repartis_au_prorata_des_logements():
    b = batiments(cle=np.array([1, 1, 1, 2]), logements=np.array([10.0, 30.0, np.nan, 5.0]), residentiel=np.array([True, True, False, True]))
    c = pd.DataFrame({"cle": [1, 2, 3], "ind": [80.0, 12.0, 0.0], "x": [0.0, 0, 0], "y": [0.0, 0, 0]})
    pop, bilan = J.repartir_habitants(b, c)
    assert pop.tolist() == pytest.approx([20.0, 60.0, 0.0, 12.0]) and bilan["part_repartie"] == pytest.approx(1.0)


def test_habitants_volume_quand_les_logements_manquent():
    # volume médian par logement : 900 m³ / 3 = 300 m³ ; le bâtiment sans logements connus pèse 1 800 / 300 = 6 logements
    b = batiments(cle=np.array([1, 1]), logements=np.array([3.0, np.nan]), aire=np.array([100.0, 200.0]))
    pop, bilan = J.repartir_habitants(b, pd.DataFrame({"cle": [1], "ind": [90.0], "x": [0.0], "y": [0.0]}))
    assert pop.tolist() == pytest.approx([30.0, 60.0]) and bilan["volume_median_par_logement_m3"] == pytest.approx(300.0)


def test_habitants_carreau_sans_batiment_rabattu_sur_les_voisins():
    b = batiments(cle=np.array([1, 1]), logements=np.array([1.0, 3.0]), x=np.array([50.0, 60.0]), y=np.array([0.0, 0.0]))
    c = pd.DataFrame({"cle": [1, 2], "ind": [40.0, 8.0], "x": [0.0, 150.0], "y": [0.0, 0.0]})       # le carreau 2 n'a aucun bâtiment
    pop, bilan = J.repartir_habitants(b, c)
    assert pop.sum() == pytest.approx(48.0) and bilan["part_par_voisinage"] == pytest.approx(8 / 48)


def test_canopee_du_voisinage():
    cle = lambda x, y: x * 10_000_000 + y
    px = pd.DataFrame({"cle": [cle(1000, 2000), cle(1200, 2000), cle(1000, 2200), cle(5000, 5000)], "arbre": [100.0, 300.0, 0.0, 999.0], "valides": [1000.0, 1000.0, 2000.0, 1000.0]})
    v = J.canopee_voisinage(px, np.array([cle(1000, 2000), cle(9000, 9000)]))
    assert v[0] == pytest.approx(400 / 4000) and np.isnan(v[1])


def test_quantile_pondere():
    q = J.quantile_pondere(np.array([1.0, 2.0, 3.0, np.nan]), np.array([1.0, 1.0, 8.0, 5.0]), [0.1, 0.5])
    assert q.tolist() == [1.0, 3.0] and float(J.quantile_pondere(np.array([5.0, 7.0]), np.array([1.0, 1.0]), 0.5)) == 5.0


def reseau_jouet():
    """Trois arrêts alignés tous les 2 km, un train toutes les 10 minutes qui met 3 minutes entre deux arrêts."""
    de, a, dep, arr, trip = [], [], [], [], []
    for k, t0 in enumerate(range(7 * 3600, 9 * 3600 + 1800, 600)):
        for s in (0, 1):
            de.append(s), a.append(s + 1), dep.append(t0 + 180 * s), arr.append(t0 + 180 * (s + 1)), trip.append(k)
    o = np.argsort(dep, kind="stable")
    f = lambda v, t: np.array(v, t)[o]
    return f(de, np.int64), f(a, np.int64), f(dep, np.float64), f(arr, np.float64), f(trip, np.int64), len(set(trip))


def test_accessibilite_en_transports():
    de, a, dep, arr, trip, n_courses = reseau_jouet()
    xy = np.array([[0.0, 0.0], [2000.0, 0.0], [4000.0, 0.0]])
    from scipy.spatial import cKDTree
    arbre = cKDTree(xy)
    origines = np.array([[0.0, 100.0]])                                   # à 100 m du premier arrêt : 80 s de marche
    dest = np.array([[0.0, 100.0], [2000.0, 100.0], [4000.0, 100.0], [4000.0, 3000.0]])
    o, d, t = J.voisins(arbre, xy, origines, 800.0), J.voisins(arbre, xy, dest, 800.0), J.voisins(arbre, xy, xy, 300.0)
    poids = np.array([[1.0, 0.0], [10.0, 5.0], [100.0, 50.0], [1000.0, 500.0]])
    res = J.accessibilite(*o, *d, origines[:, 0].copy(), origines[:, 1].copy(), dest[:, 0].copy(), dest[:, 1].copy(), de, a, dep, arr, trip, n_courses, 3,
                          *t, np.array([7 * 3600 + 1800.0]), np.array([600.0, 1200.0]), poids, J.VITESSE_MARCHE, 3600.0)
    # départ 7 h 30 : train de 7 h 40 au premier arrêt (attente comprise), arrêt 2 à 7 h 43, arrêt 3 à 7 h 46, puis 80 s de marche
    # en 10 min : seulement sur place ; en 20 min : les trois arrêts (13 min 20 et 17 min 20), pas le point à 2,9 km du dernier arrêt
    assert res[0, 0].tolist() == [1.0, 0.0] and res[0, 1].tolist() == [111.0, 55.0]


def test_indicateurs_efficients_retrouvent_les_facteurs():
    rng = np.random.default_rng(0)
    f = rng.normal(size=(600, 3))
    t = pd.DataFrame({f"v{k}_{j}": f[:, k] + rng.normal(0, 0.25, 600) for k in range(3) for j in range(4)})
    e = J.kpi_efficients(t, list(t.columns))
    assert e["k_80"] == 3 and len({c.split("_")[0] for c in e["retenus"]}) == 3          # un indicateur par facteur caché
    assert e["courbe"][2]["variance_reconstruite"] > 0.85 and e["redondances"][0]["r"] > 0.8


def test_horaires_au_dela_de_minuit():
    assert J.en_secondes(pd.Series(["07:30:00", "24:10:30", " 8:05:00"])).tolist() == [27000, 87030, 29100]


def test_categories_openstreetmap():
    assert D.categorie_osm({"leisure": "park"}) == "parc" and D.categorie_osm({"leisure": "park", "access": "private"}) is None
    assert D.categorie_osm({"leisure": "garden"}) is None and D.categorie_osm({"leisure": "garden", "name": "Jardin du Pharo"}) == "parc"
    assert D.categorie_osm({"natural": "scrub"}) == "nature" and D.categorie_osm({"landuse": "residential"}) is None


def test_json_propre():
    assert J.propre({"a": [np.float64("nan"), np.int64(2), np.bool_(True)], 3: np.inf}) == {"a": [None, 2, True], "3": None}


def test_autologistique_retrouve_ses_parametres():
    # grille de 40 × 40 carreaux, une variable, regroupement spatial connu : la pseudo-vraisemblance doit le retrouver
    rng = np.random.default_rng(5)
    ix, iy = np.meshgrid(np.arange(40), np.arange(40))
    ix, iy = ix.ravel(), iy.ravel()
    W = J.voisinage_reine(ix, iy)
    assert W.sum() == 2 * (39 * 40 * 2 + 39 * 39 * 2)                     # paires horizontales, verticales et diagonales
    X = np.column_stack([np.ones(1600), rng.normal(size=1600)])
    couleurs = [np.flatnonzero(((ix % 2) == a) & ((iy % 2) == b)) for a in (0, 1) for b in (0, 1)]
    estimes = []
    for _ in range(8):
        y = J.simuler_autologistique(X, np.array([-1.0, 1.0]), 0.4, W, couleurs, rng, balayages=200)
        b, eta = J.ajuster_autologistique(X, y, W)
        estimes.append((b[1], eta))
    b1, eta = np.mean(estimes, axis=0)
    assert b1 == pytest.approx(1.0, abs=0.15) and eta == pytest.approx(0.4, abs=0.08)
    # sans regroupement, η est proche de zéro et les résidus ne sont pas autocorrélés
    y = J.simuler_autologistique(X, np.array([-1.0, 1.0]), 0.0, W, couleurs, rng)
    assert abs(J.ajuster_autologistique(X, y, W)[1]) < 0.12
    p = 1 / (1 + np.exp(-(X @ J.logit_irls(X, y)[0])))
    assert J.moran((y - p) / np.sqrt(p * (1 - p)), W, rng, 199)[1] > 0.01
